import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np
from PIL import Image

from spatial_harness.previs.previs_pose_sanity import pose_issues
from spatial_harness.previs.video_actor_poses import MHR, projection_evidence


class PoseEvidenceTest(unittest.TestCase):
    def test_crop_verifies_shoulder_support_without_scoring_inferred_legs(self):
        with tempfile.TemporaryDirectory() as folder:
            self.path = Path(folder).joinpath
            base = self.path('evidence/reconstruction')
            (base / 'body').mkdir(parents=True)
            Image.new('L', (8, 8), 255).save(base / 'mask.png')
            xy = [[2, 11] for _ in range(70)]
            xy[5], xy[6] = [1, 2], [6, 2]
            record = dict(frame_index=0, status='estimated', mask='mask.png', keypoints_2d=xy,
                          keypoints_camera=[], torso_keypoints_in_mask=2)
            (base / 'body/manifest.json').write_text(json.dumps({'tracks': {'person': 'body/person.json'}}))
            (base / 'body/person.json').write_text(json.dumps({'frames': [record]}))
            ev = projection_evidence(record, base / 'mask.png')
            report = {'projection_evidence_version': 1, 'frames': {'person': {'0': {
                'source': 'sam3d_body', 'status': 'observed', 'projection_evidence': ev}}}, 'routes_report': 'routes.json'}
            self.path('routes.json').write_text(json.dumps({'frames': [{'source_index': 0, 'tracks': {
                'person': {'status': 'observed', 'mask': 'mask.png'}}}]}))
            out = self.path('work/motion-observations/poses.json')
            out.parent.mkdir(parents=True)
            raw = json.dumps(report).encode()
            out.write_bytes(raw)
            counts = dict.fromkeys(MHR, 0)
            counts['thigh_L'] = 1
            meta = {'pooh_actor': True, 'asset_id': 'person', 'pooh_pose_report': out.name,
                    'pooh_pose_sha256': hashlib.sha256(raw).hexdigest(), 'pooh_pose_times': '{"0":0}',
                    'pooh_pose_key_counts': counts}
            doc = {'nodes': [{'extras': meta, 'children': [1, 2]}, {'extras': {'pooh_previs_part': 'chest'}},
                             {'extras': {'pooh_previs_part': 'thigh_L'}}]}
            pose = dict.fromkeys(MHR)
            pose.update(chest_front={'camera': [0, 0, 1]}, spine_up={'camera': [0, -1, 0]},
                        thigh_L={'camera': [1, 0, 0]})
            with patch('spatial_harness.previs.previs_pose_sanity.body_pose', return_value=pose):
                self.assertEqual(pose_issues(self, doc, None), [])
                Image.new('L', (8, 8), 0).save(base / 'mask.png')
                self.assertTrue(pose_issues(self, doc, None))

    def test_correct_receipt_on_substituted_pose_still_fails(self):
        with tempfile.TemporaryDirectory() as directory:
            self.path = Path(directory).joinpath
            body = self.path('evidence/reconstruction/body')
            body.mkdir(parents=True)
            (body / 'manifest.json').write_text(json.dumps({'tracks': {'person': 'body/person.json'}}))
            record = {'frame_index': 0, 'status': 'estimated', 'keypoints_camera': []}
            (body / 'person.json').write_text(json.dumps({'frames': [record]}))
            reports = self.path('work/motion-observations')
            reports.mkdir(parents=True)
            self.path('routes.json').write_text(json.dumps({'frames': [
                {'source_index': 0, 'tracks': {'person': {'status': 'observed'}}}]}))
            raw = json.dumps({'frames': {'person': {'0': {'source': 'sam3d_body', 'status': 'observed'}}},
                              'routes_report': 'routes.json'}).encode()
            (reports / 'poses.json').write_bytes(raw)
            counts = dict.fromkeys(MHR, 0)
            counts['upper_arm_L'] = 1
            actor = {'children': [1, 2], 'extras': {'pooh_actor': True, 'asset_id': 'person',
                     'pooh_pose_report': 'poses.json', 'pooh_pose_sha256': hashlib.sha256(raw).hexdigest(),
                     'pooh_pose_times': '{"0": 0}', 'pooh_pose_key_counts': counts}}
            doc = {'nodes': [actor, {'extras': {'pooh_previs_part': 'chest'}},
                            {'extras': {'pooh_previs_part': 'upper_arm_L'}}]}
            directions = dict.fromkeys(MHR)
            directions.update(chest_front={'camera': [0., 0., 1.]}, spine_up={'camera': [0., -1., 0.]},
                              upper_arm_L={'camera': [0., -1., 0.]})
            with patch('spatial_harness.previs.previs_pose_sanity.body_pose', return_value=directions):
                self.assertIn('upper_arm_L', pose_issues(self, doc, None)[0]['text'])
                doc['nodes'][2]['rotation'] = np.array([1., 0., 0., 0.])
                self.assertEqual(pose_issues(self, doc, None), [])
