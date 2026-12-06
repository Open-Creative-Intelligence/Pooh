"""Private local Codex transport. Credentials never cross the HTTP boundary."""
from __future__ import annotations

import asyncio
import json
import os
import re
import shutil
import signal
import time
from pathlib import Path
from urllib.parse import urlsplit


class CodexConnectionError(Exception):
    """Only fixed, public messages may cross the HTTP boundary."""


def state_directory():
    override = os.getenv('POOH_CODEX_STATE_DIR')
    if override:
        return Path(override).expanduser().resolve()
    base = Path(os.getenv('LOCALAPPDATA', Path.home() / 'AppData/Local')) if os.name == 'nt' else Path(os.getenv('XDG_DATA_HOME', Path.home() / '.local/share'))
    return (base / 'pooh/codex').resolve()


def device_link(value):
    """The UI may only open the official device-code page, never arbitrary RPC URLs."""
    try:
        parsed = urlsplit(value)
        if (parsed.scheme == 'https' and parsed.netloc == 'auth.openai.com'
                and parsed.path == '/codex/device' and not parsed.query and not parsed.fragment):
            return value
    except (ValueError, TypeError):
        pass
    raise CodexConnectionError('Codex 返回了无法识别的登录地址，请更新 Codex 后重试。')


class CodexConnection:
    def __init__(self, *, directory=None, command=None, timeout=45):
        self.directory = Path(directory) if directory is not None else state_directory()
        self.command = command
        self.timeout = timeout
        self.process = None
        self.reader = None
        self.requests = {}
        self.sequence = 0
        self.start_lock = asyncio.Lock()
        self.action_lock = asyncio.Lock()
        self.login = None
        self.login_event = None
        self.execution_lock = asyncio.Lock()
        self.was_connected = False
        self.listener = None

    def notify(self, method, params):
        if self.listener:
            self.listener(method, params)

    def require_idle(self):
        if self.execution_lock.locked():
            raise CodexConnectionError('Codex 正在修改场景，请先停止任务再更改账号连接。')

    async def _send(self, message):
        if not self.process or self.process.returncode is not None:
            raise CodexConnectionError('Codex 连接已断开，请重新检查连接。')
        try:
            self.process.stdin.write((json.dumps(message) + '\n').encode())
            await self.process.stdin.drain()
        except (OSError, RuntimeError):
            raise CodexConnectionError('Codex 连接已断开，请重新检查连接。') from None

    async def _read(self):
        try:
            while raw := await self.process.stdout.readline():
                message = json.loads(raw)
                if not isinstance(message, dict):
                    raise ValueError('protocol')
                if message.get('method') and 'id' in message:
                    # No automatic shell/filesystem escalation or external elicitation.
                    self.notify('pooh/requestDenied', {})
                    await self._send({'id': message['id'], 'error': {'code': -32601, 'message': 'Unsupported method'}})
                elif 'id' in message:
                    future = self.requests.get(message['id'])
                    if future and not future.done():
                        if 'error' in message:
                            future.set_exception(CodexConnectionError('Codex 未完成请求，请检查网络、版本和登录权限后重试。'))
                        else:
                            future.set_result(message.get('result', {}))
                elif message.get('method') == 'account/login/completed':
                    params = message.get('params') or {}
                    # Do not forward raw error strings or provider payloads.
                    self.login_event = {'id': params.get('loginId'), 'success': params.get('success') is True}
                elif message.get('method'):
                    self.notify(message['method'], message.get('params') or {})
        except (ValueError, TypeError, AttributeError, OSError, RuntimeError, CodexConnectionError):
            pass
        finally:
            self.notify('pooh/disconnected', {})
            for future in self.requests.values():
                if not future.done():
                    future.set_exception(CodexConnectionError('Codex 进程已退出或协议不兼容，请重新连接。'))

    async def _rpc(self, method, params=None):
        self.sequence += 1
        key = self.sequence
        future = asyncio.get_running_loop().create_future()
        self.requests[key] = future
        try:
            await self._send({'id': key, 'method': method, 'params': params or {}})
            return await asyncio.wait_for(future, self.timeout)
        except asyncio.TimeoutError:
            # Stop the process to prevent a late login response remaining active invisibly.
            await self.close()
            raise CodexConnectionError('Codex 请求超时，连接已停止，请重试。') from None
        finally:
            self.requests.pop(key, None)
            if future.done() and not future.cancelled():
                future.exception()  # Consume errors if a write failed before awaiting the future.

    async def _ensure(self):
        async with self.start_lock:
            if self.process and self.process.returncode is None and self.reader and not self.reader.done():
                return
            await self.close()
            binary = os.getenv('CODEX_BIN') or shutil.which('codex')
            if self.command is None and not binary:
                raise CodexConnectionError('尚未安装 Codex。请安装 Codex CLI 后重新检查连接。')
            # Separate app credentials from the user's CLI/desktop login and API-key settings.
            if self.directory.resolve() == Path(os.getenv('CODEX_HOME', Path.home() / '.codex')).resolve():
                raise CodexConnectionError('pooh 登录目录必须与现有 Codex 目录分开。')
            try:
                self.directory.mkdir(parents=True, exist_ok=True, mode=0o700)
                env = {k: v for k, v in os.environ.items() if not (
                    k.startswith(('CODEX_', 'OPENAI_', 'CHATGPT_')) or k.endswith(('_API_KEY', '_ACCESS_TOKEN'))
                    or k == 'SPATIAL_RUNTIME_KEY')}
                env['CODEX_HOME'] = str(self.directory.resolve())
                command = self.command or [binary, 'app-server', '--listen', 'stdio://',
                                           '-c', 'cli_auth_credentials_store="file"']
                self.process = await asyncio.create_subprocess_exec(
                    *command, cwd=self.directory, env=env, stdin=asyncio.subprocess.PIPE,
                    stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL,
                    start_new_session=(os.name == 'posix'),
                    limit=32 * 1024 * 1024)
                self.reader = asyncio.create_task(self._read())
                await self._rpc('initialize', {'clientInfo': {'name': 'pooh_local', 'title': 'pooh', 'version': '0.1.0'}})
                await self._send({'method': 'initialized'})
            except (OSError, CodexConnectionError):
                await self.close()
                raise CodexConnectionError('无法启动 Codex 连接。请检查 Codex 安装、版本和登录目录权限。') from None

    async def status(self):
        async with self.action_lock:
            await self._ensure()
            if self.login:
                if self.login_event and self.login_event['id'] == self.login['id']:
                    self.login = None
                elif time.monotonic() > self.login['deadline']:
                    await self._cancel()
                    self.login_event = {'id': None, 'success': False}
            reply = await self._rpc('account/read', {'refreshToken': False})
            account = reply.get('account') if isinstance(reply, dict) else None
            connected = isinstance(account, dict) and account.get('type') == 'chatgpt'
            self.was_connected = connected
            if connected:
                self.login = None
            pending = self.login is not None
            failed = self.login_event and not self.login_event['success'] and not pending and not connected
            return {
                'available': True, 'connected': connected,
                'status': 'connected' if connected else 'pending' if pending else 'login_failed' if failed else 'disconnected',
                'message': 'ChatGPT 已连接，可选择 Codex 修改场景；实际额度以运行结果为准。' if connected else
                           '等待你在官方页面完成授权。' if pending else
                           '登录未完成或已过期，请重新登录。' if failed else '尚未连接 ChatGPT。',
                'plan': str(account.get('planType', ''))[:80] if connected else None,
                'login': {k: self.login[k] for k in ('verification_url', 'user_code')} if pending else None,
                'execution_ready': connected, 'usage_verified': False,
                'busy': self.execution_lock.locked(),
                'pooh_account': {'mode': 'local', 'required': False, 'cloud_sync': False},
            }

    async def models(self):
        """Read the account's picker catalog, never a hard-coded product model list."""
        async with self.action_lock:
            # A catalog timeout must not interrupt an active editing turn.
            self.require_idle()
            await self._ensure()
            account = (await self._rpc('account/read', {'refreshToken': False})).get('account')
            if not isinstance(account, dict) or account.get('type') != 'chatgpt':
                raise CodexConnectionError('请先连接 ChatGPT，再读取可用模型。')
            models, seen, cursor = [], set(), None
            for _ in range(20):
                params = {'limit': 100, 'includeHidden': False}
                if cursor: params['cursor'] = cursor
                reply = await self._rpc('model/list', params)
                for item in reply.get('data', []):
                    name = item.get('model')
                    if item.get('hidden') or not isinstance(name, str) or not re.fullmatch(r'[A-Za-z0-9._:/-]{1,200}', name):
                        continue
                    if any(m['model'] == name for m in models): continue
                    modalities = item.get('inputModalities') or ['text', 'image']
                    models.append({'model': name, 'display_name': str(item.get('displayName') or name)[:200],
                                   'is_default': item.get('isDefault') is True,
                                   'supports_images': 'image' in modalities,
                                   'reasoning_efforts': list(dict.fromkeys(e['reasoningEffort'] for e in item.get('supportedReasoningEfforts', []) if isinstance(e, dict) and isinstance(e.get('reasoningEffort'), str) and re.fullmatch(r'[a-z0-9_-]{1,32}', e['reasoningEffort']))),
                                   'default_reasoning_effort': item.get('defaultReasoningEffort')})
                cursor = reply.get('nextCursor')
                if not cursor:
                    return {'models': models, 'deployment_default': os.getenv('POOH_CODEX_MODEL') or None}
                if cursor in seen: break
                seen.add(cursor)
            raise CodexConnectionError('模型列表未读取完整，请稍后重新检查。')

    async def validate_model(self, model):
        if not model: return
        catalog = await self.models()
        selected = next((m for m in catalog['models'] if m['model'] == model), None)
        if not selected:
            raise CodexConnectionError('所选模型当前不在 Codex 可用列表中，请刷新模型列表后重新选择。')
        if not selected['supports_images']:
            raise CodexConnectionError('所选模型不支持场景图片，请选择支持图片的 Codex 模型。')

    async def validate_effort(self, model, effort):
        if effort is None: return
        if not model:
            raise CodexConnectionError('选择推理强度时，请同时选择具体模型。')
        catalog = await self.models()
        selected = next((m for m in catalog['models'] if m['model'] == model), None)
        if not selected or effort not in selected['reasoning_efforts']:
            raise CodexConnectionError('所选模型不支持该推理强度，请刷新模型列表后重新选择。')

    async def start_login(self):
        async with self.action_lock:
            self.require_idle()
            await self._ensure()
            # Repeated clicks reuse the current flow instead of creating concurrent logins.
            if self.login and time.monotonic() < self.login['deadline'] and not (
                    self.login_event and self.login_event['id'] == self.login['id']):
                return {k: self.login[k] for k in ('verification_url', 'user_code')}
            await self._cancel()
            self.login_event = None
            reply = await self._rpc('account/login/start', {'type': 'chatgptDeviceCode'})
            try:
                if not isinstance(reply, dict) or reply.get('type') != 'chatgptDeviceCode':
                    raise CodexConnectionError('当前 Codex 不支持设备码登录，请更新 Codex。')
                url = device_link(reply.get('verificationUrl'))
                code = reply.get('userCode', '')
                if not isinstance(code, str) or not re.fullmatch(r'[A-Za-z0-9-]{4,32}', code) or not reply.get('loginId'):
                    raise CodexConnectionError('Codex 返回的登录信息不完整，请重试。')
            except CodexConnectionError:
                await self.close()
                raise
            self.login = {'id': reply['loginId'], 'verification_url': url, 'user_code': code,
                          'deadline': time.monotonic() + 8 * 60}
            return {'verification_url': url, 'user_code': code}

    async def _cancel(self):
        if self.login:
            login = self.login
            await self._rpc('account/login/cancel', {'loginId': login['id']})
            self.login = None

    async def cancel_login(self):
        async with self.action_lock:
            self.require_idle()
            await self._ensure()
            await self._cancel()
            self.login_event = None

    async def logout(self):
        async with self.action_lock:
            self.require_idle()
            await self._ensure()
            await self._cancel()
            await self._rpc('account/logout')
            self.was_connected = False
            self.login_event = None

    async def close(self):
        process, reader = self.process, self.reader
        if process and process.returncode is None:
            try:
                if os.name == 'posix': os.killpg(process.pid, signal.SIGTERM)
                else: process.terminate()
                await asyncio.wait_for(process.wait(), 3)
            except asyncio.TimeoutError:
                if os.name == 'posix': os.killpg(process.pid, signal.SIGKILL)
                else: process.kill()
                await process.wait()
            except ProcessLookupError:
                pass
        if process and os.name == 'posix':
            # Reap MCP children even if the app-server exited before them.
            try: os.killpg(process.pid, signal.SIGKILL)
            except ProcessLookupError: pass
        if reader and reader is not asyncio.current_task():
            if not reader.done():
                reader.cancel()
            await asyncio.gather(reader, return_exceptions=True)
        self.process = None
        self.reader = None
        self.login = None
