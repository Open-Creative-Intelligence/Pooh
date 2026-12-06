import json
import tempfile
import unittest
import numpy as np
from spatial_harness.core import Workspace
from spatial_harness.reconstruction.geometry import write_ply
from spatial_harness.reconstruction.motion import analyze,fit_rigid,read_points,TO_BLENDER
from spatial_harness.previs.temporal_workflow import TemporalWorkflow


def fixture(ws):
    rng=np.random.default_rng(8);source=rng.normal(size=(300,3))*[1,.4,.2];frames=[]
    for i in range(3):
        path=f'objects/track/{i}.ply';write_ply(ws.path('evidence/reconstruction/'+path),source+[i*.1,0,0],np.zeros_like(source))
        frames.append({'frame_index':i,'time_seconds':i*.4,'path':path})
    manifest={'coordinates':'glTF-compatible world axes','units':'unknown','frames':[{'time_seconds':0}],
        'objects':[{'id':'track','label':'box','frames':frames,'representative_frame':1}]}
    ws.path('evidence/reconstruction/manifest.json').write_text(json.dumps(manifest));return manifest


class TemporalTests(unittest.TestCase):
    def test_rotation_translation_no_scale(self):
        a=np.random.default_rng(5).normal(size=(600,3))*[1,.5,.3]
        angle=.08;r=np.array([[np.cos(angle),-np.sin(angle),0],[np.sin(angle),np.cos(angle),0],[0,0,1]])
        b=a@r.T+[.2,.1,0];fit=fit_rigid(a,b);self.assertTrue(fit['usable'])
        np.testing.assert_allclose(fit['matrix'][:3],np.column_stack([r,[.2,.1,0]]),atol=.003)
        self.assertFalse(fit_rigid(a,b*6)['usable'])

    def test_manifest_shared_frame_and_bad_timestamps(self):
        with tempfile.TemporaryDirectory() as folder:
            ws=Workspace(folder);m=fixture(ws);report=analyze(ws,'track')
            self.assertTrue(report['registration_passed']);self.assertFalse(report['motion_verified'])
            self.assertAlmostEqual(report['frames'][0]['matrix'][0][3],-.1,places=4)
            self.assertEqual(report['representative_frame'],1)
            m['objects'][0]['frames'][2]['time_seconds']=0
            ws.path('evidence/reconstruction/manifest.json').write_text(json.dumps(m))
            with self.assertRaises(ValueError):analyze(ws,'track')

    def test_cloud_read_rejects_truncation(self):
        with tempfile.TemporaryDirectory() as folder:
            ws=Workspace(folder);fixture(ws);p=ws.path('evidence/reconstruction/objects/track/0.ply')
            self.assertEqual(read_points(p).shape,(300,3));p.write_bytes(p.read_bytes()[:-1])
            with self.assertRaises(ValueError):read_points(p)


class WorkflowTests(unittest.IsolatedAsyncioTestCase):
    async def test_failed_execution_never_advances_and_stale_evidence(self):
        with tempfile.TemporaryDirectory() as folder:
            ws=Workspace(folder);fixture(ws);report=analyze(ws,'track');calls=[]
            async def fail(*a,**k):calls.append(a);return {'ok':False}
            workflow=TemporalWorkflow(ws,fail)
            r=await workflow.animate_scene_object('track',['Mesh']);self.assertFalse(r['ok'])
            self.assertFalse(list(ws.path('work/motion').glob('*-plan.json')))
            ws.path('evidence/reconstruction/manifest.json').write_text('{}')
            with self.assertRaisesRegex(ValueError,'changed'):await workflow.animate_scene_object('track',['Mesh'])
            self.assertEqual(len(calls),1)

class FinalGateTests(unittest.IsolatedAsyncioTestCase):
    async def test_video_only_animation_is_checked_without_cloud_binding(self):
        from spatial_harness.previs.temporal_workflow import validate_all
        with tempfile.TemporaryDirectory() as folder:
            ws=Workspace(folder);calls=[]
            async def call(action,**kw):
                calls.append(action)
                return {'ok':True,'applicable':True,'structural_passed':True,
                        'needs_review':True,'counts':{'large_rotation_step':2}}
            r=await validate_all(ws,call)
            self.assertEqual(calls,['animation_stability'])
            self.assertTrue(r['applicable']);self.assertTrue(r['passed'])
            self.assertTrue(r['objects'][0]['needs_review'])
            self.assertFalse(r['motion_verified'])

    async def test_automatic_gate_rechecks_and_rejects_failed_track(self):
        from spatial_harness.previs.temporal_workflow import validate_all
        with tempfile.TemporaryDirectory() as folder:
            ws=Workspace(folder);ws.path('work/motion').mkdir()
            ws.path('work/motion/a-plan.json').write_text('{}');calls=[]
            async def call(action,**kw):calls.append((action,kw));return {'ok':True,'sampling_check_passed':False}
            r=await validate_all(ws,call);self.assertTrue(r['applicable']);self.assertFalse(r['passed']);self.assertFalse(r['motion_verified'])
            self.assertEqual(calls[0][0],'temporal_validate');self.assertFalse(calls[0][1]['render_previews'])
