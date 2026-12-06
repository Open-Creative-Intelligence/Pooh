import json
import os
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import AsyncMock, patch
from starlette.testclient import TestClient
from spatial_harness.core import Workspace
from spatial_harness.app.workbench import create_app
from test_workbench import PNG
import base64

class WorkerFilesystemTests(unittest.IsolatedAsyncioTestCase):
    async def test_worker_file_tools_use_actual_workspace(self):
        from spatial_harness.agent.legacy_backends import execute_backend
        graph=AsyncMock()
        graph.ainvoke.return_value={"messages":[]}
        # Final message and model call are synthetic; filesystem backend is real.
        from langchain_core.messages import AIMessage
        graph.ainvoke.return_value={"messages":[AIMessage(content="done")]}
        with tempfile.TemporaryDirectory() as root:
            ws=Workspace(root)
            ws.path('evidence/brief.json').write_text(json.dumps({'description':'real-workspace-evidence'}))
            with patch('deepagents.create_deep_agent',return_value=graph) as create, \
                 patch('spatial_harness.agent.legacy_backends.make_model'):
                await execute_backend('openrouter',ws,'edit',30)
            backend=create.call_args.kwargs['backend']
            result=backend.read('/evidence/brief.json')
            self.assertIn('real-workspace-evidence',str(result))

class PreflightTests(unittest.TestCase):
    def test_blender_failure_is_visible_before_any_model_call(self):
        with tempfile.TemporaryDirectory() as root, patch.dict(os.environ,{'OPENROUTER_API_KEY':'offline-key'}):
            app=create_app(Path(root),allow_execution=True)
            with TestClient(app) as client:
                headers={'x-workbench-token':client.get('/api/bootstrap').json()['token']}
                p=client.post('/api/projects',content=b'glTF-test',headers={**headers,'x-filename':'x.glb'}).json()
                base='/api/projects/'+p['id']
                feedback=client.post(base+'/feedback',headers=headers,json={
                    'instruction':'fix chair','version':p['version'],'layer':'model',
                    'mark':{'mode':'none'},'camera':{},
                    'screenshot':'data:image/png;base64,'+base64.b64encode(PNG).decode()}).json()
                # This tests Blender preflight, independently of a local OpenCode installation.
                with patch('spatial_harness.app.workbench.shutil.which',return_value='/test/opencode'), \
                     patch('spatial_harness.blender.blender_session.request',side_effect=RuntimeError('startup failed')), \
                     patch('spatial_harness.agent.backends.execute_backend',new_callable=AsyncMock) as worker:
                    response=client.post(base+'/jobs',headers=headers,json={
                        'feedback_id':feedback['id'],'backend':'openrouter','orchestrator':'openrouter'})
                    self.assertEqual(response.status_code,202)
                    for _ in range(100):
                        job=client.get(base).json()['jobs'][0]
                        if job['status']=='failed':
                            break
                        time.sleep(.01)
                    self.assertEqual(job['status'],'failed')
                    self.assertIn('没有调用模型',job['message'])
                    worker.assert_not_called()
