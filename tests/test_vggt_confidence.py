import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import numpy as np
from PIL import Image

from spatial_harness.core import Workspace
from spatial_harness.reconstruction.evidence_maps import add_vggt_confidence, encode_maps, read_vggt_confidence
from spatial_harness.reconstruction.geometry import unproject, valid_depth, write_ply
from spatial_harness.reconstruction.motion import read_points
from spatial_harness.reconstruction.region_measurement import measure
from spatial_harness.reconstruction.scene_evidence import prepare


class VggtConfidenceTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.ws = Workspace(tmp.name)
        self.root = self.ws.path('evidence/reconstruction')
        self.root.mkdir()
        self.depth = np.full((20, 30), 2., dtype=np.float32)
        self.raw = np.tile(np.arange(30, dtype=np.float32), (20, 1))
        self.rgb = np.zeros((20, 30, 3), dtype=np.uint8)
        self.camera = np.diag([1., -1., -1., 1.])
        self.camera[:3, 3] = [1., 3., 0.]
        self.k = np.array([[20., 0., 15.], [0., 20., 10.], [0., 0., 1.]])

    def save(self):
        valid = valid_depth(self.depth, self.raw)
        points = unproject(self.depth, self.k, self.camera)
        maps = encode_maps(self.root, 0, self.depth, valid, units='shared units', scale_status='unknown')
        add_vggt_confidence(self.root, 0, maps, self.raw, self.depth, points, self.rgb)
        (self.root/'maps.json').write_text(json.dumps(maps))
        Image.fromarray(self.rgb).save(self.root/'frame.png')
        weak = np.indices(self.depth.shape)[1] < 12
        Image.fromarray(weak.astype(np.uint8)*255).save(self.root/'near.png')
        write_ply(self.root/'near.ply', points[weak & valid], self.rgb[weak & valid])
        frame = {'index':0,'time_seconds':0.,'image':'frame.png','evidence_maps':'maps.json',
                 'calibration':{'width':30,'height':20,'fx':20,'fy':20,'cx':15,'cy':10,
                                'world_to_camera':self.camera.tolist()}}
        manifest = {'schema':'spatial-perception-v1','coordinates':'shared world','units':'unknown',
                    'frames':[frame],'objects':[{'id':'person','label':'person','representative_frame':0,
                    'frames':[{'frame_index':0,'path':'near.ply','mask':'near.png'}]}]}
        (self.root/'manifest.json').write_text(json.dumps(manifest))
        return maps, points

    def test_raw_bits_threshold_and_exported_world_coordinates(self):
        self.raw[0, 0] = np.nan
        self.raw[0, 1] = np.inf
        self.raw[0, 2] = -0.
        self.depth[2, 29] = 0.
        maps, points = self.save()
        raw = read_vggt_confidence(self.root / maps['confidence'])
        np.testing.assert_array_equal(raw.view('<u4'), self.raw.view('<u4'))
        eligible = np.isfinite(self.raw) & (self.depth > 0)
        threshold = np.quantile(self.raw[eligible], .8)
        selected = eligible & (self.raw >= threshold)
        record = maps['high_confidence']
        self.assertEqual(record['threshold'], threshold)
        self.assertEqual(record['eligible_pixels'], int(eligible.sum()))
        self.assertEqual(record['selected_pixels'], int(selected.sum()))
        np.testing.assert_allclose(read_points(self.root / record['cloud']), points[selected], atol=1e-6)

    def test_frame_wide_support_distinguished_from_region_ranking(self):
        maps, points = self.save()
        full = [[0,0], [1,0], [1,1], [0,1]]
        relative = measure(self.ws, 0, full, object_id='person', confidence_quantile=.8)
        self.assertGreater(relative['valid_samples'], 0)
        self.assertEqual(relative['confidence']['frame_high_confidence']['pixels'], 0)
        weak = measure(self.ws, 0, full, object_id='person', use_frame_high_confidence=True)
        self.assertEqual(weak['status'], 'insufficient_geometry')
        self.assertEqual(weak['valid_samples'], 0)
        strong = measure(self.ws, 0, full, use_frame_high_confidence=True)
        keep = self.raw >= maps['high_confidence']['threshold']
        self.assertEqual(strong['valid_samples'], int(keep.sum()))
        np.testing.assert_allclose(strong['centroid'], np.median(points[keep],axis=0),atol=1e-6)
        doc = prepare(self.ws, ['person'], 0)
        self.assertEqual(doc['high_confidence']['threshold'], maps['high_confidence']['threshold'])
        support = doc['objects'][0]['high_confidence_support']
        self.assertEqual(support['mask_pixels'], 240)
        self.assertEqual(support['pixels'], 0)
        self.assertIsNone(support['bounds'])

    def test_constant_scores_do_not_create_spurious_high_tier(self):
        self.raw.fill(1.)
        maps, _ = self.save()
        tier = maps['high_confidence']
        self.assertFalse(tier['distinct_scores'])
        self.assertEqual(tier['selected_pixels'], 0)
        self.assertEqual(tier['exported_point_count'], 0)
        self.assertTrue((self.root / tier['cloud']).is_file())
        result = measure(self.ws, 0, [[0,0],[1,0],[1,1],[0,1]], use_frame_high_confidence=True)
        self.assertEqual(result['valid_samples'], 0)
