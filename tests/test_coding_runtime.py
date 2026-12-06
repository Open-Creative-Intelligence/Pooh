import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from spatial_harness.core import Workspace
from spatial_harness.agent.coding_runtime import prepare, run
from spatial_harness.agent.compare_agents import stage, fingerprint
from spatial_harness.paths import CODEX_NODE_ROOT


class RuntimeTests(unittest.IsolatedAsyncioTestCase):
    def test_provider_secret_and_shared_tool_server(self):
        with tempfile.TemporaryDirectory() as d, patch.dict(os.environ, {'OPENAI_API_KEY':'private-test-key','OPENAI_MODEL':'gpt-6.1-terra'}):
            ws=Workspace(d)
            _, env, model=prepare(ws,'openai','opencode')
            self.assertEqual(model,'gpt-6.1-terra')
            self.assertNotIn('OPENAI_API_KEY',env)
            self.assertEqual(env['SPATIAL_RUNTIME_KEY'],'private-test-key')
            self.assertNotIn('private-test-key',ws.path('logs/runtime-config.json').read_text())
            config=json.loads(env['OPENCODE_CONFIG_CONTENT'])
            self.assertEqual(config['permission']['*'],'deny')
            codex_args, codex_env, _=prepare(ws,'openai','codex')
            codex=json.loads(codex_env['SPATIAL_CODEX_CONFIG'])
            self.assertEqual(config['mcp']['spatial']['command'][1:],codex['mcp_servers']['spatial']['args'])
            self.assertEqual(config['agent']['spatial']['prompt'],codex['developer_instructions'])
            self.assertEqual(Path(codex_args[1]),CODEX_NODE_ROOT/'codex-compare.mjs')
            self.assertTrue(Path(codex_args[1]).is_file())
            self.assertEqual(codex['mcp_servers']['spatial']['env']['PYTHONPATH'],codex_env['PYTHONPATH'])

    def test_project_scoped_cache_key_is_stable_across_jobs(self):
        with tempfile.TemporaryDirectory() as d, patch.dict(os.environ, {'OPENAI_API_KEY':'fake-key','OPENAI_MODEL':'gpt-6.1-terra'}):
            keys=[]
            for index,project in enumerate(('project-a','project-a','project-b')):
                ws=Workspace(Path(d)/str(index))
                ws.path('evidence/feedback.json').write_text(json.dumps({'project_id':project}))
                _,env,_=prepare(ws,'openai','opencode')
                config=json.loads(env['OPENCODE_CONFIG_CONTENT'])
                keys.append(config['provider']['spatial']['models']['gpt-6.1-terra']['options']['promptCacheKey'])
            self.assertEqual(keys[0],keys[1]);self.assertNotEqual(keys[0],keys[2])
            self.assertNotIn('project-a',keys[0])

    async def test_json_events_do_not_make_unchanged_scene_successful(self):
        with tempfile.TemporaryDirectory() as d, patch.dict(os.environ, {'OPENAI_API_KEY':'private-test-key'}):
            ws=Workspace(Path(d)/'job')
            fake=Path(d)/'fake'
            fake.write_text('#!/usr/bin/env python3\nimport sys,json\nsys.stdin.read()\n'
                'e={"type":"step_finish","part":{"id":"s1","tokens":{"input":10,"output":4,"reasoning":3,"cache":{"read":8,"write":2}}}}\n'
                'print(json.dumps(e));print(json.dumps(e))\n'
                'print(json.dumps({"type":"reasoning","part":{"text":"SECRET_REASONING"}}))\n')
            fake.chmod(0o755)
            with patch.dict(os.environ,{'OPENCODE_BIN':str(fake)}):
                result=await run(ws,'openai','Test prompt',5)
            self.assertFalse(result['ok'])
            self.assertEqual(result['call_count'],1)
            self.assertEqual(result['usage']['input_tokens'],20)
            self.assertEqual(result['usage']['output_tokens'],7)
            self.assertNotIn('SECRET_REASONING',ws.path('logs/runtime-events.jsonl').read_text())

    async def test_timeout_returns_failure_and_preserves_usage(self):
        with tempfile.TemporaryDirectory() as d, patch.dict(os.environ, {'OPENAI_API_KEY':'test'}):
            ws=Workspace(Path(d)/'job');fake=Path(d)/'fake'
            fake.write_text('#!/usr/bin/env python3\nimport time\ntime.sleep(30)\n');fake.chmod(0o755)
            with patch.dict(os.environ,{'OPENCODE_BIN':str(fake)}):
                result=await run(ws,'openai','Test',0.1)
            self.assertFalse(result['ok']);self.assertIn('timeout',result['error'])
            self.assertTrue(ws.path('logs/usage.json').exists())

    def test_comparison_copies_identical_inputs_without_linked_writes(self):
        with tempfile.TemporaryDirectory() as d:
            source=Workspace(Path(d)/'source')
            source.path('evidence/input.ply').write_bytes(b'cloud')
            source.path('work/scene.blend').write_bytes(b'baseline')
            baseline=fingerprint(source.root)
            output=Path(d)/'comparison'
            manifest=stage(source.root,output,'same prompt')
            self.assertEqual(manifest['inputs']['opencode'],manifest['inputs']['codex-sdk'])
            (output/'opencode/work/scene.blend').write_bytes(b'changed')
            self.assertEqual((output/'codex-sdk/work/scene.blend').read_bytes(),b'baseline')
            self.assertEqual(fingerprint(source.root),baseline)
            with self.assertRaises(ValueError):stage(source.root,output,'repeat')
