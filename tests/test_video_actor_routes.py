import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np
from PIL import Image

from spatial_harness.core import Workspace
from spatial_harness.previs.previs_timeline import MOTION_CHECKS, record_beat_review
from spatial_harness.tools import local_tools
from spatial_harness.previs.video_actor_routes import mask_position, measure


class VideoActorRoutesTests(unittest.TestCase):
    def test_crop_maps_pixel_centres_to_original(self):
        mask = np.zeros((2,4), bool)
        mask[1,1:3] = True
        align = {'grid_size':[4,2], 'source_rect_xyxy':[10,5,18,9]}
        self.assertEqual(mask_position(mask, align), [13.5,7.5])
        with self.assertRaisesRegex(ValueError, 'grid'):
            mask_position(mask.T, align)

    def test_actual_pts_occlusion_and_cuts_for_each_actor(self):
        with tempfile.TemporaryDirectory() as tmp:
            ws = Workspace(tmp)
            self.assertIn('measure_video_actor_routes', {t.__name__ for t in local_tools(ws)})
            base = ws.path('evidence/reconstruction')
            base.mkdir(parents=True, exist_ok=True)
            rgb = np.random.default_rng(1).integers(0,256,(12,20,3),dtype='uint8')
            Image.fromarray(rgb).save(base/'rgb.png')
            times = [2.,2.1,2.3,2.35,2.55,2.8]
            frames, a, b = [], [], []
            for i,t in enumerate(times):
                mask = np.zeros((12,20), dtype='uint8')
                mask[1, i] = 255
                Image.fromarray(mask).save(base/f'{i}.png')
                frames.append({'index':i, 'source_frame_index':i, 'source_pts_seconds':t if i!=5 else t+.1,
                               'calibration':{'width':20,'height':12}, 'image':'rgb.png'})
                row = {'frame_index':i, 'mask':f'{i}.png'}
                a.append(row)
                if i != 2:
                    b.append(dict(row,source_frame_index=4-i) if i==1 else row)
            manifest = {'source_video_sha256':'clip', 'frames':frames, 'objects':[{'id':'a','frames':a},{'id':'b','frames':b}]}
            (base/'manifest.json').write_text(json.dumps(manifest))
            with patch('spatial_harness.previs.video_actor_routes.original_video',return_value=(Path('clip.mp4'),(20,12),times)), \
                 patch('spatial_harness.previs.video_actor_routes.original_decoder') as decoder:
                decoder.return_value.stdout = io.BytesIO(rgb.tobytes()*6)
                decoder.return_value.wait.return_value = 0
                result = measure(ws, ['a','b'], cut_indices=[4])
            self.assertEqual(result['observed_frames'], {'a':5, 'b':3})
            rows = json.loads(ws.path(result['report']).read_text())['frames']
            self.assertAlmostEqual(rows[2]['tracks']['a']['motion']['speed_px_s'], 5)
            self.assertEqual(rows[1]['tracks']['b']['status'], 'unverified_mask_time')
            self.assertIsNone(rows[2]['tracks']['b']['centre_xy_px'])
            self.assertIsNone(rows[3]['tracks']['b']['motion'])
            self.assertIsNone(rows[4]['tracks']['a']['motion'])
            self.assertEqual(rows[5]['tracks']['a']['status'], 'unverified_pts')

    def test_reviews_require_visible_evidence_and_keep_earlier_candidate_records(self):
        with tempfile.TemporaryDirectory() as tmp:
            ws = Workspace(tmp)
            report = 'work/previs-audits/first/beat-review.json'
            p = ws.path(report)
            p.parent.mkdir(parents=True)
            sheet = {'source_sha256':'original','candidate_sha256':'first','beats':[
                {'source_index':24,'pts':1.001,'pair':'work/pair.jpg','status':'rendered','people':[{'root':'runner'},{'root':'partner'}]}]}
            p.write_text(json.dumps(sheet))
            checks = dict.fromkeys(MOTION_CHECKS,'pass')
            row = {'source_index':24,'root':'runner','checks':checks,'verdict':'pass','cue':'The rear knee folds.'}
            one = record_beat_review(ws, report, [row])
            self.assertEqual(one['unreviewed'], 1)
            self.assertEqual(record_beat_review(ws, report, [row]), one)
            checks['rhythm']='unverified'
            with self.assertRaisesRegex(ValueError,'unresolved'):
                record_beat_review(ws, report, [row])
            row.update(verdict='fail',correction='Inspect the adjacent support frames')
            two = record_beat_review(ws, report, [row])
            self.assertNotEqual(one['report'], two['report'])
            self.assertTrue(ws.path(one['report']).is_file())
            self.assertEqual(two['failed'][0]['source_index'], 24)
            sheet['beats'][0].update(pair=None,status='saved_camera_aspect_differs_from_original')
            p.write_text(json.dumps(sheet))
            with self.assertRaisesRegex(ValueError,'no matched'):
                record_beat_review(ws, report, [row])

    def test_source_camera_facing_is_per_part_and_wraps_at_the_back(self):
        with tempfile.TemporaryDirectory() as tmp:
            ws = Workspace(tmp)
            report = 'work/previs-audits/facing/beat-review.json'
            path = ws.path(report)
            path.parent.mkdir(parents=True)
            model = {'head':{'view_yaw_deg':-179}, 'chest':{'view_yaw_deg':0}}
            sheet = {'source_sha256':'clip', 'candidate_sha256':'scene', 'beats':[{
                'source_index':3, 'pts':.05, 'pair':'pair.jpg', 'status':'rendered',
                'people':[{'root':'actor', 'model_facing':model}]}]}
            path.write_text(json.dumps(sheet))
            source = {'head':{'sectors':['back'], 'cue':'Back of head visible'},
                      'chest':{'sectors':['front'], 'cue':'Shirt buttons visible'}}
            checks = dict.fromkeys(MOTION_CHECKS,'pass')
            row = {'source_index':3,'root':'actor','checks':checks,'verdict':'pass',
                   'cue':'Stationary chest; head turned','source_facing':source}
            def review():
                result = record_beat_review(ws, report, [row])
                return json.loads(ws.path(result['report']).read_text())['reviewed'][0]
            self.assertEqual(review()['facing_comparison']['head']['outside_range_deg'], 0)
            model['head']['view_yaw_deg'] = 155
            path.write_text(json.dumps(sheet))
            checks['facing'] = row['verdict'] = 'unverified'
            self.assertEqual(review()['facing_comparison']['head']['status'], 'near_source_boundary')
            checks['facing'] = row['verdict'] = 'pass'
            source['head'] = {'sectors':[], 'cue':'Face hidden by partner'}
            with self.assertRaisesRegex(ValueError, 'Unresolved'):
                review()
            checks['facing'] = row['verdict'] = 'unverified'
            self.assertIsNone(review()['facing_comparison']['head']['outside_range_deg'])
            source['chest']['sectors'] = ['right', 'front_right']
            with self.assertRaisesRegex(ValueError, 'outside'):
                review()
            checks['facing'] = row['verdict'] = 'fail'
            row['correction'] = 'Turn chest while keeping planted foot'
            self.assertEqual(review()['facing_comparison']['chest']['outside_range_deg'], 22.5)
