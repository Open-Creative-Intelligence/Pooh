import json,os,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
from spatial_harness.core import Workspace
from spatial_harness.agent.claude_cli import run
from spatial_harness.tool_cli import invoke
class CLITests(unittest.IsolatedAsyncioTestCase):
 async def test_stream_usage_and_no_reasoning(self):
  with tempfile.TemporaryDirectory() as d:
   ws=Workspace(d);fake=Path(d)/'fake';fake.write_text('#!/usr/bin/env python3\nimport json,sys\nsys.stdin.read()\nprint(json.dumps({"type":"assistant","message":{"content":[{"type":"thinking","thinking":"private"},{"type":"tool_use","name":"Read","input":{"secret":"private"}}]}}))\nprint(json.dumps({"type":"result","subtype":"success","is_error":False,"result":"done","total_cost_usd":0.12,"usage":{"input_tokens":10},"session_id":"s","num_turns":2}))\n');fake.chmod(0o700)
   events=[]
   with patch.dict(os.environ,{'CLAUDE_BIN':str(fake)}):r=await run(ws,'task',5,events.append)
   self.assertTrue(r['ok']);self.assertEqual(r['cost_usd'],.12);self.assertNotIn('private',json.dumps(events));self.assertTrue(ws.path('logs/claude-result.json').exists())
 async def test_missing_and_timeout(self):
  with tempfile.TemporaryDirectory() as d:
   ws=Workspace(d)
   with patch.dict(os.environ,{'CLAUDE_BIN':'/nonexistent/claude'}):self.assertFalse((await run(ws,'task',1))['ok'])
   fake=Path(d)/'sleep';fake.write_text('#!/usr/bin/env python3\nimport time\ntime.sleep(20)\n');fake.chmod(0o700)
   with patch.dict(os.environ,{'CLAUDE_BIN':str(fake)}):
    with self.assertRaises(TimeoutError):await run(ws,'task',.1)
 async def test_actual_tool_dispatch_and_path_scope(self):
  with tempfile.TemporaryDirectory() as d:
   ws=Workspace(d);ws.path('work/measurement.json').write_text('{"span":12}')
   self.assertIn('12',await invoke(ws,'read_task_file',{'path':'work/measurement.json'}))
   r=await invoke(ws,'read_task_file',{'path':'../../outside'});self.assertFalse(r['ok'])
   with self.assertRaises(ValueError):await invoke(ws,'not_a_tool',{})
