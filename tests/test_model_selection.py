import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock,patch
from starlette.testclient import TestClient
from spatial_harness.app.workbench import create_app
from spatial_harness.models.providers import make_model

class ModelSelectionTests(unittest.TestCase):
    def test_custom_model_reuse_key_and_failed_change_keeps_selection(self):
        probe=AsyncMock(return_value={'ok':True})
        with tempfile.TemporaryDirectory() as root,patch.dict(os.environ,{},clear=True),patch('spatial_harness.models.connections.probe_openai',probe):
            with TestClient(create_app(Path(root))) as client:
                h={'x-workbench-token':client.get('/api/bootstrap').json()['token']}
                r=client.post('/api/connection',headers=h,json={'api_key':'secret-for-test','provider':'openai','model':'custom-model','api_mode':'responses'})
                self.assertEqual(r.status_code,200);probe.assert_awaited_with('secret-for-test','custom-model','responses')
                r=client.post('/api/connection',headers=h,json={'api_key':'','provider':'openai','model':'another-model','api_mode':'chat'})
                self.assertEqual(r.status_code,200);self.assertEqual(os.environ['OPENAI_MODEL'],'another-model')
                probe.return_value={'ok':False,'message':'not supported'}
                r=client.post('/api/connection',headers=h,json={'provider':'openai','model':'bad-model'})
                self.assertEqual(r.status_code,400);self.assertEqual(os.environ['OPENAI_MODEL'],'another-model')
                self.assertNotIn('secret-for-test',client.get('/api/connection').text)
            self.assertNotIn('OPENAI_API_KEY',os.environ)

    def test_selected_model_and_endpoint_reach_client(self):
        with patch.dict(os.environ,{'OPENAI_API_KEY':'test','OPENAI_MODEL':'custom-model','OPENAI_API_MODE':'responses'}),patch('langchain_openai.ChatOpenAI') as cls:
            make_model('openai')
            self.assertEqual(cls.call_args.kwargs['model'],'custom-model')
            self.assertTrue(cls.call_args.kwargs['use_responses_api'])
            self.assertIn('max_completion_tokens',cls.call_args.kwargs)
