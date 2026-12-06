import unittest
from copy import deepcopy
from spatial_harness.scene.geometry_gate import summarize,regression

def report(loss=0.,coverage=1.):
    return summarize([{'reference_id':name,'regions':[{'cell':i,'samples':100,'loss':loss,'within_5_percent':coverage} for i in range(9)]} for name in ('a','b')])

class GeometryGateTests(unittest.TestCase):
    def test_good(self):self.assertTrue(report()['verified'])
    def test_missing(self):self.assertFalse(summarize([])['verified'])
    def test_bad_coverage(self):self.assertFalse(report(.1,.4)['verified'])
    def test_local_regression_not_hidden_by_average(self):
        before=report(.2,.4);after=deepcopy(before)
        after['regions'][0]['loss']=.3
        after['regions'][1]['loss']=0
        self.assertTrue(regression(before,after))
    def test_improvement(self):self.assertFalse(regression(report(.3,.3),report(.2,.4)))
    def test_lost_evidence(self):self.assertTrue(regression(report(),summarize([])))
    def test_changed_calibration(self):
        a=report();b=report();a['evidence_sha256']='old';b['evidence_sha256']='new'
        self.assertTrue(regression(a,b))
    def test_sparse_region_unverified(self):
        r=[{'cell':0,'samples':1,'loss':0,'within_5_percent':1}]
        self.assertFalse(summarize([{'reference_id':'a','regions':r},{'reference_id':'b','regions':r}])['verified'])

import tempfile
from unittest.mock import patch
from spatial_harness.core import Workspace
from spatial_harness.tools import dispatch_tool

class DispatchGateTests(unittest.IsolatedAsyncioTestCase):
    async def run_case(self,before,after):
        with tempfile.TemporaryDirectory() as folder:
            ws=Workspace(folder);ws.path('work/original.txt').write_text('keep')
            # The geometry gate only runs for projects with calibrated multi-view cameras.
            ws.path('evidence/sparse/0').mkdir(parents=True,exist_ok=True)
            for name in ('cameras.txt','images.txt'):ws.path('evidence/sparse/0/'+name).write_text('# calibrated')
            async def backend(*args,**kwargs):
                ws.path('work/original.txt').write_text('changed')
                return {'ok':True}
            with patch('spatial_harness.blender.blender_session.request',side_effect=[before,after,{'ok':True,'applicable':False}]), patch('spatial_harness.agent.backends.execute_backend',side_effect=backend), patch('spatial_harness.tools.validate_artifacts',return_value={'artifact_check_passed':True}):
                result=await dispatch_tool(ws,allowed_backends={'openai'})('openai','refine')
            return result,ws.path('work/original.txt').read_text()
    async def test_regression_rolls_back(self):
        result,content=await self.run_case(report(),report(.3,.2))
        self.assertFalse(result['ok']);self.assertTrue(result['rolled_back']);self.assertEqual(content,'keep')
    async def test_improved_unverified_not_silently_passed(self):
        result,content=await self.run_case(report(.3,.2),report(.2,.4))
        self.assertTrue(result['ok']);self.assertTrue(result['needs_manual_review']);self.assertEqual(content,'changed')
    async def test_missing_calibration_requires_review(self):
        result,_=await self.run_case(summarize([]),summarize([]))
        self.assertTrue(result['needs_manual_review'])

class UncalibratedProjectTests(unittest.IsolatedAsyncioTestCase):
    async def test_single_image_project_skips_geometry_check(self):
        with tempfile.TemporaryDirectory() as folder:
            ws=Workspace(folder);events=[]
            async def backend(*args,**kwargs):return {'ok':True}
            # Only the temporal check may reach Blender; the geometry gate must not ask for cameras.
            with patch('spatial_harness.blender.blender_session.request',side_effect=[{'ok':True,'applicable':False}]) as session, patch('spatial_harness.agent.backends.execute_backend',side_effect=backend), patch('spatial_harness.tools.validate_artifacts',return_value={'artifact_check_passed':True}):
                result=await dispatch_tool(ws,allowed_backends={'openai'},on_event=events.append)('openai','build')
            self.assertTrue(result['ok']);self.assertTrue(result['needs_manual_review'])
            self.assertFalse(result['geometry_validation']['applicable'])
            self.assertEqual(session.call_count,1)
            messages=[e['message'] for e in events if e.get('stage')=='geometry_check']
            self.assertTrue(any('跳过几何检查' in m for m in messages));self.assertFalse(any('Errno' in m for m in messages))

class SoftFeedbackGateTests(unittest.IsolatedAsyncioTestCase):
    async def run_soft(self, artifact_ok):
        import json
        from unittest.mock import AsyncMock
        with tempfile.TemporaryDirectory() as folder:
            ws=Workspace(folder);ws.path('work/original.txt').write_text('keep')
            ws.path('evidence/feedback-policy.json').write_text(json.dumps({'mode':'visual_primary_soft'}))
            async def backend(*args,**kwargs):
                ws.path('work/original.txt').write_text('changed');return {'ok':True}
            with patch('spatial_harness.blender.blender_session.request',side_effect=[report(),report(.3,.2)]), patch('spatial_harness.agent.backends.execute_backend',side_effect=backend), patch('spatial_harness.previs.temporal_workflow.validate_all',new=AsyncMock(return_value={'applicable':True,'passed':False})), patch('spatial_harness.tools.validate_artifacts',return_value={'artifact_check_passed':artifact_ok}):
                result=await dispatch_tool(ws,allowed_backends={'openai'})('openai','refine')
            return result,ws.path('work/original.txt').read_text()
    async def test_soft_quality_failure_keeps_candidate(self):
        result,content=await self.run_soft(True)
        self.assertTrue(result['ok']);self.assertEqual(result['quality_status'],'needs_improvement');self.assertTrue(result['needs_manual_review']);self.assertEqual(content,'changed')
    async def test_broken_artifact_still_rolls_back(self):
        result,content=await self.run_soft(False)
        self.assertFalse(result['ok']);self.assertTrue(result['rolled_back']);self.assertEqual(content,'keep')
