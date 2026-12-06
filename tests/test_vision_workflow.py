import json
import tempfile
import unittest
from unittest.mock import AsyncMock, patch
from langchain_core.messages import AIMessage
from langchain_core.outputs import ChatGeneration, LLMResult
from spatial_harness.core import Workspace
from spatial_harness.agent.legacy_backends import execute_backend
from spatial_harness.models.usage import UsageLedger
from spatial_harness.scene.correspondence import locate, Calibration

class VisionLoopTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        # Model orchestration tests must not start an external Blender process.
        # Real Blender geometry is verified by the dedicated smoke scripts.
        probe = patch('spatial_harness.blender.blender_session.request', return_value={'ok':True,'regions':[]})
        self.geometry_probe = probe.start()
        self.addCleanup(probe.stop)

    async def test_failed_review_causes_real_second_execution_then_stops(self):
        with tempfile.TemporaryDirectory() as root:
            ws=Workspace(root);graph=AsyncMock();rounds=[]
            async def invoke(payload,config):
                rounds.append(payload)
                ws.path('work/last-execution.json').write_text(json.dumps({'ok':True,'preview':'work/scene.png','round':len(rounds)}))
                ws.path('work/scene.png').write_bytes(b'PNG')
                return {'messages':[AIMessage(content='Executed')]}
            graph.ainvoke.side_effect=invoke
            review=AsyncMock(side_effect=[{'acceptable':False,'issues':['chair wrong'],'correction':'fix chair'},
                                         {'acceptable':True,'issues':[],'correction':''}])
            with patch('deepagents.create_deep_agent',return_value=graph), patch('spatial_harness.agent.legacy_backends.make_model'), patch('spatial_harness.agent.vision.review_render',review):
                result=await execute_backend('openai',ws,'chair',30)
            self.assertTrue(result['ok']);self.assertEqual(result['review_rounds'],2)
            self.assertEqual(len(rounds),2);self.assertIn('chair wrong',str(rounds[1]))

    async def test_unresolved_visual_review_stops_after_two_corrections(self):
        with tempfile.TemporaryDirectory() as root:
            ws=Workspace(root); graph=AsyncMock(); count=0
            async def invoke(payload,config):
                nonlocal count
                count+=1
                ws.path('work/last-execution.json').write_text(json.dumps({'ok':True,'preview':'work/scene.png','round':count}))
                ws.path('work/scene.png').write_bytes(b'new render')
                return {'messages':[AIMessage(content='executed')]}
            graph.ainvoke.side_effect=invoke
            with patch('deepagents.create_deep_agent',return_value=graph),patch('spatial_harness.agent.legacy_backends.make_model'),patch('spatial_harness.agent.vision.review_render',new_callable=AsyncMock,return_value={'acceptable':False,'issues':['still wrong'],'correction':'fix'}):
                result=await execute_backend('openai',ws,'edit',30)
            self.assertEqual(count,3);self.assertTrue(result['needs_manual_review'])

    async def test_baseline_render_never_counts_as_new_output(self):
        with tempfile.TemporaryDirectory() as root:
            ws=Workspace(root);ws.path('work/scene.png').write_bytes(b'old')
            ws.path('work/last-execution.json').write_text('{"ok":true}')
            graph=AsyncMock();graph.ainvoke.return_value={'messages':[AIMessage(content='plan only')]}
            with patch('deepagents.create_deep_agent',return_value=graph),patch('spatial_harness.agent.legacy_backends.make_model'),patch('spatial_harness.agent.vision.review_render',new_callable=AsyncMock) as review:
                result=await execute_backend('openai',ws,'edit',30)
            self.assertFalse(result['ok']);review.assert_not_called()

    async def test_usage_counts_cached_tokens_once_and_keeps_unknown_failures(self):
        with tempfile.TemporaryDirectory() as root:
            ledger=UsageLedger(Workspace(root),'openai','gpt-4.1')
            response=LLMResult(generations=[[ChatGeneration(message=AIMessage(content='x',usage_metadata={
                'input_tokens':1000,'output_tokens':100,'total_tokens':1100,'input_token_details':{'cache_read':500}}))]])
            await ledger.on_llm_end(response,run_id='one');await ledger.on_llm_end(response,run_id='one')
            self.assertEqual(ledger.summary()['call_count'],1)
            self.assertAlmostEqual(ledger.summary()['estimated_cost_usd'],.00205)
            await ledger.on_llm_error(Exception('SECRET'))
            self.assertFalse(ledger.summary()['usage_complete']);self.assertIsNone(ledger.summary()['estimated_cost_usd'])
            self.assertNotIn('SECRET',ledger.path.read_text())

class CorrespondenceTests(unittest.TestCase):
    def test_projection_excludes_behind_camera_and_outside_image(self):
        calibration={'width':100,'height':100,'fx':50,'fy':50,'cx':50,'cy':50,'world_to_camera':[[1,0,0,0],[0,1,0,0],[0,0,1,0],[0,0,0,1]]}
        refs=[{'id':'a','name':'front','path':'evidence/a.png','calibration':calibration}]
        result=locate(refs,[{'point':[0,0,2]},{'point':[0,0,-2]},{'point':[100,0,1]}])
        self.assertEqual(result['matches'][0]['sample_count'],1)
        self.assertAlmostEqual(result['matches'][0]['bbox'][0],.485)
        self.assertFalse(result['matches'][0]['occlusion_checked'])
        self.assertEqual(locate([{'id':'x'}],[{'point':[0,0,1]}])['status'],'missing_calibration')

    def test_malformed_transform_rejected(self):
        with self.assertRaises(ValueError):
            Calibration.model_validate({'width':1,'height':1,'fx':1,'fy':1,'cx':0,'cy':0,'world_to_camera':[[0]*4]*4})

class OpenAIConnectionTests(unittest.TestCase):
    def test_explicit_provider_and_reference_isolation(self):
        import os
        from pathlib import Path
        from starlette.testclient import TestClient
        from spatial_harness.app.workbench import create_app
        from test_workbench import PNG
        async def probe(key): return {'ok':True}
        with tempfile.TemporaryDirectory() as root,patch.dict(os.environ,{},clear=True):
            with TestClient(create_app(Path(root),connection_probe=probe)) as client:
                h={'x-workbench-token':client.get('/api/bootstrap').json()['token']}
                r=client.post('/api/connection',headers=h,json={'provider':'openai','api_key':'secret-for-test'})
                self.assertEqual(r.status_code,200);self.assertEqual(r.json()['provider'],'openai')
                self.assertEqual(os.environ['OPENAI_MODEL'],'gpt-4.1');self.assertNotIn('OPENROUTER_API_KEY',os.environ)
                self.assertNotIn('secret-for-test',client.get('/api/bootstrap').text)
                p=client.post('/api/projects',headers={**h,'x-filename':'x.glb'},content=b'glTF-test').json()
                base='/api/projects/'+p['id']
                ref=client.post(base+'/references',headers=h,content=PNG).json()
                c={'width':100,'height':100,'fx':50,'fy':50,'cx':50,'cy':50,'world_to_camera':[[1,0,0,0],[0,1,0,0],[0,0,1,0],[0,0,0,1]]}
                self.assertEqual(client.post(base+'/references/'+ref['id']+'/calibration',headers=h,json=c).status_code,200)
                result=client.post(base+'/locate-reference',headers=h,json={'version':p['version'],'samples':[{'point':[0,0,2]}]})
                self.assertEqual(result.json()['matches'][0]['reference_id'],ref['id'])
                self.assertEqual(client.post(base+'/locate-reference',headers=h,json={'version':'old','samples':[]}).status_code,400)
            self.assertNotIn('OPENAI_API_KEY',os.environ)


class AllReferenceImagesTests(unittest.TestCase):
    def test_all_26_images_reach_generation_and_review_evidence(self):
        from spatial_harness.agent.vision import reference_blocks
        with tempfile.TemporaryDirectory() as root:
            ws=Workspace(root);refs=[]
            for n in range(26):
                path=f'evidence/photo{n}.jpg';ws.path(path).write_bytes(bytes([n]))
                refs.append({'path':path,'name':f'photo{n}.jpg'})
            ws.path('evidence/feedback.json').write_text(json.dumps({'references':refs}))
            blocks=reference_blocks(ws)
            images=[b for b in blocks if b['type']=='image_url']
            self.assertEqual(len(images),26)
            self.assertEqual(len({b['image_url']['url'] for b in images}),26)
            self.assertIn('26/26',blocks[-2]['text'])
            refs.extend(refs[:7])
            ws.path('evidence/feedback.json').write_text(json.dumps({'references':refs}))
            with self.assertRaises(ValueError):reference_blocks(ws)

class ConnectionErrorDetailsTests(unittest.IsolatedAsyncioTestCase):
    async def test_parameter_error_is_actionable_without_echoing_key(self):
        from spatial_harness.models.connections import probe_openai
        from unittest.mock import Mock
        key='sk-test-private-key'
        error=Exception('unused');error.status_code=400
        error.body={'message':'Unsupported parameter temperature; credential '+key}
        model=Mock();model.bind_tools.return_value.ainvoke=AsyncMock(side_effect=error)
        with patch('langchain_openai.ChatOpenAI',return_value=model):
            result=await probe_openai(key,'gpt-6.1-terra','responses')
        self.assertFalse(result['ok'])
        self.assertIn('Unsupported parameter temperature',result['message'])
        self.assertNotIn(key,str(result))
