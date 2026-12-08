"""Login lifecycle and HTTP boundaries, using an offline official-CLI-shaped peer."""
import asyncio
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import AsyncMock, patch

from starlette.testclient import TestClient

from spatial_harness.agent.acp_connection import ACPConnection
from spatial_harness.agent.codex_connection import CodexConnectionError
from spatial_harness.agent.minimax_login import MiniMaxLogin, authorization_link
from spatial_harness.app.workbench import create_app


PEER = r'''
import sys, time
mode = sys.argv[1]
assert sys.argv[2:] == ['login', '--no-browser', '--region', 'global']
if mode == 'silent': time.sleep(60)
if mode == 'unsafe': print('Open: https://account.minimax.io.attacker.example/oauth-authorize', flush=True)
else: print('Open: https://account.minimax.io/oauth-authorize?user_code=TEST-1234', flush=True)
print('Code: TEST-1234', flush=True)
print('PRIVATE PROVIDER ERROR ACCESS_TOKEN=not-for-the-browser', flush=True)
if mode in ('wait', 'unsafe'): time.sleep(60)
else:
 time.sleep(.1)
 sys.exit(1 if mode == 'fail' else 0)
'''


class LoginTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.login = MiniMaxLogin(timeout=2, startup_timeout=.2)

    async def asyncTearDown(self):
        await self.login.cancel()

    async def start(self, mode):
        return await self.login.start([sys.executable, '-u', '-c', PEER, mode], dict(os.environ), 'global')

    async def test_pending_idempotence_region_and_cancel(self):
        state = await self.start('wait')
        self.assertEqual(state['status'], 'waiting')
        self.assertEqual(state['user_code'], 'TEST-1234')
        process = self.login.process
        await self.start('wait')
        self.assertIs(self.login.process, process)
        with self.assertRaises(CodexConnectionError):
            await self.login.start([], {}, 'cn')
        await self.login.cancel()
        self.assertIsNotNone(process.returncode)
        self.assertEqual(self.login.view()['status'], 'cancelled')
        self.assertNotIn('user_code', self.login.view())
        self.assertNotIn('verification_url', self.login.view())

    async def test_success_failure_and_secrets(self):
        for mode, expected in [('success', 'succeeded'), ('fail', 'failed')]:
            with self.subTest(mode=mode):
                await self.start(mode)
                await self.login.task
                state = self.login.view()
                self.assertEqual(state['status'], expected)
                self.assertNotIn('TEST-1234', str(state))
                self.assertNotIn('ACCESS_TOKEN', str(state))
                self.assertNotIn('PRIVATE', str(state))

    async def test_unsafe_and_stalled_output_stops_process(self):
        for mode in ('unsafe', 'silent'):
            with self.subTest(mode=mode):
                await self.start(mode)
                await self.login.task
                self.assertEqual(self.login.view()['status'], 'failed')
                self.assertIsNotNone(self.login.process.returncode)
                self.assertNotIn('verification_url', self.login.view())

    async def test_pending_login_blocks_acp_execution(self):
        bridge = ACPConnection('minimax')
        bridge.login = self.login
        await self.start('wait')
        with self.assertRaises(CodexConnectionError):
            bridge.require_idle()
        with self.assertRaises(CodexConnectionError):
            await bridge._rpc('thread/start', {})
        view = await bridge.status()
        self.assertFalse(view['execution_ready'])
        self.assertEqual(view['login']['status'], 'waiting')
        self.assertIsNone(bridge.process)

    async def test_busy_agent_rejects_login_without_stopping_it(self):
        bridge = ACPConnection('minimax')
        async with bridge.execution_lock:
            with self.assertRaises(CodexConnectionError):
                await bridge.start_login()
            with self.assertRaises(CodexConnectionError):
                await bridge.cancel_login()
        self.assertIsNone(bridge.login.process)

    def test_official_links_only(self):
        self.assertEqual(authorization_link('https://account.minimax.cn/oauth-authorize?user_code=ABCD'),
                         'https://account.minimax.cn/oauth-authorize?user_code=ABCD')
        for value in ['http://account.minimax.cn/', 'https://account.minimax.io.attacker.example/',
                      'https://name@account.minimax.io/', 'javascript:alert(1)', 'https://account.minimax.io/#token']:
            with self.assertRaises(CodexConnectionError):
                authorization_link(value)


class LoginRouteTests(unittest.TestCase):
    def test_guarded_login_cancel_and_validation(self):
        with tempfile.TemporaryDirectory() as directory:
            bridge = ACPConnection('minimax')
            bridge.start_login = AsyncMock(return_value={'login': {'status': 'waiting'}, 'execution_ready': False})
            bridge.cancel_login = AsyncMock(return_value={'login': {'status': 'cancelled'}, 'execution_ready': False})
            app = create_app(Path(directory), agent_connections={'minimax': bridge}, codex_connection=AsyncMock())
            with TestClient(app) as client:
                base = '/api/agents/minimax/connection'
                token = {'x-workbench-token': client.get('/api/bootstrap').json()['token']}
                for suffix in ('login', 'cancel'):
                    self.assertEqual(client.post(base + '/' + suffix, json={}).status_code, 403)
                    self.assertEqual(client.post(base + '/' + suffix, headers={**token, 'origin': 'https://other.example'}, json={}).status_code, 403)
                self.assertEqual(client.post(base + '/login', headers=token, json={'unexpected': 'value'}).status_code, 400)
                response = client.post(base + '/login', headers=token, json={'region': 'global'})
                self.assertEqual(response.status_code, 200)
                self.assertEqual(response.headers['cache-control'], 'no-store')
                bridge.start_login.assert_awaited_once_with('global')
                response = client.post(base + '/cancel', headers=token, json={})
                self.assertEqual(response.json()['login']['status'], 'cancelled')
                bridge.cancel_login.assert_awaited_once()
                response = client.post('/api/agents/deepseek-harness/connection/login', headers=token, json={})
                self.assertEqual(response.status_code, 409)
                self.assertNotIn('Traceback', response.text)
