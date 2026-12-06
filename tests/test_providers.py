import asyncio
import json
import os
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

from spatial_harness.core import Workspace
from spatial_harness.models.providers import (ConfigurationError, credential, make_model,
                                       public_error, resolve_model)
from spatial_harness.tools import dispatch_tool


class ProviderTests(unittest.TestCase):
    def test_openrouter_model_suffix_and_free_guard(self):
        self.assertEqual(resolve_model('openrouter:vendor/model:free', {}),
                         ('openrouter', 'vendor/model:free'))
        with self.assertRaises(ConfigurationError):
            resolve_model('openrouter:vendor/paid', {})
        self.assertEqual(resolve_model('openrouter:vendor/paid', {'OPENROUTER_ALLOW_PAID': 'true'})[1],
                         'vendor/paid')

    def test_gemini_alias_and_credentials(self):
        self.assertEqual(resolve_model('google_genai:custom-model', {}), ('gemini', 'custom-model'))
        self.assertEqual(credential('gemini', {'GEMINI_API_KEY': 'test-fallback'}), 'test-fallback')
        self.assertEqual(credential('gemini', {'GEMINI_API_KEY': 'fallback', 'GOOGLE_API_KEY': 'primary'}), 'primary')
        with self.assertRaises(ConfigurationError):
            credential('openrouter', {'OPENAI_API_KEY': 'must-not-reuse'})

    def test_all_api_workers_are_constructed_without_cross_provider_key_reuse(self):
        for name, cls_name, key in [
            ('gemini', 'ChatGoogleGenerativeAI', 'GOOGLE_API_KEY'),
            ('groq', 'ChatGroq', 'GROQ_API_KEY'),
            ('openrouter', 'ChatOpenAI', 'OPENROUTER_API_KEY'),
            ('deepseek', 'ChatDeepSeek', 'DEEPSEEK_API_KEY'),
        ]:
            with self.subTest(provider=name):
                constructor = Mock()
                module = SimpleNamespace(**{cls_name: constructor})
                with patch.dict(os.environ, {key: 'dummy-' + name}, clear=True), \
                     patch('spatial_harness.models.providers.importlib.import_module', return_value=module):
                    make_model(name)
                options = constructor.call_args.kwargs
                self.assertEqual(options['api_key'], 'dummy-' + name)
                self.assertEqual(options['max_retries'], 0)
                if name == 'gemini':
                    self.assertFalse(options['vertexai'])
                if name == 'openrouter':
                    self.assertEqual(options['base_url'], 'https://openrouter.ai/api/v1')
                    self.assertFalse(options['use_responses_api'])

    def test_secret_exception_body_is_not_returned(self):
        exc = RuntimeError('secret-test-value')
        self.assertNotIn('secret-test-value', json.dumps(public_error(exc)))
        exc.status_code = 429
        self.assertEqual(public_error(exc)['error_code'], 'quota_or_rate_limit')


class DispatchProviderTests(unittest.IsolatedAsyncioTestCase):
    async def test_selected_backend_cannot_escalate_to_paid_sdk(self):
        with tempfile.TemporaryDirectory() as root:
            dispatch = dispatch_tool(Workspace(root), allowed_backends={'gemini'})
            worker = AsyncMock()
            with patch('spatial_harness.agent.backends.execute_backend', worker):
                result = await dispatch('claude', 'build room')
            worker.assert_not_awaited()
            self.assertFalse(result['ok'])

    async def test_quota_stops_repeated_calls_and_rolls_back(self):
        with tempfile.TemporaryDirectory() as root:
            ws = Workspace(root)
            scene = ws.path('work/scene.blend')
            scene.write_text('original')
            exc = RuntimeError('do-not-leak-api-key')
            exc.status_code = 429
            async def limited(*args, **kwargs):
                scene.write_text('partial update')
                raise exc
            worker = AsyncMock(side_effect=limited)
            dispatch = dispatch_tool(ws, allowed_backends={'groq'})
            with patch('spatial_harness.agent.backends.execute_backend', worker):
                first = await dispatch('groq', 'build')
                second = await dispatch('groq', 'try again')
            self.assertEqual(worker.await_count, 1)
            self.assertEqual(first['error_code'], 'quota_or_rate_limit')
            self.assertFalse(second['ok'])
            self.assertEqual(scene.read_text(), 'original')
            self.assertNotIn('do-not-leak-api-key', ws.path('logs/events.jsonl').read_text())

    async def test_each_added_provider_routes_and_reports_unverified_quality(self):
        for backend in ('gemini', 'groq', 'openrouter'):
            with self.subTest(backend=backend), tempfile.TemporaryDirectory() as root:
                ws = Workspace(root)
                async def success(name, workspace, task, timeout, on_event=None, engine="opencode"):
                    workspace.path('work/scene.blend').write_bytes(b'test-scene-placeholder')
                    workspace.path('work/preview.png').write_bytes(b'test-preview-placeholder')
                    return {'ok': True, 'output': 'Test only'}
                worker = AsyncMock(side_effect=success)
                with patch('spatial_harness.agent.backends.execute_backend', worker), patch('spatial_harness.previs.temporal_workflow.validate_all', AsyncMock(return_value={'applicable':False,'passed':True})):
                    result = await dispatch_tool(ws, allowed_backends={backend})(backend, 'build')
                self.assertEqual(worker.call_args.args[0], backend)
                self.assertTrue(result['ok'])
                self.assertFalse(result['checks']['visual_fidelity_verified'])


if __name__ == '__main__':
    unittest.main()
