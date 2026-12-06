"""Ephemeral project-scoped virtual camera capabilities. No project writes."""
import asyncio
import os
from .phone_protocol import COMMON, StreamGuard, acknowledge, decode_frame, encode_frame, reserve_frame, validate_message
import hashlib
import hmac
import ipaddress
import json
import logging
import secrets
import time

from starlette.applications import Starlette
from starlette.middleware.gzip import GZipMiddleware
from starlette.responses import FileResponse, JSONResponse
from starlette.routing import Route, WebSocketRoute
from starlette.websockets import WebSocketDisconnect

PHONE_FILES = {'/phone', '/phone.html', '/phone.js', '/phone-core.js', '/phone.css',
               '/phone-transport.js', '/i18n.js', '/i18n-en.js'}
PHONE_API = {'/api/phone/exchange', '/api/phone/disconnect', '/api/phone/verify', '/api/phone/ws'}


def phone_path(path):
    return path in PHONE_FILES | PHONE_API


class PhoneBoundary:
    """The bridge always marks requests; a marker never grants desktop authority."""
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope['type'] in ('http', 'websocket'):
            headers = dict(scope.get('headers', []))
            client = (scope.get('client') or ('127.0.0.1',))[0]
            try:
                local = ipaddress.ip_address(client).is_loopback
            except ValueError:
                local = client == 'testclient'
            remote = b'x-pooh-phone-bridge' in headers or not local
            scope['phone_remote'] = remote
            if remote and not phone_path(scope['path']):
                if scope['type'] == 'websocket':
                    await send({'type': 'websocket.close', 'code': 4403})
                else:
                    await JSONResponse({'error': 'Phone access only'}, status_code=403)(scope, receive, send)
                return
        await self.app(scope, receive, send)


class Sessions:
    def __init__(self, clock=time.monotonic):
        self.clock, self.sessions = clock, {}

    def create(self, project):
        self.prune()
        if project in self.sessions:
            raise ValueError('请先断开已连接的手机')
        s = dict(project=project, pair=secrets.token_urlsafe(32), code=f'{secrets.randbelow(1000000):06}',
                 expires=self.clock()+600, desktop=secrets.token_urlsafe(32), phone=None,
                 name='', peers={}, revoked=asyncio.Event(), last=self.clock())
        self.sessions[project] = s
        return s

    def prune(self):
        for pid, s in list(self.sessions.items()):
            if (not s['phone'] and self.clock() >= s['expires']) or self.clock()-s['last'] > 3600:
                self.end(pid)

    def end(self, project):
        s = self.sessions.pop(project, None)
        if s is not None:
            s['revoked'].set()

    def exchange(self, project, token, name):
        if not isinstance(project, str):
            raise ValueError('Invalid project')
        self.prune()
        s = self.sessions.get(project)
        if not s or not isinstance(token, str) or not s['pair'] or not secrets.compare_digest(s['pair'], token):
            raise PermissionError('配对已失效，请重新扫码')
        if not isinstance(name, str) or not 1 <= len(name.strip()) <= 60:
            raise ValueError('Invalid device name')
        s.update(pair=None, phone=secrets.token_urlsafe(32), name=''.join(c for c in name.strip() if c.isprintable()), last=self.clock())
        return s

    def auth(self, project, token):
        if not isinstance(project, str):
            raise ValueError('Invalid project')
        self.prune()
        s = self.sessions.get(project)
        if s and isinstance(token, str):
            for role in ('desktop', 'phone'):
                if s[role] and secrets.compare_digest(s[role], token):
                    s['last'] = self.clock()
                    return s, role
        raise PermissionError('配对已失效，请重新扫码')


def routes(store, guard, body, web):
    hub = Sessions()

    async def send(s, ws, role, value):
        packet = dict(value, v=1, project=s['project'], token=s[role])
        raw = packet.pop('_jpeg', None)
        if raw is None:
            await ws.send_json(packet)
        else:
            await ws.send_bytes(encode_frame(packet, raw))

    async def broadcast(s, value, roles=('desktop', 'phone')):
        for ws, role in list(s['peers'].items()):
            if role in roles:
                try:
                    await asyncio.wait_for(send(s, ws, role, value), 3)
                except asyncio.TimeoutError:
                    # Wake the client transport so it can rejoin the same session.
                    try:
                        await ws.close(code=1013)
                    except (RuntimeError, WebSocketDisconnect):
                        pass
                except (RuntimeError, WebSocketDisconnect):
                    s['peers'].pop(ws, None)

    async def status(s):
        desks = [w for w, r in s['peers'].items() if r == 'desktop']
        for ws, role in list(s['peers'].items()):
            try:
                await send(s, ws, role, dict(type='status', name=s['name'], localAllowed=not s.get('relay') and len(desks)==1, primary=bool(desks and ws is desks[0]),
                           connected=all(r in s['peers'].values() for r in ('desktop', 'phone'))))
            except (RuntimeError, WebSocketDisconnect):
                s['peers'].pop(ws, None)

    async def create(request):
        await guard(request)
        pid = request.path_params['pid']
        store.project(pid)
        options = await body(request, 2048)
        automatic = options.get('relay') is True
        if automatic and not public_relay:
            raise PermissionError('自动连接未开启；请使用局域网连接')
        if automatic and relay.state != 'ready':
            raise ValueError('安全连接尚未就绪，请重试')
        renew = options.get('renew')
        hub.prune()
        existing = hub.sessions.get(pid)
        if renew is not None and existing:
            _, role = hub.auth(pid, renew)
            if role != 'desktop' or not existing['pair']:
                raise ValueError('请先断开已连接的手机')
            # Rotate the unclaimed QR atomically with exchange, keeping desktop peers.
            existing.update(pair=secrets.token_urlsafe(32), code=f'{secrets.randbelow(1000000):06}',
                            expires=hub.clock()+600)
            s = existing
        else:
            s = hub.create(pid)
        s['relay'] = automatic
        invite = dict(pair=s['pair'], code=s['code'], expires_in=600, origin=relay.url if automatic else None)
        if renew is not None and existing:
            await broadcast(s, dict(type='invitation', **invite), ('desktop',))
        return JSONResponse(dict(project=pid, token=s['desktop'], **invite), headers={'Cache-Control': 'no-store'})

    async def attach(request):
        await guard(request)
        hub.prune()
        s = hub.sessions.get(request.path_params['pid'])
        return JSONResponse(None if not s else dict(project=s['project'], token=s['desktop'],
                            pair=s['pair'], code=s['code'], origin=relay.url if s.get('relay') else None,
                            expires_in=max(0, s['expires']-hub.clock())), headers={'Cache-Control': 'no-store'})

    async def exchange(request):
        b = await body(request, 2048)
        s = hub.exchange(b.get('project'), b.get('token'), b.get('name'))
        await status(s)
        return JSONResponse(dict(project=s['project'], token=s['phone'], code=s['code']), headers={'Cache-Control': 'no-store'})

    async def verify(request):
        b = await body(request, 2048)
        s, role = hub.auth(b.get('project'), b.get('token'))
        if b.get('watch') is True:
            try:
                await asyncio.wait_for(s['revoked'].wait(), 10)
            except asyncio.TimeoutError:
                pass
            s, role = hub.auth(b.get('project'), b.get('token'))
        return JSONResponse(dict(project=s['project'], role=role, expires=time.time()+3600),
                            headers={'Cache-Control':'no-store'})

    async def disconnect(request):
        b = await body(request, 2048)
        s, _ = hub.auth(b.get('project'), b.get('token'))
        hub.end(s['project'])
        await broadcast(s, dict(type='ended'))
        for ws in list(s['peers']):
            await ws.close(code=1000)
        return JSONResponse({'ok': True})

    async def socket(ws):
        await ws.accept()
        s = None
        try:
            async def read(timeout=30):
                event = await asyncio.wait_for(ws.receive(), timeout)
                if event['type'] == 'websocket.disconnect':
                    raise WebSocketDisconnect()
                if event.get('bytes') is not None:
                    meta, jpeg = decode_frame(event['bytes'])
                    return dict(meta, _jpeg=jpeg)
                raw = event['text']
                if len(raw) > 84*1024:
                    raise ValueError('Message too large')
                value = json.loads(raw)
                if len(raw) > 4096 and (not isinstance(value, dict) or value.get('type') != 'frame'):
                    raise ValueError('Message too large')
                if isinstance(value, dict) and '_jpeg' in value:
                    raise ValueError('Invalid envelope')
                return validate_message(value)
            # A reconnect may target a rotated public hostname. Prove this is
            # the paired server before the phone discloses its session token.
            first = await asyncio.wait_for(ws.receive_text(), 8)
            if len(first) > 4096:
                raise ValueError('Handshake too large')
            m = json.loads(first)
            if isinstance(m, dict) and m.get('type') == 'probe':
                nonce, project = m.get('nonce'), m.get('project')
                if not isinstance(nonce, str) or len(nonce) != 32 or not isinstance(project, str):
                    raise ValueError('Invalid challenge')
                candidate = hub.sessions.get(project)
                if not candidate or not candidate['phone']:
                    raise PermissionError('Session expired')
                proof = hmac.new(candidate['phone'].encode(), ('pooh-phone:'+nonce).encode(), hashlib.sha256).hexdigest()
                await ws.send_json(dict(type='proof', proof=proof))
                m = await read(timeout=8)
            else:
                m = validate_message(m)
            s, role = hub.auth(m['project'], m['token'])
            if m['type'] != 'hello' or (role == 'desktop' and ws.scope.get('phone_remote')):
                raise PermissionError('Invalid role')
            if role == 'phone' and role in s['peers'].values():
                await ws.close(code=1013)
                return
            s['peers'][ws] = role
            await status(s)
            if role == 'phone' and s.get('relay') and relay.url:
                await send(s, ws, role, dict(type='relay_origin', origin=relay.url))
            guard = StreamGuard(s['project'], role, m['seq'])
            while True:
                m = await read()
                current, checked_role = hub.auth(m['project'], m['token'])
                if current is not s or checked_role != role:
                    raise PermissionError('Invalid session')
                guard.accept(m)
                if role == 'phone' and m['type'] == 'bye':
                    hub.end(s['project'])
                    await broadcast(s, dict(type='ended'))
                    break
                if m['type'] == 'ping':
                    await send(s, ws, role, {'type': 'pong', 'seq': m['seq']})
                elif m['type'] in COMMON or m['type'] == 'bridge_offer':
                    desks = [w for w,r in s['peers'].items() if r=='desktop']
                    if role=='phone' and desks:
                        await send(s, desks[0], 'desktop', m)
                    elif role=='desktop' and desks and ws is desks[0]:
                        await broadcast(s, m, ('phone',))
                elif role == 'phone' and m['type'] in ('pose', 'command'):
                    # Only the first desktop executes commands; every desktop receives poses.
                    desks = [w for w, r in s['peers'].items() if r == 'desktop']
                    for i, desk in enumerate(desks):
                        await send(s, desk, 'desktop', dict(m, execute=i == 0))
                elif role == 'phone' and m['type'] == 'preview':
                    s['preview'] = m['enabled']
                    pending = s.setdefault('frame_pending', {})
                    acknowledge(pending, m)
                    await broadcast(s, m, ('desktop',))
                elif role == 'desktop' and m['type'] in ('frame', 'telemetry'):
                    desks = [w for w, r in s['peers'].items() if r == 'desktop']
                    if not desks or ws is not desks[0]:
                        continue
                    if m['type'] == 'frame':
                        binary = '_jpeg' in m
                        size = len(m['_jpeg']) if binary else (len(m['image'])-23)*3//4
                        if (not s.get('preview') or 'phone' not in s['peers'].values() or not guard.frame_slot(binary)
                                or not reserve_frame(s.setdefault('frame_pending', {}),m['seq'],size,ws,binary)):
                            continue
                    await broadcast(s, m, ('phone',))
                elif role == 'desktop' and m['type'] == 'ack':
                    # Bounded acknowledgement fields, never arbitrary project data.
                    await broadcast(s, {'type': 'ack', 'ref': m.get('ref'), 'ok': m.get('ok') is True,
                                        'recording': m.get('recording') is True,
                                        'message': str(m.get('message', ''))[:160]}, ('phone',))
                else:
                    raise PermissionError('Invalid role message')
        except (ValueError, PermissionError, KeyError, TypeError, asyncio.TimeoutError, WebSocketDisconnect, RuntimeError) as exc:
            if isinstance(exc, (ValueError, PermissionError)):
                logging.getLogger(__name__).info('Phone protocol rejected: %s', str(exc))
            try:
                await ws.close(code=4403 if isinstance(exc, (ValueError, PermissionError, KeyError, TypeError)) else 1012)
            except (RuntimeError, WebSocketDisconnect):
                pass
        finally:
            if s and ws in s['peers']:
                s['peers'].pop(ws, None)
                if role == 'phone':
                    s['frame_pending'] = {}
                else:
                    s['frame_pending'] = {k:v for k,v in s.get('frame_pending', {}).items() if v[0] is not ws}
                if role == 'phone':
                    s['preview'] = False
                await status(s)

    async def page(request):
        return FileResponse(web / 'phone.html', headers={'Cache-Control': 'no-store', 'Referrer-Policy': 'no-referrer'})

    from spatial_harness.app.phone_relay import PhoneGateway, PhoneRelay

    async def static(request):
        return FileResponse(web / request.url.path.lstrip('/'),
                            headers={'Referrer-Policy': 'no-referrer'})

    public = [Route('/phone', page), Route('/api/phone/verify', verify, methods=['POST']), Route('/api/phone/exchange', exchange, methods=['POST']),
              Route('/api/phone/disconnect', disconnect, methods=['POST']),
              WebSocketRoute('/api/phone/ws', socket)]
    async def error(request, exc):
        return JSONResponse({'error': str(exc)}, status_code=403 if isinstance(exc, PermissionError) else 400)

    gateway = PhoneGateway(GZipMiddleware(Starlette(routes=public + [
        Route(path, static) for path in sorted(PHONE_FILES - {'/phone'})
    ], exception_handlers={ValueError: error, PermissionError: error})), PHONE_FILES)

    def active():
        hub.prune()
        return any(s.get('relay') and (not s['phone'] or bool(s['peers']))
                   for s in hub.sessions.values())

    async def ended():
        for pid, s in list(hub.sessions.items()):
            if s.get('relay'):
                hub.end(pid)
                await broadcast(s, dict(type='ended'))
                for ws in list(s['peers']):
                    try:
                        await ws.close(code=1012)
                    except (RuntimeError, WebSocketDisconnect):
                        pass

    relay = PhoneRelay(gateway, active, ended)
    # The public relay sends pairing, poses and preview frames through a third-party
    # service (localhost.run). Off unless the operator opts in explicitly.
    public_relay = os.environ.get('POOH_PHONE_PUBLIC_RELAY') == '1'

    async def rotated(origin):
        for s in list(hub.sessions.values()):
            if s.get('relay'):
                await broadcast(s, dict(type='relay_origin', origin=origin))

    relay.on_rotation = rotated

    async def prepare(request):
        await guard(request)
        if not public_relay:
            if request.method == 'POST':
                raise PermissionError('自动连接未开启；请使用局域网连接')
            return JSONResponse(dict(state='disabled', url=None, message=None), headers={'Cache-Control': 'no-store'})
        data = relay.start() if request.method == 'POST' else relay.snapshot()
        return JSONResponse(data, headers={'Cache-Control': 'no-store'})

    return public + [Route('/api/phone/relay', prepare, methods=['GET', 'POST']),
                     Route('/api/projects/{pid}/phone', create, methods=['POST']),
                     Route('/api/projects/{pid}/phone', attach)], relay
