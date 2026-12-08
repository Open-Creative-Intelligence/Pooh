"""Protocol and routing regressions with an offline ACP subprocess, not model quality tests."""
import asyncio
import base64
import json
import os
from pathlib import Path
import sys
import tempfile
import time
import unittest
from unittest.mock import AsyncMock, patch

from starlette.testclient import TestClient

from spatial_harness.agent.acp_connection import ACPConnection, account_model
from spatial_harness.agent.codex_runtime import run
from spatial_harness.app.workbench import create_app
from spatial_harness.core import Workspace


# Model identifiers and grouped config options follow the official ACP contracts.
PEER = r'''
import json, os, sys
from pathlib import Path
provider, mode = sys.argv[1:]
assert not os.getenv('DEEPSEEK_API_KEY')
assert not os.getenv('SPATIAL_RUNTIME_KEY')
sessions = {}; count = 0; pending = None
model = 'minimax/test-model#thinking' if provider == 'minimax' else '["deepseek-account","test-model"]'
def send(v): print(json.dumps({'jsonrpc':'2.0', **v}), flush=True)
def update(s, **u): send({'method':'session/update', 'params':{'sessionId':s, 'update':u}})
def config(value):
 rows = [] if mode == 'signed-out' else [{'value': model, 'name':'Account model'}]
 rows += [{'value':'["deepseek-official","api-only"]', 'name':'API key model'}]
 return {'configOptions':[
  {'id':'model', 'category':'model', 'type':'select', 'currentValue': value, 'options':[{'group':'models','options':rows}]},
  {'id':'permissionMode', 'type':'select', 'currentValue':'default', 'options':[{'value':'default','name':'Default'}]},
  {'id':'reasoning_effort', 'category':'thought_level', 'type':'select','currentValue':'high', 'options':[{'value':'high','name':'High'}]}]}
for line in sys.stdin:
 r = json.loads(line); m = r.get('method'); p = r.get('params', {}); v = {}
 if m == 'initialize':
  v = {'protocolVersion':1,'agentCapabilities':{'promptCapabilities':{'image':mode!='no-image'},'sessionCapabilities':{'close':{}}}}
 elif m == 'session/new':
  count += 1; sid = 's'+str(count); sessions[sid] = Path(p['cwd'])
  if p['mcpServers']:
   server = p['mcpServers'][0]
   assert server['name']=='spatial' and '--codex-local' in server['args']
   assert Path(server['command']).is_absolute()
  v = {'sessionId':sid, **config('["deepseek-official","api-only"]')}
 elif m == 'session/set_config_option':
  v = config('wrong' if mode=='mismatch' else model)
 elif m == 'session/prompt':
  sid = p['sessionId']; root = sessions[sid]
  (root/'logs/prompt-seen').write_text('yes')
  if mode == 'crash': sys.exit(3)
  if mode in ('hang','budget') and pending is None:
   pending = (r['id'], sid)
   update(sid,sessionUpdate='agent_message_chunk',content={'type':'text','text':'Working'})
   continue
  update('unrelated',sessionUpdate='agent_message_chunk',content={'type':'text','text':'WRONG SESSION'})
  update(sid,sessionUpdate='agent_thought_chunk',content={'type':'text','text':'PRIVATE REASONING'})
  update(sid,sessionUpdate='usage_update',used=8000,size=100000)
  update(sid,sessionUpdate='tool_call',toolCallId='tool-1',title='mcp__spatial__run_blender',status='in_progress',rawInput={'secret':'DO NOT LOG'})
  send({'id':'permission', 'method':'session/request_permission', 'params':{'sessionId':sid,
   'toolCall':{'toolCallId':'tool-1'},'options':[{'optionId':'yes','kind':'allow_once'},{'optionId':'no','kind':'reject_once'}]}})
  answer=json.loads(sys.stdin.readline())
  assert answer['result']['outcome']['optionId']=='yes'
  send({'id':'shell', 'method':'session/request_permission','params':{'sessionId':sid,
   'toolCall':{'toolCallId':'shell','name':'bash','title':'mcp__spatial__run_blender'},
   'options':[{'optionId':'yes','kind':'allow_once'},{'optionId':'no','kind':'reject_once'}]}})
  answer=json.loads(sys.stdin.readline())
  assert answer['result']['outcome']['optionId']=='no'
  if mode not in ('no-edit','failed'):
   (root/'work/last-execution.json').write_text('{"ok":true}')
   (root/'work/scene.glb').write_bytes(b'glTF-candidate')
  update(sid,sessionUpdate='tool_call_update',toolCallId='tool-1',status='completed')
  update(sid,sessionUpdate='agent_message_chunk',messageId='reply',content={'type':'text','text':'Scene '})
  update(sid,sessionUpdate='agent_message_chunk',messageId='reply',content={'type':'text','text':'updated.'})
  if mode=='failed':
   send({'id':r['id'],'error':{'code':-32603,'message':'PRIVATE PROVIDER ERROR'}})
   continue
  v = {'stopReason':'end_turn'}
 elif m == 'session/cancel':
  if pending:
   key,sid=pending
   (sessions[sid]/'logs/interrupted').write_text('yes')
   send({'id':key,'result':{'stopReason':'cancelled'}})
   if mode=='budget': mode='ok'
  continue
 elif m == 'session/close': pass
 elif m:
  send({'id':r.get('id'),'error':{'code':-32601,'message':'not ACP'}})
  continue
 if 'id' in r: send({'id':r['id'],'result':v})
'''


class ACPTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.peer = self.root / 'peer.py'
        self.peer.write_text(PEER)
        self.ws = Workspace(self.root / 'candidate')
        self.ws.path('work/scene.glb').write_bytes(b'glTF-original')
        self.skill = self.root / 'skill'
        self.skill.mkdir()
        (self.skill / 'SKILL.md').write_text('---\nname: pooh-world\n---\nTest modeling instructions.')
        self.skill_patch = patch('spatial_harness.paths.skill_root', return_value=self.skill)
        self.skill_patch.start()
        self.bridges = []

    async def asyncTearDown(self):
        for bridge in self.bridges:
            await bridge.close()
        self.skill_patch.stop()
        self.temp.cleanup()

    def bridge(self, provider='minimax', mode='ok'):
        bridge = ACPConnection(provider, command=[sys.executable, str(self.peer), provider, mode], timeout=1)
        self.bridges.append(bridge)
        return bridge

    async def test_both_account_agents_run_shared_scene_tools_without_codex_or_api_keys(self):
        for provider in ('minimax', 'deepseek-harness'):
            with self.subTest(provider=provider), patch.dict(os.environ, {'DEEPSEEK_API_KEY':'not-inherited', 'SPATIAL_RUNTIME_KEY':'not-inherited', 'POOH_CODEX_MODEL':'do-not-use'}):
                b = self.bridge(provider)
                status = await b.status()
                self.assertTrue(status['execution_ready'], status)
                self.assertEqual(len(status['models']), 1)
                self.assertFalse(self.ws.path('logs/prompt-seen').exists())
                self.ws.path('work/last-execution.json').unlink(missing_ok=True)
                events = []
                result = await run(b, self.ws, 'Move the cube', 3, events.append, model=status['model'])
                self.assertTrue(result['ok'], result)
                self.assertEqual(result['provider'], provider)
                self.assertEqual(result['engine'], 'acp')
                self.assertEqual(result['output'], 'Scene updated.')
                self.assertIsNone(b.process)
                usage = json.loads(self.ws.path('logs/usage.json').read_text())
                self.assertIsNone(usage['input_tokens'], 'context occupancy is not billing usage')
                self.assertEqual(usage['billing_status'], 'agent_account_usage_unknown')
                config = json.loads(self.ws.path('logs/agent-runtime-config.json').read_text())
                self.assertEqual(config['config']['model_provider'], provider)
                self.assertNotIn('do-not-use', json.dumps(config))
                self.assertNotIn('PRIVATE REASONING', json.dumps(events))
                self.assertNotIn('DO NOT LOG', json.dumps(events))
                self.ws.path('logs/prompt-seen').unlink()

    async def test_signed_out_and_mismatched_models_never_enable_execution(self):
        for mode in ('signed-out', 'mismatch'):
            status = await self.bridge('deepseek-harness', mode).status()
            self.assertFalse(status['execution_ready'])
            self.assertEqual(status['models'], [])
            self.assertFalse(self.ws.path('logs/prompt-seen').exists())

    async def test_next_round_reopens_closed_connection_without_a_ui_refresh(self):
        b = self.bridge()
        for _ in range(2):
            self.ws.path('work/last-execution.json').unlink(missing_ok=True)
            result = await run(b, self.ws, 'Continue editing', 3)
            self.assertTrue(result['ok'], result)
            self.assertIsNone(b.process)

    async def test_failure_and_no_edit_do_not_certify_a_scene(self):
        for mode in ('no-edit', 'failed', 'crash'):
            b = self.bridge(mode=mode)
            await b.status()
            result = await run(b, self.ws, 'edit', 3)
            self.assertFalse(result['ok'], result)
            self.assertNotIn('PRIVATE PROVIDER ERROR', json.dumps(result))
            self.assertEqual(self.ws.path('work/scene.glb').read_bytes(), b'glTF-original')
            if mode == 'no-edit':
                self.assertTrue(result['answered'])

    async def test_timeout_and_soft_budget_cancel_via_acp(self):
        b = self.bridge(mode='hang')
        await b.status()
        result = await run(b, self.ws, 'edit', .2)
        self.assertFalse(result['ok'])
        self.assertTrue(self.ws.path('logs/interrupted').is_file())
        self.assertIsNone(b.process)
        b = self.bridge(mode='budget')
        await b.status()
        result = await run(b, self.ws, 'edit', 3, budget=.1)
        self.assertTrue(result['ok'], result)
        self.assertEqual(result['budget_reached'], 'time')

    async def test_user_cancellation_reaps_runtime_and_releases_lock(self):
        b = self.bridge(mode='hang')
        await b.status()
        task = asyncio.create_task(run(b, self.ws, 'edit', 5))
        for _ in range(100):
            if self.ws.path('logs/prompt-seen').exists():
                break
            await asyncio.sleep(.01)
        self.assertTrue((await b.status())['busy'])
        task.cancel()
        with self.assertRaises(asyncio.CancelledError):
            await task
        self.assertTrue(self.ws.path('logs/interrupted').is_file())
        self.assertFalse(b.execution_lock.locked())
        self.assertIsNone(b.process)

    async def test_unsupported_images_fail_before_prompt(self):
        b = self.bridge(mode='no-image')
        await b.status()
        reply = await b._rpc('thread/start', {'cwd':str(self.ws.root), 'config':{}})
        self.ws.path('evidence/picture.png').write_bytes(b'png')
        with self.assertRaisesRegex(Exception, '图片输入'):
            await b._rpc('turn/start', {'threadId':reply['thread']['id'], 'input':[{'type':'localImage','path':str(self.ws.path('evidence/picture.png'))}]})
        self.assertFalse(self.ws.path('logs/prompt-seen').exists())

    def test_api_route_never_counts_as_an_account_model(self):
        self.assertFalse(account_model('deepseek-harness', {'value':'["deepseek-official","deepseek-flash"]'}))
        self.assertFalse(account_model('minimax', {'value':'minimax_api/MiniMax-M4'}))


class ACPRoutingTests(unittest.TestCase):
    def test_http_guard_scene_routing_continuation_and_director_selection(self):
        from test_workbench import PNG
        with tempfile.TemporaryDirectory() as directory:
            calls = []
            async def runner(ws, context, backend, orchestrator, event):
                calls.append(backend)
                ws.path('work/scene.glb').write_bytes(b'glTF-candidate')
                ws.path('work/scene.blend').write_bytes(b'BLENDER-candidate')
                ws.path('work/scene.png').write_bytes(PNG)
                return 'Offline candidate'
            class Account:
                execution_lock = asyncio.Lock()
                def require_idle(self): pass
                async def close(self): pass
                async def status(self): return {'connected':True,'execution_ready':True,'models':[{'id':'account-model','name':'Account model'}]}
                async def validate_model(self, model): pass
                async def validate_effort(self, model, effort): pass
            account = Account()
            codex = AsyncMock()
            app = create_app(Path(directory), allow_execution=True, runner=runner, codex_connection=codex,
                             agent_connections={'minimax':account, 'deepseek-harness':account},
                             diagnosis_runner=lambda *a: self.fail('account jobs must not invoke API diagnosis'))
            with TestClient(app) as client:
                token = {'x-workbench-token':client.get('/api/bootstrap').json()['token']}
                self.assertEqual(client.get('/api/agents/minimax/connection').status_code, 403)
                self.assertEqual(client.get('/api/agents/minimax/connection', headers={**token,'origin':'https://untrusted.example'}).status_code, 403)
                self.assertTrue(client.get('/api/agents/minimax/connection',headers=token).json()['connected'])
                project = client.post('/api/projects',content=b'glTF-original',headers={**token,'x-filename':'scene.glb'}).json()
                base = '/api/projects/' + project['id']
                feedback = client.post(base+'/feedback', headers=token, json={'instruction':'edit','version':project['version'],
                    'layer':'model','mark':{'mode':'none'},'camera':{},'screenshot':'data:image/png;base64,'+base64.b64encode(PNG).decode()}).json()
                payload = {'feedback_id':feedback['id'],'engine':'acp','backend':'deepseek-harness','agent_model':'account-model'}
                response = client.post(base+'/jobs',headers=token,json=payload)
                self.assertEqual(response.status_code,202,response.text)
                jid = response.json()['id']
                for _ in range(100):
                    job = next(j for j in client.get(base).json()['jobs'] if j['id']==jid)
                    if job['status'] not in ('queued','running'): break
                    time.sleep(.01)
                self.assertEqual(job['status'],'review',job)
                self.assertEqual(calls,['deepseek-harness'])
                self.assertEqual(client.post(base+'/jobs',headers=token,json={**payload,'backend':'deepseek'}).status_code,400)
                again = client.post(base+'/jobs/'+jid, headers=token, json={'action':'refine'})
                self.assertEqual(again.status_code,202,again.text)
                for _ in range(100):
                    jobs = client.get(base).json()['jobs']
                    if len(calls)==2 and all(j['status'] not in ('queued','running') for j in jobs): break
                    time.sleep(.01)
                self.assertEqual(calls,['deepseek-harness','deepseek-harness'])
                with patch('spatial_harness.agent.director_runtime.run', new_callable=AsyncMock) as direct:
                    direct.return_value = {'reply':'{"kind":"ask","message":"Which actor?"}', 'model':'account-model', 'usage':{}}
                    response = client.post(base+'/director',headers=token,json={'agent':'minimax','instruction':'Stage a scene', 'context':{}, 'model':'minimax/test#thinking'})
                    self.assertEqual(response.status_code,202,response.text)
                    for _ in range(100):
                        if direct.await_count: break
                        time.sleep(.01)
                    self.assertIs(direct.call_args.args[0], account)
                codex.status.assert_not_awaited()
                codex._rpc.assert_not_awaited()
