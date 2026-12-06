import asyncio
import json
import os
import tempfile
import time
import unittest
from types import SimpleNamespace
from unittest.mock import patch
from PIL import Image
from spatial_harness.core import Workspace
from spatial_harness.agent.diagnosis import diagnose, validate_report
from spatial_harness.agent.edit_context import write,read
import test_workbench

REPORT={'status':'needs_user','summary':'位置不确定','issues':['缺少可验证尺寸'],'reference_ids':[],
        'question':'按原图还是保留当前位置？','choices':[{'label':'按原图','instruction':'按原图核对后修改'},
        {'label':'保留位置','instruction':'保留位置，仅修改外观'}],'coding_instruction':''}

class DiagnosisTests(unittest.TestCase):
    def test_bounded_image_selection_and_report(self):
        with tempfile.TemporaryDirectory() as root:
            ws=Workspace(root)
            Image.new('RGB',(40,40)).save(ws.path('evidence/marked.png'))
            Image.new('RGB',(40,40)).save(ws.path('evidence/source.png'))
            write(ws,'evidence/feedback.json',{'instruction':'改门','references':[{'id':'r1','path':'evidence/source.png'}]})
            calls=[]
            async def fake(messages):
                calls.append(messages)
                result={'reference_ids':['r1']} if len(calls)==1 else {**REPORT,'reference_ids':['r1']}
                return SimpleNamespace(content=json.dumps(result),usage_metadata={'input_tokens':12})
            result=asyncio.run(diagnose(ws,'openai',fake))
            self.assertEqual(result['status'],'needs_user');self.assertEqual(len(calls),2)
            self.assertEqual(result['selected_references'][0]['path'],'evidence/source.png')
            self.assertEqual(len(read(ws,'logs/diagnosis-usage.json')['calls']),2)
            self.assertFalse(ws.path('work/scene.blend').exists())
    def test_unknown_citation_and_missing_question_rejected(self):
        with self.assertRaises(ValueError):validate_report({**REPORT,'reference_ids':['unknown']},set())
        with self.assertRaises(ValueError):validate_report({**REPORT,'question':''},set())
    def test_unconfigured_does_not_call_model(self):
        with tempfile.TemporaryDirectory() as root,patch.dict(os.environ,{'SPATIAL_DIAGNOSIS_MODEL':'','SPATIAL_EVIDENCE_MODEL':''}):
            self.assertEqual(asyncio.run(diagnose(Workspace(root),'openai'))['status'],'disabled')

class DiagnosisWorkflowTests(unittest.TestCase):
    def setUp(self):
        self.patch=patch('spatial_harness.agent.diagnosis.diagnose',return_value=dict(REPORT));self.mock=self.patch.start();self.addCleanup(self.patch.stop)
        env=patch.dict(os.environ,{'POOH_DIAGNOSIS_ASK_USER':'1'});env.start();self.addCleanup(env.stop)
        self.f=test_workbench.WorkbenchTests();self.f.setUp();self.addCleanup(self.f.tearDown)
    def post(self,j,body):
        return self.f.client.post(self.f.base+'/jobs/'+j['id'],json=body,headers=self.f.headers)
    def wait(self):
        for _ in range(100):
            j=self.f.client.get(self.f.base).json()['jobs'][0]
            if j['status'] not in ('queued','running'):return j
            time.sleep(.01)
        self.fail('still running')
    def test_questions_auto_continue_by_default(self):
        with patch.dict(os.environ,{'POOH_DIAGNOSIS_ASK_USER':''}):
            j=self.f.job()
            done=self.wait() if j['status'] in ('queued','running') else j
        self.assertEqual(done['status'],'review')
        self.assertTrue(done['diagnosis_answer']['auto'])
        self.assertTrue(any(e.get('stage')=='diagnosis_skipped' for e in done['events']))
    def test_pause_then_resume_same_job(self):
        j=self.f.job();self.assertEqual(j['status'],'waiting_input')
        self.assertNotIn('candidate',j)
        self.assertEqual(self.post(j,{'action':'answer','choice':0}).status_code,202)
        done=self.wait();self.assertEqual(done['id'],j['id']);self.assertEqual(done['status'],'review')
        self.assertEqual(self.mock.call_count,1)
        self.assertEqual(self.post(j,{'action':'answer','choice':0}).status_code,400)
    def test_empty_answer_and_cancel(self):
        j=self.f.job()
        self.assertEqual(self.post(j,{'action':'answer','text':' '}).status_code,400)
        self.assertEqual(self.post(j,{'action':'cancel'}).status_code,200)
        self.assertEqual(self.post(j,{'action':'answer','choice':0}).status_code,400)
    def test_stale_scene_rejects_answer(self):
        j=self.f.job()
        from pathlib import Path
        scene=next(Path(self.f.temp.name).glob('*/work/scene.glb'))
        scene.write_bytes(b'new version outside task')
        self.assertEqual(self.post(j,{'action':'answer','choice':0}).status_code,400)
