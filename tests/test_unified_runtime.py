import tempfile
import unittest
from unittest.mock import AsyncMock, patch
from pydantic import ValidationError
from spatial_harness.app.workbench import RunRequest
from spatial_harness.agent.backends import execute_backend
from spatial_harness.core import Workspace
from spatial_harness.cli import orchestrate


class UnifiedRuntimeTests(unittest.IsolatedAsyncioTestCase):
    async def test_all_api_providers_use_one_runtime_without_supervisor(self):
        from spatial_harness.models.providers import MODEL_BACKENDS
        with tempfile.TemporaryDirectory() as root:
            ws = Workspace(root)
            with patch('spatial_harness.agent.coding_runtime.run', new_callable=AsyncMock) as run:
                for provider in MODEL_BACKENDS:
                    await execute_backend(provider, ws, 'build', 30)
                    self.assertEqual(run.call_args.args[1], provider)
                    self.assertEqual(run.call_args.kwargs['engine'], 'opencode')

    async def test_legacy_engines_rejected_before_execution(self):
        with tempfile.TemporaryDirectory() as root:
            with patch('spatial_harness.agent.coding_runtime.run', new_callable=AsyncMock) as run:
                for engine in ['native', 'deepagents', 'codex-sdk']:
                    with self.assertRaises(ValueError):
                        await execute_backend('openai', Workspace(root), 'build', 30, engine=engine)
                run.assert_not_called()

    def test_api_defaults_to_opencode_and_rejects_old_page_selection(self):
        payload = {'feedback_id': 'a'*32, 'backend':'openai'}
        self.assertEqual(RunRequest.model_validate(payload).engine, 'opencode')
        for engine in ['native', 'deepagents', 'codex-sdk']:
            with self.assertRaises(ValidationError):
                RunRequest.model_validate({**payload, 'engine':engine})

    async def test_cli_does_not_create_supervisor_model(self):
        with tempfile.TemporaryDirectory() as root:
            job = AsyncMock(return_value={'ok':False, 'error':'offline fixture'})
            with patch('spatial_harness.tools.dispatch_tool', return_value=job), \
                 patch('spatial_harness.cli.make_model', side_effect=AssertionError('No supervisor')):
                await orchestrate(Workspace(root), 'build', 'openai', 'unused', on_event=lambda e: None)
            job.assert_awaited_once_with('openai', 'build')
