"""Official account-backed ACP agents, adapted to Pooh's scene runtime events.

The subprocess owns authentication and the model/tool loop. Pooh never imports
credentials or converts an account grant into an API key. App Server method
names below are an internal compatibility boundary; only ACP goes over stdio.
"""
from __future__ import annotations

import asyncio
import base64
import json
import mimetypes
import os
from pathlib import Path
import shutil
import signal
import tempfile
import uuid

from .codex_connection import CodexConnectionError
from .minimax_login import MiniMaxLogin


AGENTS = {
    'minimax': {'name': 'MiniMax Code', 'binary': 'mcode', 'env': 'MINIMAX_CODE_BIN',
                'args': ['acp'], 'login': 'mcode login',
                'docs': 'https://github.com/MiniMax-AI/minimax-code'},
    'deepseek-harness': {'name': 'DeepSeek Harness', 'binary': 'dsh', 'env': 'DEEPSEEK_HARNESS_BIN',
                         'args': ['--profile', 'acp'], 'login': 'dsh web',
                         'docs': 'https://github.com/deepseek-ai/deepseek-harness'},
}


def agent_executable(provider):
    spec = AGENTS[provider]
    binary = os.getenv(spec['env']) or shutil.which(spec['binary'])
    if not binary and provider == 'minimax':
        candidate = Path.home() / '.minimax-code/bin/mcode'
        if candidate.is_file() and os.access(candidate, os.X_OK):
            binary = str(candidate)
    return binary


def agent_environment():
    return {k: v for k, v in os.environ.items() if not (
        any(part in k.upper() for part in ('API_KEY', 'ACCESS_TOKEN', 'SECRET', 'PASSWORD'))
        or k == 'SPATIAL_RUNTIME_KEY')}


def options(rows):
    """ACP model choices may be grouped; values are opaque protocol identifiers."""
    for row in rows or []:
        if not isinstance(row, dict):
            continue
        if isinstance(row.get('value'), str):
            yield row
        else:
            yield from options(row.get('options'))


def account_model(provider, row):
    value = row.get('value', '')
    if provider == 'minimax':
        meta = (row.get('_meta') or {}).get('minimax-code/model') or {}
        return meta.get('providerId') == 'minimax' or value.startswith('minimax/')
    try:
        route = json.loads(value)
        return isinstance(route, list) and len(route) == 2 and route[0] == 'deepseek-account'
    except (ValueError, TypeError):
        return False


class ACPConnection:
    def __init__(self, provider, *, command=None, timeout=45):
        if provider not in AGENTS:
            raise ValueError('Unsupported ACP agent')
        self.provider = provider
        self.spec = AGENTS[provider]
        self.command = command
        self.timeout = timeout
        self.execution_lock = asyncio.Lock()
        self.action_lock = asyncio.Lock()
        self.start_lock = asyncio.Lock()
        self.write_lock = asyncio.Lock()
        self.listener = None
        self.process = self.reader = None
        self.requests = {}
        self.sequence = 0
        self.capabilities = {}
        self.sessions = {}
        self.turns = {}
        self.prompts = set()
        self.snapshot = {'connected': False, 'execution_ready': False, 'models': []}
        self.login = MiniMaxLogin() if provider == 'minimax' else None

    def require_idle(self):
        if self.execution_lock.locked():
            raise CodexConnectionError('Agent 正在执行任务，请等待结束后再检查连接。')
        if self.login and self.login.active:
            raise CodexConnectionError('请先完成或取消 MiniMax 登录。')

    def connection_view(self):
        login = self.login.view() if self.login else None
        result = {**self.snapshot, 'provider': self.provider,
                  'installed': bool(self.command or agent_executable(self.provider)),
                  'busy': self.execution_lock.locked(), 'login_supported': self.login is not None,
                  'login': login, 'login_command': self.spec['login'], 'documentation': self.spec['docs']}
        if self.execution_lock.locked() or (self.login and self.login.active):
            result['execution_ready'] = False
        if login and not result['execution_ready'] and login['status'] in ('starting', 'waiting', 'failed', 'cancelled'):
            result['message'] = login['message']
        if not result['installed']:
            result['message'] = '服务器尚未安装 ' + self.spec['name'] + '，请先安装官方客户端。'
        return result

    async def start_login(self, region='cn'):
        async with self.action_lock:
            if not self.login:
                raise CodexConnectionError('此 Agent 请在官方客户端中登录。')
            if self.execution_lock.locked():
                raise CodexConnectionError('Agent 正在执行任务，请等待结束后再登录。')
            if region not in ('cn', 'global'):
                raise CodexConnectionError('请选择中国大陆或全球账号。')
            binary = agent_executable(self.provider)
            if not binary:
                raise CodexConnectionError('服务器尚未安装 MiniMax Code，请先安装官方客户端。')
            if not self.login.active:
                await self._close_acp()
                self.snapshot = {'connected': False, 'execution_ready': False, 'models': []}
            await self.login.start([binary], agent_environment(), region)
            return self.connection_view()

    async def cancel_login(self):
        async with self.action_lock:
            if not self.login:
                raise CodexConnectionError('此 Agent 请在官方客户端中登录。')
            if self.execution_lock.locked():
                raise CodexConnectionError('Agent 正在执行任务，请等待结束后再更改连接。')
            await self.login.cancel()
            return self.connection_view()

    def notify(self, method, params):
        if self.listener:
            self.listener(method, params)

    def error(self):
        return CodexConnectionError(self.spec['name'] + ' 请求失败，请检查官方客户端的登录、额度和版本。')

    async def _send(self, payload):
        async with self.write_lock:
            if not self.process or self.process.returncode is not None:
                raise self.error()
            try:
                self.process.stdin.write((json.dumps({'jsonrpc': '2.0', **payload}) + '\n').encode())
                await self.process.stdin.drain()
            except (OSError, RuntimeError):
                raise self.error() from None

    async def _call(self, method, params, *, timeout=None):
        self.sequence += 1
        key = self.sequence
        future = asyncio.get_running_loop().create_future()
        self.requests[key] = future
        try:
            await self._send({'id': key, 'method': method, 'params': params})
            return await asyncio.wait_for(future, timeout or self.timeout)
        except TimeoutError:
            raise CodexConnectionError(self.spec['name'] + ' 响应超时，请重新连接。') from None
        finally:
            self.requests.pop(key, None)
            if future.done() and not future.cancelled():
                future.exception()

    async def _read(self):
        try:
            while raw := await self.process.stdout.readline():
                data = json.loads(raw)
                if not isinstance(data, dict) or data.get('jsonrpc') != '2.0':
                    raise ValueError('ACP protocol')
                if data.get('method') and 'id' in data:
                    await self._client_request(data)
                elif 'id' in data:
                    future = self.requests.get(data['id'])
                    if future and not future.done():
                        if 'error' in data:
                            future.set_exception(self.error())
                        else:
                            future.set_result(data.get('result') or {})
                elif data.get('method') == 'session/update':
                    self._update(data.get('params') or {})
        except (ValueError, TypeError, KeyError, AttributeError, OSError, RuntimeError, CodexConnectionError):
            pass
        finally:
            self.snapshot.update(connected=False, execution_ready=False)
            for future in list(self.requests.values()):
                if not future.done():
                    future.set_exception(self.error())
            self.notify('pooh/disconnected', {})

    async def _client_request(self, data):
        # Never grant terminal/file access, persistent permissions or arbitrary
        # tool requests. Only the spatial MCP server attached by this adapter.
        params = data.get('params') or {}
        session = self.sessions.get(params.get('sessionId')) or {}
        if data['method'] == 'session/request_permission':
            call = params.get('toolCall') or {}
            tool = call.get('name') or (session.get('tools') or {}).get(call.get('toolCallId'), '')
            permitted = session.get('spatial') and isinstance(tool, str) and tool.startswith('mcp__spatial__')
            choice = next((o for o in params.get('options', [])
                           if o.get('kind') == ('allow_once' if permitted else 'reject_once')), None)
            outcome = {'outcome': 'selected', 'optionId': choice['optionId']} if choice else {'outcome': 'cancelled'}
            await self._send({'id': data['id'], 'result': {'outcome': outcome}})
        else:
            await self._send({'id': data['id'], 'error': {'code': -32601, 'message': 'Client operation unavailable'}})
            self.notify('pooh/requestDenied', {})

    async def _ensure(self):
        async with self.start_lock:
            if self.process and self.process.returncode is None and self.reader and not self.reader.done():
                return
            await self._close_acp()
            binary = agent_executable(self.provider)
            if self.command is None and not binary:
                raise CodexConnectionError('请先安装 ' + self.spec['name'] + '，完成官方账号登录后重新检查连接。')
            # The official runtime reads its own account store. Ambient API keys
            # must not silently change the user's chosen account-backed route.
            env = agent_environment()
            try:
                self.process = await asyncio.create_subprocess_exec(
                    *(self.command or [binary, *self.spec['args']]), env=env,
                    stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE,
                    stderr=asyncio.subprocess.DEVNULL, start_new_session=(os.name == 'posix'),
                    limit=32 * 1024 * 1024)
                self.reader = asyncio.create_task(self._read())
                reply = await self._call('initialize', {'protocolVersion': 1,
                    'clientInfo': {'name': 'pooh', 'version': '0.1.0'},
                    'clientCapabilities': {'fs': {'readTextFile': False, 'writeTextFile': False}, 'terminal': False}})
                if reply.get('protocolVersion') != 1:
                    raise self.error()
                self.capabilities = reply.get('agentCapabilities') or {}
            except (OSError, CodexConnectionError):
                await self._close_acp()
                raise self.error() from None

    @staticmethod
    def _model_option(reply):
        return next((o for o in reply.get('configOptions', []) if o.get('category') == 'model' or o.get('id') == 'model'), {})

    async def _select(self, session_id, reply, model=None, effort=None):
        option = self._model_option(reply)
        rows = [r for r in options(option.get('options')) if account_model(self.provider, r)]
        if not rows:
            raise CodexConnectionError(self.spec['name'] + ' 没有可用的账号模型，请先在官方客户端登录。')
        selected = model or (option.get('currentValue') if any(r['value'] == option.get('currentValue') for r in rows) else rows[0]['value'])
        if not any(r['value'] == selected for r in rows):
            raise CodexConnectionError('所选模型不在该账号的可用列表中，请刷新模型列表。')
        reply = await self._call('session/set_config_option', {'sessionId': session_id, 'configId': option['id'], 'value': selected})
        if self._model_option(reply).get('currentValue') != selected:
            raise CodexConnectionError('Agent 未确认所选模型，已停止。')
        if self.provider == 'minimax':
            permission = next((o for o in reply.get('configOptions', []) if o.get('id') == 'permissionMode'), None)
            if not permission:
                raise CodexConnectionError('MiniMax Code 未提供权限设置，请更新官方客户端。')
            # Do not inherit bypassPermissions from a terminal session.
            confirmed = await self._call('session/set_config_option', {'sessionId': session_id, 'configId': 'permissionMode', 'value': 'default'})
            if not any(o.get('id') == 'permissionMode' and o.get('currentValue') == 'default' for o in confirmed.get('configOptions', [])):
                raise CodexConnectionError('MiniMax Code 未确认权限设置，已停止。')
            reply = confirmed
        if effort is not None:
            option = next((o for o in reply.get('configOptions', []) if o.get('category') == 'thought_level' or o.get('id') in ('reasoning_effort', 'thinkingEffort')), {})
            if effort not in [o['value'] for o in options(option.get('options'))]:
                raise CodexConnectionError('该模型不支持所选推理强度。')
            reply = await self._call('session/set_config_option', {'sessionId': session_id, 'configId': option['id'], 'value': effort})
            if not any(o.get('id') == option['id'] and o.get('currentValue') == effort for o in reply.get('configOptions', [])):
                raise CodexConnectionError('Agent 未确认推理强度，已停止。')
        return selected, rows

    async def status(self):
        if self.execution_lock.locked():
            return self.connection_view()
        async with self.action_lock:
            if self.login and self.login.active:
                return self.connection_view()
            self.require_idle()
            try:
                await self._ensure()
                with tempfile.TemporaryDirectory(prefix='pooh-agent-check-') as folder:
                    reply = await self._call('session/new', {'cwd': folder, 'mcpServers': []})
                    sid = reply['sessionId']
                    try:
                        selected, rows = await self._select(sid, reply)
                    finally:
                        await self._call('session/close', {'sessionId': sid})
                self.snapshot = {'available': True, 'connected': True, 'execution_ready': True,
                    'model': selected, 'models': [{'id': r['value'], 'name': r.get('name', r['value'])} for r in rows],
                    'message': self.spec['name'] + ' 会话与模型列表已连接；生成额度以实际任务为准。'}
            except (CodexConnectionError, KeyError, TypeError):
                self.snapshot = {'available': bool(self.process), 'connected': False, 'execution_ready': False,
                                 'models': [], 'message': self.spec['name'] + ' 尚未就绪，请检查安装、官方账号登录和可用模型。'}
                await self._close_acp()
            return self.connection_view()

    async def models(self):
        return await self.status()

    async def validate_model(self, model):
        status = await self.status()
        if not status.get('connected'):
            raise CodexConnectionError(status['message'])
        if model is not None and model not in [m['id'] for m in status['models']]:
            raise CodexConnectionError('所选模型不可用，请重新选择。')

    async def validate_effort(self, model, effort):
        # The live session validates optional effort before a prompt is sent.
        if effort is not None and (not isinstance(effort, str) or len(effort) > 32):
            raise CodexConnectionError('推理强度格式不正确。')

    async def _start_thread(self, params):
        if self.login and self.login.active:
            raise CodexConnectionError('请先完成或取消 MiniMax 登录。')
        await self._ensure()
        config = params.get('config') or {}
        if (config.get('features') or {}).get('image_generation'):
            raise CodexConnectionError('该 Agent 接口尚不支持此图片生成功能。')
        servers = []
        for name, server in (config.get('mcp_servers') or {}).items():
            if name != 'spatial':
                raise CodexConnectionError('不支持的场景工具服务。')
            servers.append({'name': name, 'command': server['command'], 'args': server.get('args', []),
                            'env': [{'name': k, 'value': v} for k, v in server.get('env', {}).items()]})
        reply = await self._call('session/new', {'cwd': params['cwd'], 'mcpServers': servers})
        sid = reply['sessionId']
        self.sessions[sid] = {'rules': params.get('developerInstructions', ''), 'first': True,
                              'spatial': bool(servers), 'tools': {}, 'cwd': Path(params['cwd']).resolve()}
        selected, _ = await self._select(sid, reply, params.get('model'), config.get('model_reasoning_effort'))
        self.snapshot.update(connected=True, execution_ready=True, model=selected)
        return {'thread': {'id': sid}, 'model': selected, 'modelProvider': self.provider}

    async def _rpc(self, method, params=None):
        params = params or {}
        if method == 'thread/start':
            async with self.action_lock:
                return await self._start_thread(params)
        if method == 'turn/start':
            sid = params['threadId']
            session = self.sessions[sid]
            tid = uuid.uuid4().hex
            if sid in self.turns:
                raise CodexConnectionError('Agent 会话已有任务运行中。')
            content = []
            if session['first']:
                content.append({'type': 'text', 'text': session['rules']})
            for item in params.get('input', []):
                if item['type'] == 'text':
                    content.append({'type': 'text', 'text': item['text']})
                elif item['type'] == 'skill':
                    # The Skill is staged by Pooh, never taken from an agent-supplied path.
                    path = Path(item['path']).resolve()
                    path.relative_to(session['cwd'])
                    content.append({'type': 'text', 'text': path.read_text(encoding='utf-8')})
                elif item['type'] == 'localImage':
                    if not (self.capabilities.get('promptCapabilities') or {}).get('image'):
                        raise CodexConnectionError('当前 Agent 未声明图片输入能力，请选择支持图片的模型或连接。')
                    path = Path(item['path']).resolve()
                    path.relative_to(session['cwd'])
                    if path.stat().st_size > 20_000_000:
                        raise CodexConnectionError('图片超过 Agent 附件上限。')
                    content.append({'type': 'image', 'mimeType': mimetypes.guess_type(str(path))[0] or 'image/png',
                                    'data': base64.b64encode(path.read_bytes()).decode()})
                else:
                    raise CodexConnectionError('不支持的 Agent 输入类型。')
            session['first'] = False
            self.turns[sid] = {'id': tid, 'messages': {}, 'settled': asyncio.Event()}
            task = asyncio.create_task(self._prompt(sid, tid, content))
            self.prompts.add(task)
            task.add_done_callback(self.prompts.discard)
            return {'turn': {'id': tid}}
        if method == 'turn/interrupt':
            turn = self.turns.get(params['threadId'])
            await self._send({'method': 'session/cancel', 'params': {'sessionId': params['threadId']}})
            # ACP cancellation is a notification. Give the prompt time to settle
            # before the caller closes the process and its MCP workers.
            if turn:
                await asyncio.wait_for(turn['settled'].wait(), 2)
            return {}
        raise CodexConnectionError('该 Agent 接口不支持此操作。')

    def _update(self, params):
        sid = params.get('sessionId')
        turn = self.turns.get(sid)
        if not turn:
            return
        update = params.get('update') or {}
        kind = update.get('sessionUpdate')
        common = {'threadId': sid, 'turnId': turn['id']}
        if kind == 'agent_message_chunk' and (update.get('content') or {}).get('type') == 'text':
            text = str(update['content'].get('text', ''))
            key = str(update.get('messageId') or 'message')
            turn['messages'][key] = (turn['messages'].get(key, '') + text)[-200_000:]
            self.notify('item/agentMessage/delta', {**common, 'itemId': turn['id'] + key, 'delta': text})
        elif kind in ('tool_call', 'tool_call_update'):
            key = update.get('toolCallId')
            tools = self.sessions[sid]['tools']
            if kind == 'tool_call':
                tools[key] = str(update.get('name') or update.get('title') or 'Agent tool')[:200]
            item = {'id': key, 'type': 'mcpToolCall', 'tool': tools.get(key, 'Agent tool'), 'status': update.get('status')}
            finished = update.get('status') in ('completed', 'failed')
            if finished:
                from .codex_runtime import _mcp_error
                blocks = [c['content'] for c in update.get('content', [])
                          if isinstance(c, dict) and isinstance(c.get('content'), dict)]
                item['error'] = _mcp_error({'status': update.get('status'), 'result': {'content': blocks}})
            self.notify('item/completed' if finished else 'item/started', {**common, 'item': item})
        # usage_update.used is context occupancy, not billable input tokens.
        # Keep unknown billing totals unknown; never reinterpret occupancy.

    async def _prompt(self, sid, tid, content):
        status = 'failed'
        try:
            reply = await self._call('session/prompt', {'sessionId': sid, 'prompt': content}, timeout=86400)
            status = 'completed' if reply.get('stopReason') == 'end_turn' else 'interrupted' if reply.get('stopReason') == 'cancelled' else 'failed'
        except CodexConnectionError:
            pass
        finally:
            turn = self.turns.pop(sid, {})
            for key, text in turn.get('messages', {}).items():
                self.notify('item/completed', {'threadId': sid, 'turnId': tid,
                    'item': {'id': tid + key, 'type': 'agentMessage', 'text': text}})
            self.notify('turn/completed', {'threadId': sid, 'turnId': tid, 'turn': {'id': tid, 'status': status}})
            if turn.get('settled'):
                turn['settled'].set()

    async def close(self):
        if self.login:
            await self.login.cancel()
        await self._close_acp()

    async def _close_acp(self):
        for task in list(self.prompts):
            task.cancel()
        await asyncio.gather(*self.prompts, return_exceptions=True)
        self.prompts.clear()
        if self.process and self.process.returncode is None:
            try:
                if os.name == 'posix':
                    os.killpg(self.process.pid, signal.SIGTERM)
                else:
                    self.process.terminate()
                await asyncio.wait_for(self.process.wait(), 3)
            except TimeoutError:
                if os.name == 'posix':
                    os.killpg(self.process.pid, signal.SIGKILL)
                else:
                    self.process.kill()
                await self.process.wait()
            except ProcessLookupError:
                pass
        if self.reader and self.reader is not asyncio.current_task():
            self.reader.cancel()
            await asyncio.gather(self.reader, return_exceptions=True)
        self.reader = self.process = None
        self.sessions.clear()
        self.turns.clear()
