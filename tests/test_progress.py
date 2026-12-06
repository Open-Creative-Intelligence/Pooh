import unittest
from spatial_harness.agent.legacy_backends import ProgressCallback
from spatial_harness.models.providers import public_error

class ProgressTests(unittest.IsolatedAsyncioTestCase):
    async def test_reports_real_boundaries_without_sensitive_contents(self):
        events=[]
        cb=ProgressCallback(events.append)
        await cb.on_chat_model_start({}, [['SECRET prompt']])
        await cb.on_llm_end('SECRET output')
        await cb.on_tool_start({'name':'run_blender'},'SECRET arguments')
        await cb.on_tool_end('SECRET result')
        self.assertEqual([x['stage'] for x in events],
                         ['model_wait','model_response','tool_running','tool_returned'])
        self.assertNotIn('SECRET',str(events))
        self.assertIn('Blender',events[2]['message'])

    def test_recursion_failure_is_actionable(self):
        from langgraph.errors import GraphRecursionError
        result=public_error(GraphRecursionError('SECRET'))
        self.assertEqual(result['error_code'],'agent_step_limit')
        self.assertNotIn('SECRET',result['error'])
