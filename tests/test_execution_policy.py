import unittest,tempfile,json
from unittest.mock import patch
from spatial_harness.agent.execution_policy import validate_script
from spatial_harness.core import Workspace
from spatial_harness.tools import local_tools
from spatial_harness.agent.progress_budget import ProgressBudget,ProgressBudgetExceeded

class PreflightTests(unittest.TestCase):
    def test_reject_render_early(self):
        with self.assertRaisesRegex(ValueError,'render_scene_preview'):validate_script('import bpy\nbpy.ops.render.render(write_still=True)')
    def test_accept_mesh_edits(self):validate_script('import bpy\nbpy.ops.mesh.primitive_cube_add()')
    def test_syntax(self):
        with self.assertRaisesRegex(ValueError,'syntax error'):validate_script('if :')
    def test_write_does_not_overwrite_good_script(self):
        with tempfile.TemporaryDirectory() as d:
            ws=Workspace(d);p=ws.path('work/edit.py');p.write_text('good')
            write=next(t for t in local_tools(ws) if t.__name__=='write_script')
            r=write('work/edit.py','bpy.ops.render.render()')
            self.assertFalse(r['ok']);self.assertEqual(p.read_text(),'good')

class BudgetTests(unittest.IsolatedAsyncioTestCase):
    async def test_measurement_error_returns_the_blender_exception_with_its_log(self):
        with tempfile.TemporaryDirectory() as d:
            measure=next(t for t in local_tools(Workspace(d)) if t.__name__=='measure_scene')
            failure={'ok':False,'rolled_back':True,'error':'Traceback (most recent call last):\n'+'x'*1400+'\nAttributeError: missing property\n'}
            with patch('spatial_harness.blender.blender_session.request', return_value=failure):
                result=await measure('work/check.py')
            self.assertEqual(result['error'],'AttributeError: missing property')
            self.assertEqual(result['traceback_log'],'logs/events.jsonl')

    async def test_noop_does_not_reset_and_stops(self):
        with tempfile.TemporaryDirectory() as d:
            ws=Workspace(d);cb=ProgressBudget(ws,max_idle=2)
            await cb.on_chat_model_start({},[])
            ws.path('work/last-execution.json').write_text(json.dumps({'ok':True,'changes':{'changed':[]},'preview':'work/scene.png'}))
            await cb.on_chat_model_start({},[])
            with self.assertRaises(ProgressBudgetExceeded):await cb.on_chat_model_start({},[])
    async def test_edit_resets_idle_but_total_budget_still_limits(self):
        with tempfile.TemporaryDirectory() as d:
            ws=Workspace(d);cb=ProgressBudget(ws,max_calls=2,max_idle=1)
            await cb.on_chat_model_start({},[])
            ws.path('work/last-execution.json').write_text(json.dumps({'ok':True,'changes':{'changed':['Chair']}}))
            ws.path('work/scene-index.json').write_text('new-state')
            await cb.on_chat_model_start({},[])
            self.assertEqual(cb.idle,1)
            with self.assertRaises(ProgressBudgetExceeded):await cb.on_chat_model_start({},[])
    async def test_callback_framework_propagates_stop(self):
        from langchain_core.callbacks.manager import AsyncCallbackManager
        with tempfile.TemporaryDirectory() as d:
            cb=ProgressBudget(Workspace(d),max_calls=0)
            manager=AsyncCallbackManager([cb])
            with self.assertRaises(ProgressBudgetExceeded):
                await manager.on_chat_model_start({'name':'fake'},[[]])
    async def test_preview_tool_has_no_execute_side_effect(self):
        with tempfile.TemporaryDirectory() as d:
            ws=Workspace(d)
            preview=next(t for t in local_tools(ws) if t.__name__=='render_scene_preview')
            with patch('spatial_harness.blender.blender_session.request',return_value={'ok':True,'preview':'work/inspection.png'}) as req:
                self.assertTrue((await preview(['Chair']))['ok'])
                self.assertEqual(req.call_args.args[2],'render_preview')

class RecoveryTests(unittest.IsolatedAsyncioTestCase):
    async def test_failed_execution_is_repaired_with_bounded_retries(self):
        from unittest.mock import AsyncMock
        from langchain_core.messages import AIMessage
        from spatial_harness.agent.legacy_backends import execute_backend
        with tempfile.TemporaryDirectory() as d:
            ws=Workspace(d);graph=AsyncMock();count=0
            async def invoke(*args,**kwargs):
                nonlocal count
                count+=1
                ws.path('work/last-execution.json').write_text(json.dumps({'ok':count>1,'error':'unsupported render','attempt':count}))
                return {'messages':[AIMessage(content='done')]}
            graph.ainvoke.side_effect=invoke
            with patch('deepagents.create_deep_agent',return_value=graph),patch('spatial_harness.agent.legacy_backends.make_model'):
                result=await execute_backend('openrouter',ws,'edit',30)
            self.assertEqual(count,2);self.assertTrue(result['ok'])
            self.assertIn('unsupported render',graph.ainvoke.call_args.args[0]['messages'][-1]['content'])
