import copy
import importlib.util
from pathlib import Path
import unittest

from spatial_harness.app.phone import Sessions, validate_message
import test_workbench


class PairingTests(unittest.TestCase):
    def setUp(self):
        self.now = 0
        self.hub = Sessions(lambda: self.now)

    def test_single_use_and_project_scope(self):
        s = self.hub.create('a'); token = s['pair']
        with self.assertRaises(PermissionError): self.hub.exchange('b', token, 'iPhone')
        self.hub.exchange('a', token, 'iPhone')
        with self.assertRaises(PermissionError): self.hub.exchange('a', token, 'another')
        with self.assertRaises(ValueError): self.hub.create('a')
        self.assertEqual(self.hub.auth('a', s['phone'])[1], 'phone')
        with self.assertRaises(PermissionError): self.hub.auth('b', s['phone'])

    def test_expiry_and_revocation(self):
        s = self.hub.create('a'); token = s['pair']; self.now = 601
        with self.assertRaises(PermissionError): self.hub.exchange('a', token, 'Android')
        new = self.hub.create('a'); self.assertNotEqual(token, new['pair'])
        self.hub.sessions.pop('a')
        with self.assertRaises(PermissionError): self.hub.auth('a', new['desktop'])

    def test_message_validation(self):
        m = dict(v=1, project='a', token='t', seq=1, type='pose', q=[0,0,0,1], gesture=[0,0,0,0], sensitivity=1, lens='dolly', locked=False)
        self.assertEqual(validate_message(m), m)
        for changes in ({'q':[0,0,0,0]}, {'q':[float('nan'),0,0,1]}, {'gesture':[0,0]}, {'gesture':[False,0,0,0]}, {'sensitivity':4}, {'seq':-1}, {'type':'execute'}, {'locked':1}):
            with self.subTest(changes=changes), self.assertRaises(ValueError): validate_message(dict(m, **changes))


class PhoneRouteTests(unittest.TestCase):
    def setUp(self):
        self.f = test_workbench.WorkbenchTests(); self.f.setUp(); self.addCleanup(self.f.tearDown)
        self.c, self.h, self.pid = self.f.client, self.f.headers, self.f.project['id']

    def pair(self):
        d = self.c.post(f'/api/projects/{self.pid}/phone', headers=self.h, json={}).json()
        p = self.c.post('/api/phone/exchange', json=dict(project=self.pid,token=d['pair'],name='iPhone')).json()
        return d,p

    def test_refresh_pending_qr_preserves_desktop_and_never_replaces_claimed_phone(self):
        path = f'/api/projects/{self.pid}/phone'
        first = self.c.post(path, headers=self.h, json={}).json()
        self.assertEqual(self.c.get(path, headers=self.h).json()['pair'], first['pair'])
        renew = dict(renew=first['token'])
        second = self.c.post(path, headers=self.h, json=renew).json()
        self.assertEqual(first['token'], second['token'])
        self.assertNotEqual(first['pair'], second['pair'])
        params = dict(project=self.pid, name='Phone')
        self.assertEqual(self.c.post('/api/phone/exchange', json=dict(params, token=first['pair'])).status_code, 403)
        self.assertEqual(self.c.post('/api/phone/exchange', json=dict(params, token=second['pair'])).status_code, 200)
        self.assertEqual(self.c.post(path, headers=self.h, json=renew).status_code, 400)
        self.assertIsNone(self.c.get(path, headers=self.h).json()['pair'])

    def test_boundary_and_guard(self):
        bridge = {'x-pooh-phone-bridge':'1'}
        for path in ('/', '/api/bootstrap', f'/api/projects/{self.pid}', '/vendor/three.min.js'):
            self.assertEqual(self.c.get(path, headers=bridge).status_code,403,path)
        self.assertEqual(self.c.get('/phone',headers=bridge).status_code,200)
        self.assertEqual(self.c.post(f'/api/projects/{self.pid}/phone',json={}).status_code,403)
        self.assertEqual(self.c.post(f'/api/projects/{self.pid}/phone',headers={**bridge,**self.h},json={}).status_code,403)

    def test_websocket_forward_and_disconnect(self):
        d,p = self.pair()
        def msg(s, seq, kind, **extra): return dict(v=1,project=self.pid,token=s['token'],seq=seq,type=kind,**extra)
        with self.c.websocket_connect('/api/phone/ws') as desk:
            desk.send_json(msg(d,0,'hello')); self.assertFalse(desk.receive_json()['connected'])
            with self.c.websocket_connect('/api/phone/ws',headers={'x-pooh-phone-bridge':'1'}) as phone:
                phone.send_json(msg(p,0,'hello'));self.assertTrue(phone.receive_json()['connected']);self.assertTrue(desk.receive_json()['connected'])
                phone.send_json(msg(p,1,'pose',q=[0,0,0,1],gesture=[.2,0,0,0],sensitivity=1,lens='dolly',locked=False))
                moved=desk.receive_json();self.assertEqual(moved['gesture'][0],.2);self.assertEqual(moved['token'],d['token'])
                phone.send_json(msg(p,2,'command',action='start',smoothing=.4)); self.assertTrue(desk.receive_json()['execute'])
                desk.send_json(msg(d,1,'ack',ref=2,ok=True,recording=True));self.assertTrue(phone.receive_json()['recording'])
                phone.close()
                self.assertFalse(desk.receive_json()['connected'])
        self.assertEqual(self.c.post('/api/phone/disconnect',json=p).status_code,200)
        self.assertEqual(self.c.post('/api/phone/disconnect',json=p).status_code,403)

    def test_reconnect_proves_gateway_before_sending_token(self):
        import hashlib
        import hmac
        _, phone = self.pair()
        with self.c.websocket_connect('/api/phone/ws') as ws:
            nonce = 'ab'*16
            ws.send_json(dict(type='probe', project=self.pid, nonce=nonce))
            proof = hmac.new(phone['token'].encode(), ('pooh-phone:'+nonce).encode(), hashlib.sha256).hexdigest()
            self.assertEqual(ws.receive_json(), dict(type='proof', proof=proof))
            ws.send_json(dict(v=1, project=self.pid, token=phone['token'], seq=1, type='hello'))
            self.assertEqual(ws.receive_json()['type'], 'status')

    def test_overlap_is_retryable_and_leaves_first_phone_connected(self):
        from starlette.websockets import WebSocketDisconnect
        _, p = self.pair()
        hello = dict(v=1, project=self.pid, token=p['token'], seq=0, type='hello')
        with self.c.websocket_connect('/api/phone/ws') as first:
            first.send_json(hello)
            first.receive_json()
            with self.c.websocket_connect('/api/phone/ws') as retry:
                retry.send_json(hello)
                with self.assertRaises(WebSocketDisconnect) as closed:
                    retry.receive_json()
                self.assertEqual(closed.exception.code, 1013)
            first.send_json(dict(hello, type='ping', seq=1))
            self.assertEqual(first.receive_json()['type'], 'pong')
        with self.c.websocket_connect('/api/phone/ws') as retry:
            retry.send_json(hello)
            self.assertEqual(retry.receive_json()['type'], 'status')

    def test_websocket_cannot_switch_projects_or_roles(self):
        from starlette.websockets import WebSocketDisconnect
        d,p=self.pair()
        with self.c.websocket_connect('/api/phone/ws',headers={'x-pooh-phone-bridge':'1'}) as ws:
            ws.send_json(dict(v=1,project=self.pid,token=d['token'],seq=0,type='hello'))
            with self.assertRaises(WebSocketDisconnect): ws.receive_json()
        with self.c.websocket_connect('/api/phone/ws') as ws:
            ws.send_json(dict(v=1,project=self.pid,token=p['token'],seq=0,type='hello'));ws.receive_json()
            ws.send_json(dict(v=1,project='another',token=p['token'],seq=1,type='ping'))
            with self.assertRaises(WebSocketDisconnect): ws.receive_json()


class BridgeTests(unittest.TestCase):
    def test_allowlist(self):
        spec=importlib.util.spec_from_file_location('phone_bridge',Path(__file__).resolve().parents[1]/'scripts/phone_bridge.py')
        b=importlib.util.module_from_spec(spec);spec.loader.exec_module(b)
        self.assertTrue(b.allowed('GET','/phone'))
        self.assertTrue(b.allowed('GET','/api/phone/ws',True))
        for method,path,upgrade in [('GET','/api/bootstrap',False),('GET','/phone/../api/bootstrap',False),('GET','http://localhost/phone',False),('POST','/phone',False),('GET','/phone',True),('GET','/%70hone',False)]:
            self.assertFalse(b.allowed(method,path,upgrade))

    def test_long_camera_track_validates_without_raising_actor_limit(self):
        from spatial_harness.app.previs_stage import empty, validate
        doc=empty();key=dict(id='k',name='',t=0,position=[0,0,1],target=[0,0,0],focal=35,ease='linear',roll=0)
        doc['cameras']=[dict(id='phone',name='Handheld 1',follow=None,keys=[dict(key,t=i/30) for i in range(1801)])]
        validate(doc)
        doc['cameras'][0]['keys'].append(dict(key,t=60))
        with self.assertRaises(ValueError):validate(doc)

class ProPhoneTests(unittest.TestCase):
    def frame(self, **changes):
        import base64
        from io import BytesIO
        from PIL import Image
        image=BytesIO();Image.new('RGB',(480,270)).save(image,format='JPEG')
        return dict(v=1, project='p', token='cap', seq=1, type='frame', width=480, height=270,
                    aspect=16/9, t=0, duration=5, focal=35, recording=False, camera='Camera 1', shot='Shot 1',
                    image='data:image/jpeg;base64,'+base64.b64encode(image.getvalue()).decode(), **changes)

    def test_frame_validation_and_extended_controls(self):
        import base64
        m=self.frame();validate_message(m)
        for change in ({'image':'data:image/png;base64,AA=='},{'image':'data:image/jpeg;base64,!!'},
                       {'image':'data:image/jpeg;base64,'+base64.b64encode(b'\xff\xd8'+b'x'*(60*1024)+b'\xff\xd9').decode()},
                       {'width':481},{'width':479},{'height':0},{'recording':1},{'camera':'x'*81},{'t':float('nan')}):
            with self.subTest(change=list(change)),self.assertRaises(ValueError):validate_message(dict(m,**change))
        jpeg=base64.b64decode(m['image'][23:])
        maximum=jpeg[:-2]+b'\0'*(60*1024-len(jpeg))+jpeg[-2:]
        validate_message(dict(m,image='data:image/jpeg;base64,'+base64.b64encode(maximum).decode()))
        pose=dict(v=1,project='p',token='cap',seq=1,type='pose',q=[0,0,0,1],gesture=[0]*6,sensitivity=1,lens='dolly',locked=True,focal=35)
        validate_message(pose)
        for change in ({'gesture':[0]*5},{'gesture':[0]*5+[float('inf')]},{'focal':86}):
            with self.assertRaises(ValueError):validate_message(dict(pose,**change))

    def test_preview_only_to_phone_bounded_frames_in_flight(self):
        from starlette.websockets import WebSocketDisconnect
        f=PhoneRouteTests();f.setUp();self.addCleanup(f.doCleanups)
        d,p=f.pair()
        def msg(s,seq,kind,**extra):return dict(v=1,project=f.pid,token=s['token'],seq=seq,type=kind,**extra)
        frame=self.frame();payload={k:v for k,v in frame.items() if k not in ('v','project','token','seq','type')}
        with f.c.websocket_connect('/api/phone/ws') as desk:
            desk.send_json(msg(d,0,'hello'));desk.receive_json()
            with f.c.websocket_connect('/api/phone/ws') as phone:
                phone.send_json(msg(p,0,'hello'));phone.receive_json();desk.receive_json()
                phone.send_json(msg(p,1,'preview',enabled=True));desk.receive_json()
                for seq in range(1,3):
                    desk.send_json(msg(d,seq,'frame',**payload));self.assertEqual(phone.receive_json()['seq'],seq)
                desk.send_json(msg(d,5,'frame',**payload))
                desk.send_json(msg(d,6,'ping'));desk.receive_json() # barrier: third frame was discarded
                phone.send_json(msg(p,2,'ping'));self.assertEqual(phone.receive_json()['type'],'pong')
                phone.send_json(msg(p,3,'preview',enabled=True,received=1));desk.receive_json()
                desk.send_json(msg(d,7,'frame',**payload));self.assertEqual(phone.receive_json()['seq'],7)
                # Lost receipts must not wedge the server after the phone re-subscribes.
                phone.send_json(msg(p,4,'preview',enabled=True));desk.receive_json()
                for seq in range(8,10):
                    desk.send_json(msg(d,seq,'frame',**payload));self.assertEqual(phone.receive_json()['seq'],seq)
                phone.send_json(msg(p,5,'frame',**payload))
                with self.assertRaises(WebSocketDisconnect):phone.receive_json()

    def test_frame_rate_limit(self):
        from starlette.websockets import WebSocketDisconnect
        f=PhoneRouteTests();f.setUp();self.addCleanup(f.doCleanups)
        d,p=f.pair();frame=dict(self.frame(),project=f.pid,token=d['token'])
        with f.c.websocket_connect('/api/phone/ws') as desk:
            desk.send_json(dict(v=1,project=f.pid,token=d['token'],seq=0,type='hello'));desk.receive_json()
            for seq in range(1,12):desk.send_json(dict(frame,seq=seq))
            desk.send_json(dict(v=1,project=f.pid,token=d['token'],seq=12,type='ping'))
            self.assertEqual(desk.receive_json()['type'],'pong')
