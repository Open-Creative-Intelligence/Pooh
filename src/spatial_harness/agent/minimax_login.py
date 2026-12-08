"""Drive the official CLI's device login without handling account credentials."""
from __future__ import annotations

import asyncio
import os
import re
import signal
from urllib.parse import urlsplit

from .codex_connection import CodexConnectionError


def authorization_link(value):
    try:
        url = urlsplit(value)
        if (url.scheme == 'https' and url.netloc in ('account.minimax.cn', 'account.minimax.io')
                and url.path == '/oauth-authorize' and not url.fragment and len(value) <= 4096):
            return value
    except (TypeError, ValueError):
        pass
    raise CodexConnectionError('MiniMax 返回了无法识别的授权地址，请更新官方客户端后重试。')


class MiniMaxLogin:
    def __init__(self, *, timeout=600, startup_timeout=30):
        self.timeout = timeout
        self.startup_timeout = startup_timeout
        self.process = self.task = None
        self.state = {'status': 'idle'}
        self.ready = asyncio.Event()

    @property
    def active(self):
        return self.state['status'] in ('starting', 'waiting')

    def view(self):
        return dict(self.state)

    def finish(self, status, message):
        # Authorization URLs and user codes exist only while a login is pending.
        self.state = {'status': status, 'region': self.state.get('region'), 'message': message}
        self.ready.set()

    async def start(self, command, env, region):
        if region not in ('cn', 'global'):
            raise CodexConnectionError('请选择中国大陆或全球账号。')
        if self.active:
            if region != self.state['region']:
                raise CodexConnectionError('请先取消当前登录，再切换账号地区。')
            return self.view()
        if self.task:
            await self.task
        self.ready.clear()
        self.state = {'status': 'starting', 'region': region, 'message': '正在获取 MiniMax 授权链接…'}
        try:
            self.process = await asyncio.create_subprocess_exec(
                *command, 'login', '--no-browser', '--region', region, env=env,
                stdin=asyncio.subprocess.DEVNULL, stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.STDOUT, limit=8192, start_new_session=(os.name == 'posix'))
        except OSError:
            self.finish('failed', '无法启动 MiniMax 登录，请检查官方客户端的安装。')
            return self.view()
        self.task = asyncio.create_task(self._watch())
        try:
            await asyncio.wait_for(self.ready.wait(), min(10, self.startup_timeout))
        except TimeoutError:
            pass
        return self.view()

    async def _stop_process(self):
        if not self.process or self.process.returncode is not None:
            return
        try:
            if os.name == 'posix':
                os.killpg(self.process.pid, signal.SIGTERM)
            else:
                self.process.terminate()
            try:
                await asyncio.wait_for(self.process.wait(), 2)
            except TimeoutError:
                if os.name == 'posix':
                    os.killpg(self.process.pid, signal.SIGKILL)
                else:
                    self.process.kill()
                await self.process.wait()
        except ProcessLookupError:
            pass

    async def _watch(self):
        link = code = None
        total = 0
        try:
            async with asyncio.timeout(self.timeout):
                while True:
                    raw = await asyncio.wait_for(self.process.stdout.readline(),
                                                self.timeout if self.state['status'] == 'waiting' else self.startup_timeout)
                    if not raw:
                        break
                    total += len(raw)
                    if total > 1_000_000:
                        raise ValueError('Excessive CLI output')
                    line = re.sub(r'\x1b\[[0-9;]*[A-Za-z]', '', raw.decode('utf-8', errors='replace')).strip()
                    if line.startswith('Open: '):
                        link = authorization_link(line[6:].strip())
                    elif line.startswith('Code: '):
                        value = line[6:].strip()
                        if not re.fullmatch(r'[A-Za-z0-9-]{4,64}', value):
                            raise ValueError('Invalid user code')
                        code = value
                    if link and code:
                        self.state.update(status='waiting', verification_url=link, user_code=code,
                                          message='请在 MiniMax 官方页面完成授权，此处会自动检查连接。')
                        self.ready.set()
                exit_code = await self.process.wait()
                if exit_code == 0 and link and code:
                    self.finish('succeeded', 'MiniMax 授权已完成，正在检查连接。')
                else:
                    self.finish('failed', 'MiniMax 登录未完成，请检查网络或账号地区后重试。')
        except asyncio.CancelledError:
            self.finish('cancelled', '已取消 MiniMax 登录。')
        except TimeoutError:
            self.finish('failed', 'MiniMax 授权等待超时，请重新登录。')
        except (OSError, ValueError, CodexConnectionError):
            self.finish('failed', 'MiniMax 登录未完成，请检查网络或更新官方客户端后重试。')
        finally:
            await self._stop_process()
            self.ready.set()

    async def cancel(self):
        if self.task and not self.task.done():
            self.task.cancel()
            await asyncio.gather(self.task, return_exceptions=True)
        await self._stop_process()
        self.task = self.process = None
        # Also forget any stale success/failure state on an explicit cancellation.
        self.finish('cancelled', '已取消 MiniMax 登录。')
