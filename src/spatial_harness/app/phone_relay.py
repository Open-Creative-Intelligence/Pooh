"""On-demand, phone-only HTTPS ingress. Never tunnel the workbench server itself."""
from __future__ import annotations

import asyncio
from contextlib import contextmanager
import logging
import json
import os
from pathlib import Path
import re
import shutil
import socket
import tempfile
import time
from urllib.request import urlopen

from starlette.responses import JSONResponse

# Verified against https://localhost.run/docs/security (ED25519 fingerprint
# SHA256:pG6qrBxubYfWa1Zadu/V0NUgjEDiBds/7e2xzte/QNM). Never auto-accept a changed key.
HOST_KEY = 'localhost.run ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAILVqOuSMnyeGDVO1lG6EaG5In/dXABCchhmHKkuRU2s9'
ADDRESS = re.compile(r'[a-z0-9-]+(?:\.[a-z0-9-]+)*\.(?:lhr\.life|lhr\.rocks|localhost\.run)')


def registered_origin(line):
    try:
        event = json.loads(line)
        if not isinstance(event, dict) or event.get('type') != 'run.localhost.tunnel.registered':
            return None
        address = event.get('data', {}).get('address')
        if isinstance(address, str) and ADDRESS.fullmatch(address):
            return 'https://' + address
    except (ValueError, TypeError, AttributeError):
        pass
    return None


def tunnel_command(folder, port):
    binary = shutil.which('ssh')
    if not binary:
        raise RuntimeError('OpenSSH is required for automatic phone pairing')
    known = Path(folder)/'known_hosts'; known.write_text(HOST_KEY+'\n')
    config = Path(folder)/'config'; config.write_text('')
    # Anonymous mode: do not read the user's SSH config, private keys, or agent.
    return [binary, '-F', str(config), '-T', '-o', f'UserKnownHostsFile={known}',
            '-o', f'GlobalKnownHostsFile={known}', '-o', 'StrictHostKeyChecking=yes',
            '-o', 'IdentityAgent=none', '-o', 'IdentityFile=none', '-o', 'IdentitiesOnly=yes',
            '-o', 'BatchMode=yes', '-o', 'PasswordAuthentication=no',
            '-o', 'KbdInteractiveAuthentication=no', '-o', 'ForwardAgent=no',
            '-o', 'ExitOnForwardFailure=yes', '-o', 'ServerAliveInterval=15',
            '-o', 'ServerAliveCountMax=3', '-o', 'ConnectTimeout=15',
            '-R', f'80:127.0.0.1:{port}', 'nokey@localhost.run', '--', '--output', 'json']


class PhoneGateway:
    """Separate ASGI listener with an exact method/path allowlist and forced phone role."""
    def __init__(self, app, files):
        self.app, self.files = app, files

    async def __call__(self, scope, receive, send):
        if scope['type'] == 'lifespan':
            return await self.app(scope, receive, send)
        kind, path = scope['type'], scope.get('path', '')
        allowed = (kind == 'websocket' and path == '/api/phone/ws') or (
            kind == 'http' and ((scope['method'] == 'GET' and path in self.files) or
                               (scope['method'] == 'POST' and path in ('/api/phone/exchange', '/api/phone/disconnect', '/api/phone/verify'))))
        if not allowed:
            if kind == 'websocket':
                await send({'type': 'websocket.close', 'code': 4403})
            else:
                await JSONResponse({'error': 'Phone access only'}, status_code=403)(scope, receive, send)
            return
        scope = dict(scope, phone_remote=True)
        await self.app(scope, receive, send)


class PhoneRelay:
    def __init__(self, gateway, active, ended, idle_seconds=60):
        self.gateway, self.active, self.ended = gateway, active, ended
        self.idle_seconds = idle_seconds
        self.state, self.url, self.error = 'idle', None, None
        self.task = self.process = self.server = self.server_task = self.sock = None
        self.last_used = time.monotonic()
        self.on_rotation = None

    def snapshot(self):
        return dict(state=self.state, url=self.url if self.state == 'ready' else None, message=self.error)

    def start(self):
        self.last_used = time.monotonic()
        if not self.task or self.task.done():
            self.state, self.error, self.url = 'starting', None, None
            self.task = asyncio.create_task(self._run())
        return self.snapshot()

    async def close(self):
        if self.task and not self.task.done():
            self.task.cancel()
            await asyncio.gather(self.task, return_exceptions=True)
        self.task = None
        self.state, self.url = 'idle', None

    async def _probe(self, url):
        def check():
            # Use the ordinary system trust store; never suppress certificate validation.
            with urlopen(url+'/phone', timeout=5) as response:
                return response.status == 200 and b'phone-controller' in response.read(16384)
        try:
            return await asyncio.to_thread(check)
        except (OSError, ValueError):
            return False

    async def _run(self):
        import uvicorn
        class EmbeddedServer(uvicorn.Server):
            def install_signal_handlers(self):
                pass
            @contextmanager
            def capture_signals(self):
                yield
        reader = None
        temp = tempfile.TemporaryDirectory(prefix='pooh-phone-relay-')
        try:
            self.sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            self.sock.bind(('127.0.0.1', 0)); self.sock.listen(128); self.sock.setblocking(False)
            port = self.sock.getsockname()[1]
            self.server = EmbeddedServer(uvicorn.Config(self.gateway, host='127.0.0.1', port=port,
                lifespan='off', access_log=False, log_level='error', proxy_headers=False,
                ws_max_size=84*1024, ws_max_queue=2, limit_concurrency=64))
            self.server_task = asyncio.create_task(self.server.serve(sockets=[self.sock]))
            for _ in range(100):
                if self.server.started:
                    break
                if self.server_task.done():
                    raise RuntimeError('Phone gateway failed')
                await asyncio.sleep(.05)
            else:
                raise RuntimeError('Phone gateway timed out')
            command = tunnel_command(temp.name, port)
            env = {k: os.environ[k] for k in ('PATH', 'SystemRoot', 'TEMP', 'TMPDIR') if k in os.environ}
            self.process = await asyncio.create_subprocess_exec(*command, env=env,
                stdin=asyncio.subprocess.DEVNULL, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT)
            discovered = asyncio.get_running_loop().create_future()
            latest_origin = None
            async def read():
                nonlocal latest_origin
                while line := await self.process.stdout.readline():
                    origin = registered_origin(line)
                    if origin:
                        latest_origin = origin
                        if not discovered.done():
                            discovered.set_result(origin)
                        elif self.state == 'ready' and origin != self.url:
                            # The SSH stream survives a free hostname rotation.
                            # Keep established sockets and advertise the new route.
                            self.url = origin
                            if self.on_rotation:
                                await self.on_rotation(origin)
                if not discovered.done():
                    discovered.set_exception(RuntimeError('HTTPS tunnel exited before URL allocation'))
            reader = asyncio.create_task(read())
            url = await asyncio.wait_for(discovered, 60)
            deadline = time.monotonic()+60
            while True:
                url = latest_origin
                if await self._probe(url) and url == latest_origin:
                    break
                if self.process.returncode is not None or time.monotonic() >= deadline:
                    raise RuntimeError('HTTPS tunnel did not become reachable')
                await asyncio.sleep(1)
            self.url, self.state, self.last_used = url, 'ready', time.monotonic()
            while self.process.returncode is None and not self.server_task.done() and not reader.done():
                if self.active():
                    self.last_used = time.monotonic()
                elif time.monotonic()-self.last_used >= self.idle_seconds:
                    break
                await asyncio.sleep(2)
            if self.process.returncode is not None or self.server_task.done() or reader.done():
                raise RuntimeError(f'HTTPS relay stopped (ssh={self.process.returncode}, gateway={self.server_task.done()}, reader={reader.done()})')
        except asyncio.CancelledError:
            raise
        except Exception:
            logging.getLogger(__name__).exception('Phone HTTPS relay failed')
            # Do not expose command output, environment, or provider diagnostics to the phone.
            self.state, self.error = 'failed', '安全连接暂时不可用，请重试或使用局域网连接'
        finally:
            self.url = None
            try:
                await self.ended()
            except Exception:
                logging.getLogger(__name__).exception('Phone session cleanup failed')
            if self.process and self.process.returncode is None:
                self.process.terminate()
                try:
                    await asyncio.wait_for(self.process.wait(), 5)
                except asyncio.TimeoutError:
                    self.process.kill(); await self.process.wait()
            if reader:
                reader.cancel(); await asyncio.gather(reader, return_exceptions=True)
            if self.server:
                self.server.should_exit = True
            if self.server_task:
                try:
                    await asyncio.wait_for(self.server_task, 5)
                except (asyncio.TimeoutError, asyncio.CancelledError):
                    self.server_task.cancel(); await asyncio.gather(self.server_task, return_exceptions=True)
            if self.sock:
                self.sock.close()
            temp.cleanup()
            if self.state != 'failed':
                self.state = 'idle'
