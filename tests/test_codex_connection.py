import asyncio
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import AsyncMock, patch

from starlette.testclient import TestClient

from spatial_harness.agent.codex_connection import CodexConnection, CodexConnectionError, device_link
from spatial_harness.app.workbench import create_app


FAKE_SERVER = '''
import json, os, sys
scenario=sys.argv[1]
connected=False
for line in sys.stdin:
    request=json.loads(line)
    if 'id' not in request: continue
    method=request['method']
    result={}
    if method=='initialize':
        assert 'OPENAI_API_KEY' not in os.environ
        assert 'CODEX_API_KEY' not in os.environ
    elif scenario=='crash': sys.exit(1)
    elif scenario=='timeout': continue
    elif scenario=='error':
        print(json.dumps({'id':request['id'],'error':{'message':'secret-should-not-escape'}}),flush=True)
        continue
    elif method=='account/read':
        result={'account':({'type':'chatgpt','planType':'plus','email':'private@example.com',
                           'accessToken':'secret-should-not-escape'} if connected else None)}
    elif method=='account/login/start':
        result={'type':'chatgptDeviceCode','loginId':'fake-id','userCode':'ABCD-1234',
                'verificationUrl':'https://auth.openai.com/codex/device','accessToken':'secret-should-not-escape'}
        if scenario=='badurl': result['verificationUrl']='https://auth.openai.com.attacker.test/codex/device'
        if scenario=='badcode': result['userCode']='<script>'
        if scenario=='complete': connected=True
    elif method=='account/logout': connected=False
    elif method=='model/list':
        assert request['params']['includeHidden'] is False
        if request['params'].get('cursor'):
            result={'data':[{'model':'model-b','displayName':'Model B','inputModalities':['text']},
                            {'model':'hidden-model','hidden':True}], 'nextCursor':None}
        else:
            result={'data':[{'model':'model-a','displayName':'Model A','isDefault':True,'supportedReasoningEfforts':[{'reasoningEffort':'low'},{'reasoningEffort':'medium'}], 'defaultReasoningEffort':'medium',
                             'accessToken':'secret-should-not-escape'}], 'nextCursor':'page-2'}
    print(json.dumps({'id':request['id'],'result':result}),flush=True)
    if method=='account/login/start' and scenario=='complete':
        print(json.dumps({'method':'account/login/completed','params':{'loginId':'fake-id','success':True}}),flush=True)
'''


class BridgeTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.script = self.root / 'fake_server.py'
        self.script.write_text(FAKE_SERVER)
        self.bridges = []

    def bridge(self, scenario='normal', timeout=2):
        bridge = CodexConnection(directory=self.root / scenario,
                                 command=[sys.executable, str(self.script), scenario], timeout=timeout)
        self.bridges.append(bridge)
        return bridge

    async def asyncTearDown(self):
        for bridge in self.bridges:
            await bridge.close()
        self.temp.cleanup()

    async def test_login_roundtrip_redacts_secrets_and_reports_execution_connection(self):
        bridge = self.bridge('complete')
        with patch.dict(os.environ, {'OPENAI_API_KEY': 'secret-should-not-escape', 'CODEX_API_KEY': 'secret'}):
            self.assertFalse((await bridge.status())['connected'])
            login = await bridge.start_login()
            self.assertEqual(set(login), {'verification_url', 'user_code'})
            report = await bridge.status()
        self.assertTrue(report['connected'])
        self.assertTrue(report['execution_ready'])
        self.assertFalse(report['usage_verified'])
        self.assertNotIn('secret', json.dumps(report))
        self.assertNotIn('private@example.com', json.dumps(report))
        await bridge.logout()
        self.assertFalse((await bridge.status())['connected'])

    async def test_pending_cancel_repeated_click_and_expiration(self):
        bridge = self.bridge()
        await bridge.start_login()
        sequence = bridge.sequence
        await bridge.start_login()
        self.assertEqual(bridge.sequence, sequence)
        self.assertEqual((await bridge.status())['status'], 'pending')
        await bridge.cancel_login()
        self.assertIsNone((await bridge.status())['login'])
        await bridge.start_login()
        bridge.login['deadline'] = 0
        report = await bridge.status()
        self.assertEqual(report['status'], 'login_failed')
        self.assertIsNone(report['login'])

    async def test_model_catalog_pages_auth_redaction_and_selection(self):
        bridge = self.bridge('complete')
        with self.assertRaisesRegex(CodexConnectionError, '连接 ChatGPT'):
            await bridge.models()
        await bridge.start_login()
        catalog = await bridge.models()
        self.assertEqual([m['model'] for m in catalog['models']], ['model-a','model-b'])
        self.assertTrue(catalog['models'][0]['supports_images'])
        self.assertNotIn('secret', json.dumps(catalog))
        await bridge.validate_model('model-a')
        await bridge.validate_effort('model-a','medium')
        self.assertEqual(catalog['models'][0]['reasoning_efforts'], ['low','medium'])
        with self.assertRaises(CodexConnectionError): await bridge.validate_effort('model-a','ultra')
        with self.assertRaises(CodexConnectionError): await bridge.validate_effort(None,'medium')
        with self.assertRaisesRegex(CodexConnectionError, '可用列表'):
            await bridge.validate_model('missing')
        with self.assertRaisesRegex(CodexConnectionError, '不支持'):
            await bridge.validate_model('model-b')
        async with bridge.execution_lock:
            with self.assertRaises(CodexConnectionError): await bridge.models()

    async def test_failed_login_and_stale_notification(self):
        bridge = self.bridge()
        await bridge.start_login()
        bridge.login_event = {'id': 'old-id', 'success': False}
        self.assertEqual((await bridge.status())['status'], 'pending')
        bridge.login_event = {'id': 'fake-id', 'success': False}
        self.assertEqual((await bridge.status())['status'], 'login_failed')

    async def test_protocol_error_is_public_and_timeout_reaps_process(self):
        for scenario in ('error', 'crash', 'timeout'):
            with self.subTest(scenario=scenario):
                bridge = self.bridge(scenario, timeout=.5)
                with self.assertRaises(CodexConnectionError) as error:
                    await bridge.status()
                self.assertNotIn('secret', str(error.exception))
                if scenario == 'timeout': self.assertIsNone(bridge.process)

    async def test_untrusted_login_payload_closes_server(self):
        for scenario in ('badurl', 'badcode'):
            bridge = self.bridge(scenario)
            with self.assertRaises(CodexConnectionError):
                await bridge.start_login()
            self.assertIsNone(bridge.process)

    async def test_no_binary_and_no_reuse_of_desktop_credentials(self):
        bridge = CodexConnection(directory=self.root / 'unused')
        with patch.dict(os.environ, {}, clear=True), patch('shutil.which', return_value=None):
            with self.assertRaisesRegex(CodexConnectionError, '尚未安装'):
                await bridge.status()
        self.assertFalse(bridge.directory.exists())
        same_home = self.bridge()
        with patch.dict(os.environ, {'CODEX_HOME': str(same_home.directory)}):
            with self.assertRaisesRegex(CodexConnectionError, '分开'):
                await same_home.status()

    async def test_close_reaps_and_can_reconnect(self):
        bridge = self.bridge()
        await bridge.status()
        process = bridge.process
        await bridge.close()
        self.assertIsNotNone(process.returncode)
        await bridge.status()
        self.assertNotEqual(bridge.process.pid, process.pid)


class RouteTests(unittest.TestCase):
    def test_auth_all_endpoints_origin_and_lazy_start(self):
        bridge = AsyncMock()
        bridge.status.return_value = {'connected': False, 'execution_ready': False}
        bridge.models.return_value = {'models': []}
        bridge.start_login.return_value = {'verification_url': 'https://auth.openai.com/codex/device', 'user_code': 'ABCD-1234'}
        with tempfile.TemporaryDirectory() as root:
            with TestClient(create_app(Path(root), codex_connection=bridge)) as client:
                headers = {'x-workbench-token': client.get('/api/bootstrap').json()['token']}
                bridge.status.assert_not_awaited()
                for method, url in [('GET', '/api/codex/models'), ('GET', '/api/codex/connection'), ('DELETE', '/api/codex/connection'),
                                    ('POST', '/api/codex/connection/login'), ('POST', '/api/codex/connection/cancel')]:
                    self.assertEqual(client.request(method, url).status_code, 403)
                    self.assertEqual(client.request(method, url, headers={**headers, 'origin': 'https://evil.test'}).status_code, 403)
                    response = client.request(method, url, headers=headers)
                    self.assertEqual(response.status_code, 200)
                    self.assertEqual(response.headers['cache-control'], 'no-store')
                    self.assertFalse(response.json().get('execution_ready'))
                self.assertEqual(list(Path(root).iterdir()), [])
            bridge.close.assert_awaited_once()

    def test_unavailable_keeps_api_connection_separate(self):
        bridge = AsyncMock()
        bridge.status.side_effect = CodexConnectionError('请安装 Codex')
        with tempfile.TemporaryDirectory() as root, TestClient(create_app(Path(root), codex_connection=bridge)) as client:
            headers = {'x-workbench-token': client.get('/api/bootstrap').json()['token']}
            result = client.get('/api/codex/connection', headers=headers)
            self.assertEqual(result.status_code, 503)
            self.assertFalse(result.json()['connected'])
            self.assertFalse(client.get('/api/connection').json()['connected'])

    def test_device_link_allowlist(self):
        for link in ['javascript:alert(1)', 'https://auth.openai.com@evil.test/codex/device',
                     'http://auth.openai.com/codex/device', 'https://auth.openai.com/codex/device?token=secret',
                     None]:
            with self.assertRaises(CodexConnectionError): device_link(link)
