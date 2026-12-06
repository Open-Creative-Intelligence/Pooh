import io
import json
import math
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np
from PIL import Image

from spatial_harness.previs.body_facing import facing_track, sector, torso_front, view_angles
from spatial_harness.core import Workspace
from spatial_harness.reconstruction.body_pass import attach, mask_box, person_tracks
from spatial_harness.previs.video_actor_routes import measure

UP = np.array([0., -1., 0.])
MATCHED = {'status': 'matched', 'grid_size': [20, 12], 'source_rect_xyxy': [0, 0, 20, 12]}   # pixels registered to the original   # OpenCV camera: y down


def person(front, centre=(0., 0., 5.)):
    """Named torso points in camera space for a person whose chest faces `front`."""
    front = np.asarray(front, float) / np.linalg.norm(front)
    left = np.cross(UP, front)
    c = np.asarray(centre, float)
    return {'left_shoulder': (c + .2*left + .25*UP).tolist(), 'right_shoulder': (c - .2*left + .25*UP).tolist(),
            'left_hip': (c + .12*left - .25*UP).tolist(), 'right_hip': (c - .12*left - .25*UP).tolist()}


def yaw_front(deg):
    """Front for a view yaw, person straight ahead of the lens."""
    r = math.radians(deg)
    return [math.sin(r), 0., -math.cos(r)]


def rot_y(deg):
    r = math.radians(deg)
    m = np.eye(4)
    m[:3, :3] = [[math.cos(r), 0, math.sin(r)], [0, 1, 0], [-math.sin(r), 0, math.cos(r)]]
    return m


class BodyFacingTests(unittest.TestCase):
    def test_view_yaw_matches_previs_facing_convention(self):
        for deg in (0, 45, 90, -90, 180, -135):
            front = torso_front(person(yaw_front(deg)))
            yaw, elevation = view_angles(front, [0, 0, 5])
            self.assertAlmostEqual((yaw - deg + 180) % 360 - 180, 0, places=6)
            self.assertAlmostEqual(elevation, 0, places=6)
        self.assertEqual(sector(0), 'front')
        self.assertEqual(sector(44), 'front_right')
        self.assertEqual(sector(90), 'right')
        self.assertEqual(sector(-170), 'back')

    def test_off_axis_person_measured_from_their_own_line_of_sight(self):
        # On screen right, chest pointed straight back at the lens: still 0.
        centre = np.array([3., 0., 4.])
        front = torso_front(person(-centre, centre))
        self.assertAlmostEqual(view_angles(front, centre)[0], 0, places=6)

    def test_degenerate_torso_is_unknown(self):
        p = person(yaw_front(0))
        p['right_shoulder'] = p['left_shoulder']
        p['right_hip'] = p['left_hip']
        self.assertIsNone(torso_front(p))
        self.assertIsNone(torso_front({'left_shoulder': [0, 0, 1]}))

    def test_mirrored_frame_is_flagged_and_left_out_of_smoothing(self):
        yaws = [80, 82, 84, 86, -94, 90, 92, 94]   # frame 4 is the mirrored answer to ~88
        frames = [{'source_index': i, 'points': person(yaw_front(d)), 'world_to_camera': None} for i, d in enumerate(yaws)]
        rows = facing_track(frames)
        self.assertEqual([r['status'] for r in rows].count('suspected_flip'), 1)
        self.assertEqual(rows[4]['status'], 'suspected_flip')
        self.assertAlmostEqual(rows[4]['raw_view_yaw_deg'], -94, delta=.2)
        self.assertLess(abs(rows[4]['view_yaw_deg'] - 88), 4)
        self.assertTrue(all(abs(r['view_yaw_deg'] - d) < 4 for r, d in zip(rows, yaws) if r['status'] == 'observed'))
        self.assertEqual(rows[0]['front_space'], 'camera')

    def test_cut_stops_flip_votes_and_smoothing(self):
        yaws = [0, 0, 0, 0, 180, 180, 180, 180]
        frames = [{'source_index': 10+i, 'points': person(yaw_front(d))} for i, d in enumerate(yaws)]
        # A held reversal is a turn, not a single-frame mirror: never flagged.
        self.assertNotIn('suspected_flip', [r['status'] for r in facing_track(frames)])
        frames[2]['points'] = person(yaw_front(180))
        self.assertEqual(facing_track(frames)[2]['status'], 'suspected_flip')
        frames[2]['points'] = person(yaw_front(0))
        rows = facing_track(frames, cuts=[14])
        self.assertEqual({r['status'] for r in rows}, {'observed'})
        self.assertAlmostEqual(rows[3]['view_yaw_deg'], 0, places=4)
        self.assertAlmostEqual(abs(rows[4]['view_yaw_deg']), 180, places=4)

    def test_panning_camera_is_not_a_turn_in_the_world(self):
        # The person holds one world direction; the camera yaws 10 degrees a frame, so view yaw drifts.
        frames, world_front = [], np.array([0., 0., 1.])
        for i in range(7):
            w2c = rot_y(10*i)
            frames.append({'source_index': i, 'points': person(w2c[:3, :3] @ world_front), 'world_to_camera': w2c.tolist()})
        frames[3]['points'] = person(-(rot_y(30)[:3, :3] @ world_front))
        rows = facing_track(frames)
        self.assertEqual(rows[3]['status'], 'suspected_flip')
        self.assertEqual(rows[0]['front_space'], 'reconstruction_world')
        for r in rows:
            if r['status'] == 'observed':
                np.testing.assert_allclose(r['front'], world_front, atol=1e-3)
                self.assertAlmostEqual(r['view_yaw_deg'], r['raw_view_yaw_deg'], delta=.2)
        self.assertNotAlmostEqual(rows[0]['view_yaw_deg'], rows[6]['view_yaw_deg'], delta=20)

    def test_missing_frames_stay_unknown(self):
        rows = facing_track([{'source_index': 0, 'points': None}, {'source_index': 1, 'points': person(yaw_front(30))}])
        self.assertEqual(rows[0], {'source_index': 0, 'status': 'no_estimate'})
        self.assertAlmostEqual(rows[1]['view_yaw_deg'], 30, places=4)


class BodyPassTests(unittest.TestCase):
    def test_person_tracks_and_mask_box(self):
        m = {'objects': [{'id': 'a', 'label': 'Person'}, {'id': 'b', 'label': 'tree'}]}
        self.assertEqual([o['id'] for o in person_tracks(m)], ['a'])
        self.assertEqual([o['id'] for o in person_tracks(m, ['b'])], ['b'])
        with self.assertRaisesRegex(ValueError, 'Unknown'):
            person_tracks(m, ['c'])
        mask = np.zeros((20, 20), bool)
        mask[5:15, 8:12] = True
        np.testing.assert_allclose(mask_box(mask, pad=0), [8, 5, 12, 15])
        self.assertIsNone(mask_box(np.zeros((3, 3), bool)))

    def test_partial_shoulders_require_both_mask_hits_and_reprojection(self):
        from spatial_harness.previs.body_facing import shoulder_hint
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp)/'mask.png'
            xy = np.zeros((11,2),float)
            xy[5:7] = [[7,8],[15,8]]
            points = person(yaw_front(30))
            record = {'keypoints_2d':xy.tolist(),'points':points,'reprojection_median_px':.2}
            mask = np.zeros((20,20),'uint8')
            mask[8,7] = 255
            Image.fromarray(mask).save(p)
            self.assertIsNone(shoulder_hint(record,p))
            mask[8,15] = 255
            Image.fromarray(mask).save(p)
            self.assertAlmostEqual(shoulder_hint(record,p),30,delta=1)
            record['reprojection_median_px'] = 6.
            self.assertIsNone(shoulder_hint(record,p))

    def test_attach_lists_body_files_and_rebuilds_zip(self):
        with tempfile.TemporaryDirectory() as tmp:
            b = Path(tmp)/'bundle'
            (b/'body').mkdir(parents=True)
            (b/'frames').mkdir()
            (b/'frames/000000.jpg').write_bytes(b'x')
            (b/'manifest.json').write_text(json.dumps({'artifacts': {'frames/000000.jpg': 'old'}, 'models': {}}))
            (b/'body/p0.json').write_text('{}')
            (b/'body/manifest.json').write_text(json.dumps({'tracks': {'p0': 'body/p0.json'}}))
            z = attach(b)
            m = json.loads((b/'manifest.json').read_text())
            self.assertEqual(set(m['artifacts']), {'frames/000000.jpg', 'body/p0.json', 'body/manifest.json'})
            self.assertEqual(m['body_observations'], 'body/manifest.json')
            import zipfile
            with zipfile.ZipFile(z) as f:
                self.assertIn('body/p0.json', f.namelist())


class RouteFacingTests(unittest.TestCase):
    def test_routes_carry_torso_facing_when_body_observations_exist(self):
        with tempfile.TemporaryDirectory() as tmp:
            ws = Workspace(tmp)
            base = ws.path('evidence/reconstruction')
            (base/'body').mkdir(parents=True)
            rgb = np.zeros((12, 20, 3), 'uint8')
            Image.fromarray(rgb).save(base/'rgb.png')
            times = [0., .1, .2, .3]
            frames, rows, body = [], [], []
            for i, t in enumerate(times):
                mask = np.zeros((12, 20), 'uint8')
                mask[2:6, 3+i] = 255
                Image.fromarray(mask).save(base/f'{i}.png')
                frames.append({'index': i, 'source_frame_index': i, 'source_pts_seconds': t, 'image': 'rgb.png',
                               'calibration': {'width': 20, 'height': 12, 'world_to_camera': np.eye(4).tolist()}})
                rows.append({'frame_index': i, 'mask': f'{i}.png'})
                if i != 2:
                    body.append({'frame_index': i, 'source_frame_index': i, 'status': 'estimated', 'points': person(yaw_front(60))})
            (base/'manifest.json').write_text(json.dumps({'source_video_sha256': 'clip', 'frames': frames,
                                                         'objects': [{'id': 'a', 'frames': rows}]}))
            (base/'body/a.json').write_text(json.dumps({'track': 'a', 'frames': body}))
            (base/'body/manifest.json').write_text(json.dumps({'model': 'SAM 3D Body', 'tracks': {'a': 'body/a.json'}}))
            with patch('spatial_harness.previs.video_actor_routes.original_video', return_value=(Path('clip.mp4'), (20, 12), times)), \
                 patch('spatial_harness.previs.video_actor_routes.match_pixels', return_value=MATCHED), \
                 patch('spatial_harness.previs.video_actor_routes.original_decoder') as decoder:
                decoder.return_value.stdout = io.BytesIO(rgb.tobytes()*4)
                decoder.return_value.wait.return_value = 0
                result = measure(ws, ['a'])
            self.assertEqual(result['torso_facing']['tracks']['a']['estimated_frames'], 3)
            self.assertEqual(result['torso_facing']['tracks']['a']['front_space'], 'reconstruction_world')
            out = json.loads(ws.path(result['report']).read_text())['frames']
            self.assertAlmostEqual(out[0]['tracks']['a']['torso_facing']['view_yaw_deg'], 60, places=3)
            self.assertEqual(out[2]['tracks']['a']['torso_facing']['status'], 'no_estimate')

    def test_facing_only_on_frames_the_route_verified(self):
        with tempfile.TemporaryDirectory() as tmp:
            ws = Workspace(tmp)
            base = ws.path('evidence/reconstruction')
            (base/'body').mkdir(parents=True)
            rgb = np.zeros((12, 20, 3), 'uint8')
            Image.fromarray(rgb).save(base/'rgb.png')
            times = [0., .1, .2, .3, .4]
            frames, rows, body = [], [], []
            for i, t in enumerate(times):
                mask = np.zeros((12, 20), 'uint8')
                mask[2:6, 3+i] = 255
                Image.fromarray(mask).save(base/f'{i}.png')
                # frame 1: the bundle's PTS disagrees with the decoder, so the route cannot verify it
                frames.append({'index': i, 'source_frame_index': i, 'source_pts_seconds': t + (.05 if i == 1 else 0), 'image': 'rgb.png',
                               'calibration': {'width': 20, 'height': 12, 'world_to_camera': np.eye(4).tolist()}})
                rows.append({'frame_index': i, 'mask': f'{i}.png'})
                body.append({'frame_index': i, 'source_frame_index': i, 'status': 'estimated', 'points': person(yaw_front(40)),
                             'mask': 'other.png' if i == 3 else f'{i}.png',     # frame 3: estimated on another mask
                             'torso_keypoints_in_mask': 3 if i == 4 else 4})    # frame 4: a hip outside the person
            (base/'manifest.json').write_text(json.dumps({'source_video_sha256': 'clip', 'frames': frames,
                                                         'objects': [{'id': 'a', 'frames': rows}]}))
            (base/'body/a.json').write_text(json.dumps({'track': 'a', 'frames': body}))
            (base/'body/manifest.json').write_text(json.dumps({'model': 'SAM 3D Body', 'tracks': {'a': 'body/a.json'}}))
            with patch('spatial_harness.previs.video_actor_routes.original_video', return_value=(Path('clip.mp4'), (20, 12), times)), \
                 patch('spatial_harness.previs.video_actor_routes.match_pixels', return_value=MATCHED), \
                 patch('spatial_harness.previs.video_actor_routes.original_decoder') as decoder:
                decoder.return_value.stdout = io.BytesIO(rgb.tobytes()*5)
                decoder.return_value.wait.return_value = 0
                result = measure(ws, ['a'])
            out = json.loads(ws.path(result['report']).read_text())['frames']
            self.assertEqual(out[1]['tracks']['a']['status'], 'unverified_pts')
            self.assertEqual(out[1]['tracks']['a']['torso_facing']['status'], 'route_not_verified')
            self.assertNotIn('view_yaw_deg', out[1]['tracks']['a']['torso_facing'])
            self.assertEqual(out[3]['tracks']['a']['torso_facing']['status'], 'different_mask')
            self.assertEqual(out[4]['tracks']['a']['torso_facing']['status'], 'torso_outside_mask')
            for i in (0, 2):
                self.assertEqual(out[i]['tracks']['a']['status'], 'observed')
                self.assertAlmostEqual(out[i]['tracks']['a']['torso_facing']['view_yaw_deg'], 40, places=3)
            summary = result['torso_facing']['tracks']['a']
            self.assertEqual(summary['estimated_frames'], 2)
            self.assertEqual(summary['withheld_frames'], {'different_mask': 1, 'route_not_verified': 1, 'torso_outside_mask': 1})

    def test_routes_report_unavailable_without_body(self):
        from spatial_harness.previs.video_actor_routes import torso_facing
        with tempfile.TemporaryDirectory() as tmp:
            r = torso_facing(Workspace(tmp), None, ['a'], {}, 0, 1, set(), {})
            self.assertEqual(r['summary']['status'], 'unavailable')


if __name__ == '__main__':
    unittest.main()
