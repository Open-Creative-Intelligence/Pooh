import json
import tempfile
import unittest
from pathlib import Path

import numpy as np
from PIL import Image

from spatial_harness.core import Workspace
from spatial_harness.previs.previs_timeline import compare_visibility, frame_depth_support, subject_depth_support
from spatial_harness.tools import local_tools


class PrevisTimelineTests(unittest.TestCase):
    def test_visible_same_time_rays_exclude_cropped_margins(self):
        source=np.zeros((4,4),dtype=bool)
        source[:,2:]=True
        candidate=np.zeros((4,8),dtype=int)
        candidate[:,:2]=3  # Original footage here has no reconstructed pixels.
        candidate[:,4:6]=3
        align={'source_size':[8,4],'grid_size':[4,4],'source_rect_xyxy':[2,0,6,4]}
        out=compare_visibility(source,candidate,3,align)
        self.assertEqual(out['visible_iou'],1.)
        self.assertEqual(out['source_pixels'],8)
        self.assertEqual(out['candidate_pixels'],8)
        self.assertEqual(out['bbox_center_offset_xy'],[0.,0.])
        self.assertEqual(out['source_bbox_xyxy'],[.5,0,.75,1.])
        self.assertEqual(out['visible_height_ratio'],1.)
        candidate.fill(0)
        self.assertEqual(compare_visibility(source,candidate,3,align)['visible_iou'],0.)
        source.fill(False)
        self.assertIsNone(compare_visibility(source,candidate,3,align)['visible_iou'])

    def test_mismatched_grid_is_an_error(self):
        with self.assertRaisesRegex(ValueError,'grid'):
            compare_visibility(np.ones((3,3),bool),np.zeros((4,4)),1,
                               {'source_size':[4,4],'grid_size':[4,4],'source_rect_xyxy':[0,0,4,4]})

    def test_available_to_modeling_session(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertIn('check_previs_timeline',{t.__name__ for t in local_tools(Workspace(tmp))})

    def test_raw_depth_coverage_uses_original_mask_and_distinguishes_missing_evidence(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            scores = np.array([[.1,2.,3.],[2.1,np.nan,5.]], dtype='<f4')
            Image.fromarray(scores.view('uint8').reshape(2,3,4)).save(base/'scores.png')
            Image.fromarray(np.array([[1,1,0],[1,1,1]], dtype='uint8')).save(base/'valid.png')
            frame = {'calibration': {'height':2, 'width':3}, 'evidence_maps':'maps.json'}
            metadata = {'valid':'valid.png', 'confidence':'scores.png','confidence_encoding':'float32_le_rgba8',
                        'high_confidence':{'threshold':2.,'quantile':.8,'distinct_scores':True}}
            (base/'maps.json').write_text(json.dumps(metadata))
            tier = frame_depth_support(frame, base.joinpath)
            mask = np.array([[1,0,1],[1,1,1]], dtype=bool)
            value = subject_depth_support(mask, tier)
            self.assertEqual(value['high_confidence_pixels'], 2)
            self.assertEqual(value['fraction_of_mask'], 2/5)
            self.assertEqual(subject_depth_support(scores<1., tier)['high_confidence_pixels'], 0)
            self.assertIsNone(subject_depth_support(np.zeros_like(mask), tier)['fraction_of_mask'])

            metadata['high_confidence']['distinct_scores'] = False
            (base/'maps.json').write_text(json.dumps(metadata))
            flat = subject_depth_support(mask, frame_depth_support(frame, base.joinpath))
            self.assertEqual(flat['status'], 'no_distinct_scores')
            self.assertIsNone(flat['high_confidence_pixels'])
            self.assertIsNone(subject_depth_support(mask, frame_depth_support({}, base.joinpath)))
