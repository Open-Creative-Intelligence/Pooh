import asyncio
import base64
import hashlib
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from starlette.testclient import TestClient
from starlette.websockets import WebSocketDisconnect
from spatial_harness.app import phone_relay
from test_phone import PhoneRouteTests


class RelayDisabledTests(PhoneRouteTests):
    def test_public_relay_is_off_by_default(self):
        self.assertEqual(self.c.get('/api/phone/relay',headers=self.h).json()['state'],'disabled')
        self.assertEqual(self.c.post('/api/phone/relay',headers=self.h).status_code,403)
        r=self.f.app.state.phone_relay
        r.state,r.url='ready','https://example.app.lhr.life'
        self.assertEqual(self.c.post(f'/api/projects/{self.pid}/phone',headers=self.h,json={'relay':True}).status_code,403)
        self.assertIsNone(r.task)
        d=self.c.post(f'/api/projects/{self.pid}/phone',headers=self.h,json={}).json()
        self.assertIsNone(d['origin'])


class GatewayTests(PhoneRouteTests):
    def setUp(self):
        env=patch.dict('os.environ',{'POOH_PHONE_PUBLIC_RELAY':'1'}); env.start(); self.addCleanup(env.stop)
        super().setUp()

    def test_gateway_is_independent_and_forces_phone_role(self):
        g = TestClient(self.f.app.state.phone_relay.gateway)
        for path in ('/', '/api/bootstrap', '/api/projects', '/api/phone/relay',
                     '/app.js', '/phone/../api/bootstrap', '/phone%2f..%2fapi%2fbootstrap',
                     f'/api/projects/{self.pid}/files/work/scene.glb'):
            self.assertEqual(g.get(path).status_code, 403, path)
        for path in ('/phone', '/phone.js', '/phone-core.js', '/phone.css', '/i18n-en.js'):
            self.assertEqual(g.get(path).status_code, 200, path)
        self.assertEqual(g.get('/i18n-en.js',headers={'accept-encoding':'gzip'}).headers.get('content-encoding'),'gzip')
        self.assertEqual(g.post('/phone').status_code, 403)
        self.assertEqual(g.post('/api/phone/exchange', json={}).status_code, 400)
        d, p = self.pair()
        with g.websocket_connect('/api/phone/ws') as ws:
            ws.send_json(dict(v=1, project=self.pid, token=d['token'], seq=0, type='hello'))
            with self.assertRaises(WebSocketDisconnect): ws.receive_json()
        with g.websocket_connect('/api/phone/ws') as ws:
            ws.send_json(dict(v=1, project=self.pid, token=p['token'], seq=0, type='hello'))
            self.assertEqual(ws.receive_json()['type'], 'status')
        with self.assertRaises(WebSocketDisconnect):
            with g.websocket_connect('/api/bootstrap'): pass

    def test_relay_guard_and_ready_required(self):
        self.assertEqual(self.c.post('/api/phone/relay').status_code,403)
        self.assertEqual(self.c.get('/api/phone/relay').status_code,403)
        self.assertEqual(self.c.get('/api/phone/relay',headers=self.h).json()['state'],'idle')
        self.assertEqual(self.c.post(f'/api/projects/{self.pid}/phone',headers=self.h,json={'relay':True}).status_code,400)
        r=self.f.app.state.phone_relay
        r.state,r.url='ready','https://example.app.lhr.life'
        d=self.c.post(f'/api/projects/{self.pid}/phone',headers=self.h,json={'relay':True}).json()
        self.assertEqual(d['origin'],r.url)
        self.assertTrue(r.active())
        self.c.portal.call(r.ended)
        self.assertIsNone(self.c.get(f'/api/projects/{self.pid}/phone',headers=self.h).json())


class ClientTests(unittest.TestCase):
    def test_pinned_host_key_and_no_user_credentials(self):
        key=phone_relay.HOST_KEY.split()[2]
        digest=base64.b64encode(hashlib.sha256(base64.b64decode(key)).digest()).decode().rstrip('=')
        self.assertEqual(digest,'pG6qrBxubYfWa1Zadu/V0NUgjEDiBds/7e2xzte/QNM')
        with tempfile.TemporaryDirectory() as tmp:
            cmd=phone_relay.tunnel_command(tmp,12345)
            for option in ('StrictHostKeyChecking=yes','IdentityAgent=none','IdentityFile=none',
                           'ForwardAgent=no','80:127.0.0.1:12345','nokey@localhost.run'):
                self.assertIn(option,cmd)
            self.assertEqual((Path(tmp)/'config').read_text(),'')

    def test_only_registered_domain_events_are_used(self):
        event={'type':'run.localhost.tunnel.registered','data':{'address':'unit.app.lhr.life'}}
        self.assertEqual(phone_relay.registered_origin(json.dumps(event)),'https://unit.app.lhr.life')
        self.assertIsNone(phone_relay.registered_origin('Visit https://admin.localhost.run/'))
        for address in ('bad.lhr.life.evil.test','user@unit.lhr.life','unit.lhr.life/phone','unit.lhr.life:80'):
            event['data']['address']=address
            self.assertIsNone(phone_relay.registered_origin(json.dumps(event)))


class LifecycleTests(unittest.IsolatedAsyncioTestCase):
    async def test_failure_retry_shutdown_and_no_duplicate_start(self):
        ended=[]
        async def cleanup():ended.append(True)
        def unavailable():raise RuntimeError('offline')
        r=phone_relay.PhoneRelay(None,lambda:False,cleanup)
        with self.assertLogs(phone_relay.__name__,level='ERROR'), patch.object(phone_relay,'tunnel_command',side_effect=RuntimeError('offline')):
            r.start();task=r.task;r.start();self.assertIs(r.task,task)
            await task
        self.assertEqual(r.state,'failed');self.assertIsNone(r.url);self.assertEqual(len(ended),1)
        async def pending():
            try:await asyncio.sleep(100)
            finally:await cleanup()
        r._run=pending
        self.assertEqual(r.start()['state'],'starting');self.assertIsNot(r.task,task)
        await asyncio.sleep(0);await r.close()
        self.assertEqual(r.state,'idle');self.assertEqual(len(ended),2)

    async def test_idle_closes_process_listener_and_sessions(self):
        ended=[]
        async def cleanup():ended.append(True)
        class Server:
            started=False
            should_exit=False
            def __init__(self,config):pass
            async def serve(self,**kwargs):
                self.started=True
                while not self.should_exit:await asyncio.sleep(.001)
        class Process:
            returncode=None
            lines=0
            def __init__(self):self.stdout=self
            async def readline(self):
                self.lines+=1
                if self.lines==2:
                    await asyncio.sleep(.01)
                    return b'{"type":"run.localhost.tunnel.registered","data":{"address":"rotated.app.lhr.life"}}\n'
                if self.lines==1:return b'{"type":"run.localhost.tunnel.registered","data":{"address":"test.app.lhr.life"}}\n'
                await asyncio.Future()
            def terminate(self):self.returncode=0
            async def wait(self):return self.returncode
        process=Process()
        async def spawn(*a,**k):
            self.assertIn('-F',a);self.assertNotIn('HOME',k['env'])
            return process
        async def reachable(url):return True
        r=phone_relay.PhoneRelay(None,lambda:False,cleanup,idle_seconds=0)
        r._probe=reachable
        rotations=[]
        async def rotated(origin):rotations.append(origin)
        r.on_rotation=rotated
        r.active=lambda:not rotations
        with patch('uvicorn.Server',Server),patch('asyncio.create_subprocess_exec',spawn):
            r.start();await asyncio.wait_for(r.task,3)
        self.assertEqual(rotations,['https://rotated.app.lhr.life'])
        self.assertEqual(r.state,'idle');self.assertEqual(process.returncode,0)
        self.assertTrue(r.server_task.done());self.assertEqual(r.sock.fileno(),-1)
        self.assertEqual(ended,[True])
