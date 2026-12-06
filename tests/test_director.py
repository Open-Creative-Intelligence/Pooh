import asyncio
import base64
import io
import json
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch
from PIL import Image
from starlette.testclient import TestClient
from spatial_harness.agent import director_runtime
from spatial_harness.agent.codex_connection import CodexConnectionError
from spatial_harness.app.director import parse_request, parse_source
from spatial_harness.app.workbench import create_app


def picture():
    out = io.BytesIO()
    Image.new('RGB', (32, 24)).save(out, 'JPEG')
    return 'data:image/jpeg;base64,' + base64.b64encode(out.getvalue()).decode()


BODY = {'instruction': '从 ① 走到 ②', 'context': {'marks': [{'n': 1}]}, 'image': picture()}


class RequestTests(unittest.TestCase):
    def test_limits(self):
        request, raw = parse_request(BODY)
        self.assertTrue(raw and request['context'])
        for change in ({'review': {'measures': []}}, {'review': {'measures': [1], 'x': 1}}, {'review': {'measures': [1]}, 'image': None}, {'review': {'measures': ['x' * 60_000]}}, {'instruction': ' '}, {'instruction': 'x' * 4001}, {'context': []}, {'context': {'a': 'x' * 300_001}}, {'history': [{}] * 7},
                       {'history': ['x']}, {'repair': {'reply': 'x', 'problems': []}}, {'model': 'a b'}, {'effort': 5}, {'image': 'data:image/png;base64,AA'},
                       {'image': 'data:image/jpeg;base64,AAAA'}, {'path': '/etc'}):
            with self.assertRaises(ValueError):
                parse_request({**BODY, **change})

    def test_prompt_carries_request_marks_and_problems(self):
        request, _ = parse_request({**BODY, 'repair': {'reply': '{"a":1}', 'problems': ['ops[0] move: unknown actor x']},
                                    'history': [{'instruction': 'earlier', 'reply': 'r', 'outcome': 'accepted'}]})
        text = director_runtime.prompt(request)
        for part in ('从 ① 走到 ②', '"marks":[{"n":1}]', 'unknown actor x', 'earlier', 'accepted'):
            self.assertIn(part, text)

    def test_prompt_separates_loaded_animation_from_the_edit(self):
        context = {
            'play': {'film_end': 15, 'length': 15},
            'source_animation': {'status': 'ready', 'model_version': 'test-version', 'duration_seconds': 19,
                                 'clips': [{'name': '原片段 15秒', 'duration_seconds': 19}]},
            'source_animation_intent': 'preview',
        }
        request, _ = parse_request({**BODY, 'context': context})
        payload = director_runtime.prompt(request)
        self.assertIn('"film_end":15', payload)
        self.assertIn('"name":"原片段 15秒","duration_seconds":19', payload)
        self.assertIn('"model_version":"test-version"', payload)
        rules = director_runtime.directing_rules(request)
        for phrase in ('clip names can retain outdated numbers', 'the duration is unknown', 'Only rendered frames',
                       'Preview may go past play.film_end', 'Do not change the edit length'):
            self.assertIn(phrase, rules)

    def test_review_prompt_has_the_pictures_rules_and_facts(self):
        request, raw = parse_request({**BODY, 'review': {'measures': [{'shot': 2, 'empty': .6}]}})
        text = director_runtime.prompt(request)
        self.assertTrue(raw and 'contact sheet' in text and '"empty":0.6' in text)
        self.assertNotIn('contact sheet', director_runtime.prompt(parse_request(BODY)[0]))

    def test_the_agent_is_told_the_physics_the_stage_measures(self):
        core = (Path(__file__).resolve().parents[1] / 'src/spatial_harness/app/web/previs-stage-core.js').read_text()
        self.assertRegex(core, r'SURF_LIMIT\s*=\s*\{\s*sand:\s*2,\s*ice:\s*1\s*\}')
        self.assertRegex(core, r'STEP_UP\s*=\s*0?\.4\b')
        self.assertRegex(core, r'CLIMB_RATE\s*=\s*0?\.7,\s*DESCENT_RATE\s*=\s*1\.1\b')
        for words in ('`ground`', 'sand at most 2 m/s, ice 1 m/s', 'one step up at most 0.4 m', '0.7 m/s up and 1.1 m/s down', 'over 2 m hurts'):
            self.assertIn(words, director_runtime.RULES)

    def test_the_agent_is_told_every_operation_and_act(self):
        web = Path(__file__).resolve().parents[1] / 'src/spatial_harness/app/web'
        core = (web / 'previs-director-core.js').read_text()
        import re
        operations = re.findall(r'^\s+([a-z_]+)\(o\)\s*\{', core, re.M)
        self.assertTrue(operations, 'Director operations must be discovered before checking the prompt')
        for op in operations:
            self.assertIn(op + ' ', director_runtime.RULES)
        from spatial_harness.app.previs_stage import ACTS, BODIES
        for word in (*ACTS, *BODIES):
            self.assertRegex(director_runtime.RULES, rf'\b{word}\b')


class FakeBridge:
    """Speaks the few App Server calls a director turn makes."""
    def __init__(self, reply='{"kind":"ask","message":"who?"}', status='completed', connected=True):
        self.execution_lock, self.listener, self.calls = asyncio.Lock(), None, []
        self.reply, self.end, self.connected, self.closed = reply, status, connected, False

    async def status(self):
        return {'connected': self.connected}

    async def validate_model(self, model):
        if model == 'missing':
            raise CodexConnectionError('no such model')

    async def validate_effort(self, model, effort):
        pass

    async def close(self):
        self.closed = True

    async def _rpc(self, method, params=None):
        self.calls.append((method, params))
        if method == 'thread/start':
            return {'thread': {'id': 't'}, 'model': params.get('model', 'default')}
        if method == 'turn/start':
            if self.reply is None:
                return {'turn': {'id': 'u'}}
            listener = self.listener
            listener('item/completed', {'threadId': 'other', 'item': {'type': 'agentMessage', 'text': 'wrong thread'}})
            listener('item/completed', {'threadId': 't', 'item': {'type': 'agentMessage', 'text': self.reply}})
            listener('thread/tokenUsage/updated', {'threadId': 't', 'tokenUsage': {'total': {'inputTokens': 10, 'outputTokens': 5}}})
            listener('turn/completed', {'threadId': 't', 'turn': {'id': 'u', 'status': self.end}})
            return {'turn': {'id': 'u'}}
        return {}


class RuntimeTests(unittest.IsolatedAsyncioTestCase):
    async def go(self, bridge, **more):
        request, _ = parse_request(BODY)
        return await director_runtime.run(bridge, Path('/tmp'), request, lambda *a: None, **more)

    async def test_reply_and_closed_tools(self):
        bridge = FakeBridge()
        out = await self.go(bridge, model='m', effort='low')
        self.assertEqual((json.loads(out['reply'])['kind'], out['usage']['input_tokens'], out['model']), ('ask', 10, 'm'))
        start = bridge.calls[0][1]
        self.assertEqual((start['sandbox'], start['approvalPolicy'], start['config']['features']['shell_tool'], start['config']['mcp_servers']), ('read-only', 'never', False, {}))
        self.assertTrue(bridge.closed and bridge.listener is None)

    async def test_failures_are_stated(self):
        for bridge in (FakeBridge(status='failed'), FakeBridge(connected=False), FakeBridge(reply='  ')):
            with self.assertRaises(CodexConnectionError):
                await self.go(bridge)
            self.assertTrue(bridge.closed)
        bridge = FakeBridge(reply=None)
        with self.assertRaises(CodexConnectionError):
            await self.go(bridge, timeout=.05)
        self.assertEqual(bridge.calls[-1][0], 'turn/interrupt')


class RouteTests(unittest.TestCase):
    def open(self, **options):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.client = TestClient(create_app(Path(self.temp.name), **options))
        self.client.__enter__()
        self.addCleanup(self.client.__exit__, None, None, None)
        self.headers = {'x-workbench-token': self.client.get('/api/bootstrap').json()['token']}
        project = self.client.post('/api/studio/projects', headers=self.headers, json={'title': 'test'}).json()
        self.url = f"/api/projects/{project['id']}/director"

    def wait(self, jid):
        for _ in range(200):
            turn = self.client.get(f'{self.url}/{jid}', headers=self.headers).json()
            if turn['status'] not in ('queued', 'running'):
                return turn
            time.sleep(.01)
        self.fail('turn did not finish')

    def test_turn_outcome_and_history(self):
        bridge = FakeBridge(reply='{"kind":"plan","message":"ok","ops":[{"op":"length","seconds":4}]}')
        self.open(allow_execution=True, codex_connection=bridge)
        self.assertEqual(self.client.post(self.url, json=BODY).status_code, 403)
        started = self.client.post(self.url, headers=self.headers, json=BODY)
        self.assertEqual(started.status_code, 202, started.text)
        turn = self.wait(started.json()['id'])
        self.assertEqual((turn['status'], turn['marks'], json.loads(turn['reply'])['kind']), ('done', 1, 'plan'))
        one = f"{self.url}/{turn['id']}"
        self.assertEqual(self.client.patch(one, headers=self.headers, json={'outcome': 'accepted'}).json()['outcome'], 'accepted')
        self.assertEqual(self.client.patch(one, headers=self.headers, json={'outcome': 'x'}).status_code, 400)
        self.assertEqual([t['outcome'] for t in self.client.get(self.url, headers=self.headers).json()['turns']], ['accepted'])
        self.assertEqual(self.client.post(self.url, headers=self.headers, json={**BODY, 'model': 'missing'}).status_code, 400)
        self.assertIn(self.client.get(f'{self.url}/%2e%2e', headers=self.headers).status_code, (400, 404, 405))

    def test_source_inspection_can_skip_original_video_evidence(self):
        bridge = FakeBridge(reply='{"kind":"ok","message":"source animation information"}')
        self.open(allow_execution=True, codex_connection=bridge)
        context = {**BODY['context'], 'source_animation_intent': 'info'}
        with patch('spatial_harness.app.director.source_video', return_value='source.mp4'):
            self.assertEqual(self.client.post(self.url, headers=self.headers, json=BODY).status_code, 400)
            response = self.client.post(self.url, headers=self.headers, json={
                'instruction': '模型动画多长？', 'context': context})
            self.assertEqual(response.status_code, 202, response.text)
            self.assertEqual(self.wait(response.json()['id'])['source_animation_intent'], 'info')

    def test_director_uses_its_own_notes_snapshot(self):
        bridge = FakeBridge()
        self.open(allow_execution=True, codex_connection=bridge)
        notes_url = self.url.removesuffix('/director') + '/notes'
        notes = self.client.put(notes_url, headers=self.headers, json={'content':'保留右侧岩点'}).json()
        turn = self.wait(self.client.post(self.url, headers=self.headers, json=BODY).json()['id'])
        self.assertEqual(turn['project_notes_sha256'], notes['sha256'])
        folder = Path(next(p['cwd'] for name, p in bridge.calls if name == 'thread/start'))
        self.assertEqual((folder/'evidence/project-notes.md').read_text(), notes['content'])
        payload = next(p['input'][0]['text'] for name, p in bridge.calls if name == 'turn/start')
        self.assertIn(notes['content'], payload)
        self.assertIn('evidence/project-notes.md', payload)

    def test_busy_stop_and_failure(self):
        bridge = FakeBridge(reply=None)
        self.open(allow_execution=True, codex_connection=bridge)
        jid = self.client.post(self.url, headers=self.headers, json=BODY).json()['id']
        self.assertEqual(self.client.post(self.url, headers=self.headers, json=BODY).status_code, 409)
        self.assertEqual(self.client.delete(f'{self.url}/{jid}', headers=self.headers).json()['status'], 'cancelled')
        bridge.reply, bridge.end = 'x', 'failed'
        turn = self.wait(self.client.post(self.url, headers=self.headers, json=BODY).json()['id'])
        self.assertEqual((turn['status'], turn['reply']), ('failed', None))

    def test_a_project_with_a_video_needs_the_agent_to_watch_it(self):
        bridge = FakeBridge()
        self.open(allow_execution=True, codex_connection=bridge)
        source = {'images': [picture(), picture()], 'facts': {'moments': [{'t': i} for i in range(4)]}}
        with patch('spatial_harness.app.director.source_video', return_value='evidence/videos/a.mp4'):
            refused = self.client.post(self.url, headers=self.headers, json=BODY)
            self.assertEqual((refused.status_code, bridge.calls), (400, []))
            started = self.client.post(self.url, headers=self.headers, json={**BODY, 'source': source})
            self.assertEqual(started.status_code, 202, started.text)
            self.wait(started.json()['id'])
        inputs = next(p for m, p in bridge.calls if m == 'turn/start')['input']
        self.assertEqual([x['type'] for x in inputs], ['text'] + ['localImage'] * 3)
        self.assertIn('The original video', inputs[0]['text'])
        for bad in ({}, {**source, 'images': []}, {**source, 'images': ['x']}, {**source, 'facts': {'moments': []}}, {**source, 'x': 1}):
            with self.assertRaises(ValueError):
                parse_source({'source': bad})

    def test_read_only_workbench_does_not_run(self):
        self.open(allow_execution=False, codex_connection=FakeBridge())
        self.assertEqual(self.client.post(self.url, headers=self.headers, json=BODY).status_code, 403)


if __name__ == '__main__':
    unittest.main()
