import json
import sys
import tempfile
from unittest.mock import patch
import unittest
from pathlib import Path

from spatial_harness.core import Workspace
from spatial_harness.scene.scene_sanity import check_candidate
from spatial_harness.previs.actor_environment_report import aggregate, infer_binding
from spatial_harness.paths import skill_root

sys.path.insert(0, str(skill_root()/'scripts'))
from previs_support import classify, contact, mask_state, replacement, smooth


class ContactRules(unittest.TestCase):
    def test_joint_geometry(self):
        hip, chest=(0,0,.5),(0,0,.8)
        for expected,knee,foot in [('standing',(0,0,.28),(0,0,.04)),
                                   ('sitting',(0,.22,.48),(0,.22,.25)),
                                   ('kneeling',(0,0,.27),(0,-.22,.27))]:
            self.assertEqual(classify(hip,chest,[(hip,knee,foot)]*2,1),expected)
        self.assertEqual(classify(hip,(0,.27,.52),[(hip,knee,foot)],1),'lying')

    def test_source_visibility_and_scale(self):
        box=[.3,.25,.55,.67]
        self.assertEqual(mask_state(box,.71),'visible')
        self.assertEqual(mask_state(box,.82),'airborne')
        self.assertEqual(mask_state(None,.82),'unknown')
        self.assertEqual(mask_state(box,.82,unclear=True),'unknown')
        for scale in (.001,1,25):
            self.assertEqual(contact('standing',.51*scale,scale),'support_far')
            self.assertEqual(contact('sitting',.31*scale,scale),'support_far')
            self.assertEqual(contact('standing',-.14*scale,scale),'grounded')

    def test_cuts_and_replacement(self):
        rows=[dict(frame=i,shot=int(i>=3),gap=v,status='grounded',height=1.)
              for i,v in enumerate((.01,.28,.01,.29,.30,.29))]
        smooth(rows)
        self.assertEqual(rows[1]['status'],'offset_jump')
        self.assertEqual([r['offset'] for r in rows[2:4]],[-.01,-.29])
        once=replacement((1,2,3),(0,0,0),(0,0,.2))
        self.assertEqual(replacement(once,(0,0,.2),(0,0,.2)),once)

    def test_persistent_intervals_and_json(self):
        hit=dict(type='foot_sunk',actor='p',actor_label='Lead',part='foot_L',object='slab',
                 object_label='deck',reason=None,shot=0,severity_units=.2,severity_ratio=.1)
        rows=[dict(hit,frame=i,shot=int(i>=5),severity_ratio=.2 if i==4 else .1) for i in (0,2,3,4,5,6,7)]
        issues,summary=aggregate(rows,10)
        self.assertEqual([(i['start_frame'],i['end_frame'],i['worst_frame']) for i in issues],[(2,4,4),(5,7,5)])
        self.assertEqual(summary['foot_sunk'],dict(frames=6,count=2,fraction=.6))
        self.assertEqual(json.loads(json.dumps(issues,allow_nan=False)),issues)

    def test_prop_inference_requires_motion(self):
        self.assertFalse(infer_binding([(.01,0,0)]*5))
        self.assertFalse(infer_binding([(.01,.03,.035)]*5))
        self.assertTrue(infer_binding([(.02,.03,.002)]*5))


    def test_delivery_reports_missing_receipt_and_keeps_unknown_separate(self):
        from test_scene_sanity import box,glb
        with tempfile.TemporaryDirectory() as folder:
            ws=Workspace(folder)
            def hierarchy(doc):
                doc['nodes'][1]['children']=[0]
                doc['scenes'][0]['nodes']=[1]
            meta={'asset_id':'actor','pooh_actor':True}
            def export():
                glb(ws.path('work/scene.glb'), [('Mesh',*box((0,0,0),(.1,.2,.1)))],
                    actor_extras=[meta],edit_doc=hierarchy)
            issue=dict(type='foot_sunk',text='Measured under the surface',objects=['actor'])
            audit=dict(issues=[issue],before_count=2,after_count=1,report='work/checks/actor-environment.json',
                       overview='overview.jpg',settle_summary={},unverified=[{'status':'unknown'}])
            with patch('spatial_harness.previs.actor_environment.check',return_value=audit):
                export()
                report=check_candidate(ws)
                self.assertIn('settle_missing',[i['type'] for i in report['issues']])
                meta['pooh_settle_frames']=0
                export()
                report=check_candidate(ws)
                self.assertIn('foot_sunk',[i['type'] for i in report['issues']])
                self.assertNotIn('settle_missing',[i['type'] for i in report['issues']])
                self.assertEqual(report['actor_environment']['headlines'],[issue['text']])
