import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch, AsyncMock
from starlette.testclient import TestClient
import httpx
from spatial_harness.models.connections import probe_openrouter
from spatial_harness.app.workbench import create_app

class ConnectionTests(unittest.TestCase):
    def test_ui_connection_is_live_free_only_and_secret_not_exposed(self):
        async def probe(key):
            return {"ok": key == "sk-test-secret-123", "message": "checked"}
        async def blender():
            return {"ok": False, "message": "Blender 启动失败"}
        with tempfile.TemporaryDirectory() as root, patch.dict(os.environ, {}, clear=True):
            app=create_app(Path(root),connection_probe=probe,blender_probe=blender)
            with TestClient(app) as client:
                token=client.get('/api/bootstrap').json()['token']
                headers={'x-workbench-token':token}
                data={'api_key':'sk-test-secret-123'}
                self.assertEqual(client.post('/api/connection',json=data).status_code,403)
                result=client.post('/api/connection',json=data,headers=headers)
                self.assertEqual(result.status_code,200)
                self.assertEqual(os.environ['OPENROUTER_MODEL'],'openrouter/free')
                self.assertEqual(os.environ['OPENROUTER_ALLOW_PAID'],'false')
                self.assertEqual(os.environ['OPENROUTER_API_KEY'],data['api_key'])
                for path in ['/api/connection','/api/bootstrap']:
                    self.assertNotIn(data['api_key'],client.get(path).text)
                self.assertEqual(list(Path(root).rglob('*')),[])
                failed=client.post('/api/connection',json={'api_key':'rejected fixture'},headers=headers)
                self.assertEqual(failed.status_code,400)
                self.assertEqual(os.environ['OPENROUTER_API_KEY'],data['api_key'])
                status=client.post('/api/connection/blender',headers=headers).json()
                self.assertFalse(status['ok'])
                client.delete('/api/connection',headers=headers)
                self.assertNotIn('OPENROUTER_API_KEY',os.environ)
                self.assertFalse(client.get('/api/connection').json()['connected'])

    def test_shutdown_restores_existing_configuration(self):
        async def probe(key):
            return {"ok":True}
        with tempfile.TemporaryDirectory() as root, patch.dict(os.environ,{'OPENROUTER_API_KEY':'previous'},clear=True):
            with TestClient(create_app(Path(root),connection_probe=probe)) as client:
                headers={'x-workbench-token':client.get('/api/bootstrap').json()['token']}
                client.post('/api/connection',json={'api_key':'new-secret-123'},headers=headers)
            self.assertEqual(os.environ['OPENROUTER_API_KEY'],'previous')

class ProbeTests(unittest.IsolatedAsyncioTestCase):
    async def test_fixed_free_destination_and_actual_tool_call_check(self):
        transport=AsyncMock()
        transport.post.return_value=httpx.Response(200,json={"choices":[{"message":{"tool_calls":[{
            "function":{"name":"connection_check","arguments":json.dumps({"ok":True})}}]}}]})
        context=AsyncMock()
        context.__aenter__.return_value=transport
        with patch('spatial_harness.models.connections.httpx.AsyncClient',return_value=context):
            result=await probe_openrouter('secret')
        self.assertTrue(result['ok'])
        args=transport.post.call_args
        self.assertEqual(args.args[0],'https://openrouter.ai/api/v1/chat/completions')
        self.assertEqual(args.kwargs['json']['model'],'openrouter/free')

    async def test_provider_error_body_is_not_echoed(self):
        transport=AsyncMock()
        transport.post.return_value=httpx.Response(401,text='secret-do-not-leak')
        context=AsyncMock();context.__aenter__.return_value=transport
        with patch('spatial_harness.models.connections.httpx.AsyncClient',return_value=context):
            result=await probe_openrouter('secret-do-not-leak')
        self.assertFalse(result['ok'])
        self.assertNotIn('secret-do-not-leak',str(result))
