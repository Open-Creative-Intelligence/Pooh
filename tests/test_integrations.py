"""Actual library construction and a local agent loop; no model API calls."""
import contextlib
import importlib.util
import io
import os
import tempfile
import unittest
from unittest.mock import AsyncMock, patch

from spatial_harness.core import Workspace


@unittest.skipUnless(importlib.util.find_spec('deepagents'), 'Install project dependencies')
class SDKIntegrationTests(unittest.IsolatedAsyncioTestCase):
    def test_real_provider_clients_and_graphs_construct(self):
        from deepagents import create_deep_agent
        from spatial_harness.models.providers import make_model
        from spatial_harness.tools import dispatch_tool, local_tools

        keys = {k: 'offline-test-key' for k in (
            'GOOGLE_API_KEY', 'GROQ_API_KEY', 'OPENROUTER_API_KEY', 'DEEPSEEK_API_KEY')}
        with patch.dict(os.environ, keys, clear=True), tempfile.TemporaryDirectory() as root:
            ws = Workspace(root)
            for name in ('gemini', 'groq', 'openrouter', 'deepseek'):
                with self.subTest(provider=name):
                    model = make_model(name)
                    worker = create_deep_agent(model=model, tools=local_tools(ws))
                    supervisor = create_deep_agent(model=model, tools=[dispatch_tool(ws)])
                    self.assertTrue(callable(worker.ainvoke))
                    self.assertTrue(callable(supervisor.ainvoke))

    async def test_cli_dispatches_directly_to_selected_worker(self):
        from langchain_core.language_models.fake_chat_models import FakeMessagesListChatModel
        from langchain_core.messages import AIMessage
        from spatial_harness.cli import orchestrate

        class ToolFakeModel(FakeMessagesListChatModel):
            def bind_tools(self, tools, **kwargs):
                return self

        model = ToolFakeModel(responses=[
            AIMessage(content='', tool_calls=[{
                'name': 'run_coding_task', 'args': {'backend': 'gemini', 'task': 'Build a test scene'},
                'id': 'offline-call', 'type': 'tool_call'}]),
            AIMessage(content='Generated files; visual quality unverified.'),
        ])
        with tempfile.TemporaryDirectory() as root:
            ws = Workspace(root)
            async def execute(name, workspace, task, timeout, on_event=None, engine="opencode"):
                workspace.path('work/scene.blend').write_bytes(b'offline-placeholder')
                workspace.path('work/preview.png').write_bytes(b'offline-placeholder')
                return {'ok': True, 'output': 'Offline fixture'}
            worker = AsyncMock(side_effect=execute)
            with patch('spatial_harness.cli.make_model', return_value=model), \
                 patch('spatial_harness.agent.backends.execute_backend', worker), \
                 patch('spatial_harness.previs.temporal_workflow.validate_all', AsyncMock(return_value={'applicable':False,'passed':True})), \
                 patch.dict(os.environ, {'LANGSMITH_TRACING': 'false'}), \
                 contextlib.redirect_stdout(io.StringIO()):
                await orchestrate(ws, 'Build', 'gemini', 'gemini', max_jobs=1)
            self.assertEqual(worker.await_count, 1)
            self.assertEqual(worker.call_args.args[0], 'gemini')
            self.assertTrue(ws.path('work/scene.blend').exists())


if __name__ == '__main__':
    unittest.main()
