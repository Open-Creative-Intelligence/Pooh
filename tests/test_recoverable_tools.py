import asyncio
import unittest
import json
import tempfile
from spatial_harness.core import Workspace
from spatial_harness.tools import recoverable_tool
class RecoveryTests(unittest.IsolatedAsyncioTestCase):
    async def test_codex_mcp_receives_pose_failure_with_the_workspace_error(self):
        import sys
        from mcp import ClientSession
        from mcp.client.stdio import stdio_client, StdioServerParameters
        from spatial_harness.agent.codex_runtime import _mcp_error
        from spatial_harness.paths import PACKAGE_ROOT
        with tempfile.TemporaryDirectory() as directory:
            ws = Workspace(directory)
            params = StdioServerParameters(command=sys.executable, env={'PYTHONPATH':str(PACKAGE_ROOT.parent)},
                args=['-m','spatial_harness.cc_mcp','--codex-local','--workspace',directory])
            async with stdio_client(params) as (reader, writer), ClientSession(reader, writer) as session:
                await session.initialize()
                reply = await session.call_tool('measure_video_actor_poses', {'track_ids':[]})
            diagnostic = _mcp_error({'status':'completed','result':reply.model_dump(by_alias=True,mode='json')})
            self.assertEqual(diagnostic, 'Supply distinct SAM 3 track IDs')
            start, error = [json.loads(line) for line in ws.path('logs/events.jsonl').read_text().splitlines()]
            self.assertEqual((start['event'], start['tool']), ('tool_start','measure_video_actor_poses'))
            self.assertEqual((error['event'], error['error']), ('tool_error',diagnostic))

    async def test_workspace_logs_the_same_diagnostic_returned_to_codex(self):
        def bad():
            raise OSError('missing input ' + 'x'*600)
        async def async_bad():
            return bad()
        with tempfile.TemporaryDirectory() as directory:
            ws = Workspace(directory)
            for fn in [bad,async_bad]:
                wrapper = recoverable_tool(fn, workspace=ws)
                result = wrapper() if fn is bad else await wrapper()
                self.assertFalse(result['ok'])
                self.assertEqual(result['error'], ('missing input ' + 'x'*600)[:500])
                event = json.loads(ws.path('logs/events.jsonl').read_text().splitlines()[-1])
                self.assertEqual(event, {'event':'tool_error','tool':fn.__name__,'error':result['error']})

    async def test_validation_error_returned_and_cancel_propagates(self):
        @recoverable_tool
        async def tool(name: str) -> dict:
            """Try an operation."""
            if name=='cancel':raise asyncio.CancelledError()
            raise ValueError('Unknown component; choose a mesh')
        result=await tool('bad')
        self.assertFalse(result['ok']);self.assertIn('choose a mesh',result['error'])
        with self.assertRaises(asyncio.CancelledError):await tool('cancel')
    async def test_real_agent_can_recover_after_tool_error(self):
        from deepagents import create_deep_agent
        from langchain_core.language_models.chat_models import BaseChatModel
        from langchain_core.messages import AIMessage,ToolMessage
        from langchain_core.outputs import ChatResult,ChatGeneration
        @recoverable_tool
        def bad_tool(name: str) -> dict:
            """Choose a mesh component."""
            raise ValueError('Unknown mesh')
        class Model(BaseChatModel):
            @property
            def _llm_type(self):return 'tool-recovery-test'
            def bind_tools(self,tools,**kwargs):return self
            def _generate(self,messages,stop=None,run_manager=None,**kwargs):
                errors=[m for m in messages if isinstance(m,ToolMessage)]
                response=AIMessage(content='Recovered') if errors else AIMessage(content='',tool_calls=[{'id':'x','name':'bad_tool','args':{'name':'bad'}}])
                return ChatResult(generations=[ChatGeneration(message=response)])
        agent=create_deep_agent(model=Model(),tools=[bad_tool])
        result=await agent.ainvoke({'messages':[{'role':'user','content':'Try tool'}]})
        self.assertEqual(result['messages'][-1].content,'Recovered')
