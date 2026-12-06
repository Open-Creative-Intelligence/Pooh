import io
import json
import hashlib
import stat
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import numpy as np
from PIL import Image

from spatial_harness.previs.body_facing import KEYPOINTS
from spatial_harness.core import Workspace
from spatial_harness.tools import local_tools
from spatial_harness.previs.video_actor_poses import body_pose, head_front, image_pose, measure_poses, mediapipe_pose

MATCHED = {'status': 'matched', 'grid_size': [20, 12], 'source_rect_xyxy': [0, 0, 20, 12]}


def mhr_person():
    """70 MHR keypoints in OpenCV camera space: a person facing the lens, right arm reaching out to screen left."""
    kp = [[0., 0., 5.] for _ in range(70)]
    put = lambda i, p: kp.__setitem__(i, list(p))
    put(5, (.2, -.5, 5)); put(6, (-.2, -.5, 5))            # left shoulder on screen right when facing the lens
    put(9, (.12, 0, 5)); put(10, (-.12, 0, 5))
    put(7, (.25, -.2, 5)); put(62, (.25, .05, 5)); put(51, (.25, .15, 5))     # left arm hangs down
    put(8, (-.5, -.5, 5)); put(41, (-.8, -.5, 5)); put(30, (-.9, -.5, 5))     # right arm straight out to screen left
    put(11, (.12, .45, 5)); put(13, (.12, .9, 5)); put(17, (.12, .95, 5.05)); put(15, (.12, .95, 4.85))
    put(12, (-.12, .45, 5)); put(14, (-.12, .9, 5)); put(20, (-.12, .95, 5.05)); put(18, (-.12, .95, 4.85))
    put(0, (0, -.82, 4.88)); put(3, (.08, -.82, 5)); put(4, (-.08, -.82, 5))
    return kp


class PoseMathTests(unittest.TestCase):
    def test_body_pose_directions(self):
        pose = body_pose(mhr_person(), np.eye(4).tolist())
        np.testing.assert_allclose(pose['upper_arm_R']['camera'], [-1, 0, 0], atol=1e-6)
        np.testing.assert_allclose(pose['forearm_L']['camera'], [0, 1, 0], atol=1e-6)       # hanging down (y down)
        np.testing.assert_allclose(pose['shin_L']['camera'], [0, 1, 0], atol=1e-6)
        np.testing.assert_allclose(pose['chest_front']['camera'], [0, 0, -1], atol=1e-6)    # toward the lens
        np.testing.assert_allclose(pose['head_front']['camera'], [0, 0, -1], atol=1e-6)
        np.testing.assert_allclose(pose['spine_up']['camera'], [0, -1, 0], atol=1e-6)     # y down, so up is -y
        self.assertLess(pose['foot_L']['camera'][2], 0)                                     # toes toward the lens
        self.assertIn('world', pose['thigh_R'])
        self.assertNotIn('world', body_pose(mhr_person())['thigh_R'])

    def test_head_front_needs_an_ear_line(self):
        kp = mhr_person(); kp[3] = kp[4]
        self.assertIsNone(head_front(kp))

    def test_image_pose_keeps_unseen_joints_unknown(self):
        lm = [[0, 0, .9] for _ in range(33)]
        lm[11], lm[13] = [10, 10, .9], [10, 20, .9]
        lm[12], lm[14] = [5, 10, .9], [5, 20, .2]
        pose = image_pose(lm)
        np.testing.assert_allclose(pose['upper_arm_L']['image'], [0, 1])
        self.assertIsNone(pose['upper_arm_R'])

    def test_world_pose_uses_camera_axes_and_visibility_of_all_contributors(self):
        world = np.zeros((33, 3))
        for ids, values in [((11, 12), ((.2, -.5, 0), (-.2, -.5, 0))),
                            ((23, 24), ((.1, 0, 0), (-.1, 0, 0))),
                            ((7, 8), ((.1, -.8, 0), (-.1, -.8, 0)))]:
            world[list(ids)] = values
        world[0] = [0, -.8, -.1]
        world[13] = [.2, -.5, -.3]
        lm = [[0, 0, .5] for _ in range(33)]
        pose = mediapipe_pose(world, lm)
        for key in ('chest_front', 'head_front', 'upper_arm_L'):
            self.assertEqual(pose[key], {'camera': [0, 0, -1]})
        self.assertEqual(pose['spine_up'], {'camera': [0, -1, 0]})
        for i in (7, 13, 24):
            lm[i][2] = .4999
        pose = mediapipe_pose(world, lm)
        for key in ('chest_front', 'spine_up', 'head_front', 'upper_arm_L', 'forearm_L'):
            self.assertIsNone(pose[key], key)


def bundle(ws, with_body):
    base = ws.path('evidence/reconstruction')
    (base/'body').mkdir(parents=True)
    Image.fromarray(np.zeros((12, 20, 3), 'uint8')).save(base/'rgb.png')
    times = [0., .1, .2]
    frames, rows, body = [], [], []
    for i, t in enumerate(times):
        mask = np.zeros((12, 20), 'uint8'); mask[2:9, 5+i:9+i] = 255
        Image.fromarray(mask).save(base/f'{i}.png')
        frames.append({'index': i, 'source_frame_index': i, 'source_pts_seconds': t, 'image': 'rgb.png',
                       'calibration': {'width': 20, 'height': 12, 'world_to_camera': np.eye(4).tolist()}})
        rows.append({'frame_index': i, 'mask': f'{i}.png'})
        body.append({'frame_index': i, 'source_frame_index': i, 'status': 'estimated', 'mask': f'{i}.png',
                     'keypoints_camera': mhr_person(), 'points': {n: mhr_person()[k] for n, k in KEYPOINTS.items()}, 'torso_keypoints_in_mask': 2 if i == 2 else 4})
    (base/'manifest.json').write_text(json.dumps({'source_video_sha256': 'clip', 'frames': frames,
                                                 'objects': [{'id': 'a', 'frames': rows}]}))
    if with_body:
        (base/'body/a.json').write_text(json.dumps({'track': 'a', 'frames': body}))
        (base/'body/manifest.json').write_text(json.dumps({'model': 'SAM 3D Body', 'tracks': {'a': 'body/a.json'}}))
    return times


def run(ws, times, **kw):
    rgb = np.zeros((12, 20, 3), 'uint8')
    with patch('spatial_harness.previs.video_actor_routes.original_video', return_value=(Path('clip.mp4'), (20, 12), times)), \
         patch('spatial_harness.previs.video_actor_routes.match_pixels', return_value=MATCHED), \
         patch('spatial_harness.previs.video_actor_routes.original_decoder') as decoder:
        decoder.return_value.stdout = io.BytesIO(rgb.tobytes()*len(times))
        decoder.return_value.wait.return_value = 0
        return measure_poses(ws, ['a'], **kw)


class MeasurePosesTests(unittest.TestCase):
    def test_crop_keeps_supported_parts_and_records_unconfirmed_joints(self):
        with tempfile.TemporaryDirectory() as tmp:
            ws = Workspace(tmp)
            times = bundle(ws, with_body=True)
            path = ws.path('evidence/reconstruction/body/a.json')
            data = json.loads(path.read_text())
            for i, frame in enumerate(data['frames']):
                xy = [[6+i, 22] for _ in range(70)]
                xy[5] = [8+i, 4]
                if i == 0:
                    xy[6] = [5, 4]
                elif i == 1:
                    xy[6] = [1, 4]  # Wrong mask pixel inside the image.
                    xy[7] = [7, 6]  # Left upper arm is still supported.
                frame['keypoints_2d'] = xy
                frame['keypoints_camera'][9][2] = 6.0  # Twist hips away from the shoulder line.
            path.write_text(json.dumps(data))
            with patch('spatial_harness.reconstruction.gpu_perception.load_config', return_value={}):
                rows = json.loads(ws.path(run(ws, times)['report']).read_text())['frames']['a']
            ev = rows['0']['projection_evidence']
            self.assertEqual(ev['joints']['9']['state'], 'outside_frame')
            self.assertEqual(ev['parts']['shoulder_line'], 'mask_supported_2d')
            for name in ('spine_up', 'chest_front', 'thigh_L'):
                self.assertEqual(ev['parts'][name], 'inferred')
            pose = rows['0']['parts']
            np.testing.assert_allclose(np.cross(pose['chest_front']['camera'], pose['spine_up']['camera']),
                                       [-1, 0, 0], atol=.001)
            self.assertEqual(rows['1']['source'], 'sam3d_body')
            self.assertEqual(rows['1']['projection_evidence']['joints']['6']['state'], 'outside_mask')
            self.assertEqual(rows['1']['projection_evidence']['parts']['upper_arm_L'], 'mask_supported_2d')
            self.assertEqual(rows['1']['projection_evidence']['parts']['shoulder_line'], 'inferred')
            self.assertEqual(rows['2']['status'], 'no_supported_segment')
            self.assertEqual(rows['2']['projection_evidence']['joints']['5']['state'], 'in_mask')

    def test_long_clip_has_one_pose_report_and_two_registered_route_windows(self):
        with tempfile.TemporaryDirectory() as tmp:
            ws = Workspace(tmp)
            bundle(ws, with_body=True)
            base = ws.path('evidence/reconstruction')
            data = json.loads((base/'manifest.json').read_text())
            template = data['frames'][0]
            body = json.loads((base/'body/a.json').read_text())
            estimate = body['frames'][0]
            indices = [0, 598, 599, 600, 601, 602, 603, 799]
            data['frames'] = [dict(template, index=i, source_frame_index=i, source_pts_seconds=i*.04) for i in indices]
            data['objects'][0]['frames'] = [dict(frame_index=i, mask='0.png') for i in indices]
            (base/'manifest.json').write_text(json.dumps(data))
            body['frames'] = []
            for i in indices[1:-1]:
                row = dict(estimate, frame_index=i, source_frame_index=i)
                if i >= 601:
                    # Turn the torso a quarter turn at a real cut inside the second window.
                    row['points'] = {k: [z-5, y, 5-x] for k,(x,y,z) in estimate['points'].items()}
                body['frames'].append(row)
            (base/'body/a.json').write_text(json.dumps(body))
            def decode(video, start, stop):
                return Mock(stdout=io.BytesIO(bytes((stop-start)*20*12*3)), wait=lambda: 0)
            def fallback(items):
                self.assertEqual([it['key'] for it in items], ['a@0', 'a@799'])
                return {'a@799': {'landmarks': [[0,0,1]]*33, 'world': [[0,j,0] for j in range(33)]}}
            clip = Path('clip.mp4')
            pts = [i*.04 for i in range(800)]
            with patch('spatial_harness.previs.video_actor_routes.original_video', return_value=(clip,(20,12),pts)), \
                 patch('spatial_harness.previs.video_actor_routes.original_decoder', side_effect=decode) as decoder, \
                 patch('spatial_harness.previs.video_actor_routes.match_pixels', return_value=MATCHED):
                result = measure_poses(ws, ['a'], cut_indices=[23,601], mediapipe_runner=fallback)
            self.assertEqual([c.args for c in decoder.call_args_list], [(clip,0,600),(clip,600,800)])
            poses = json.loads(ws.path(result['report']).read_text())
            self.assertEqual(poses['windows'], [[0,600],[600,800]])
            self.assertEqual(list(map(int, poses['frames']['a'])), list(range(800)))
            self.assertEqual(len(list(ws.path('work/motion-observations').glob('poses-*.json'))), 1)
            self.assertEqual(poses['tracks']['a'], dict(source=['mediapipe_3d','sam3d_body'], posed_frames=7,
                sources={'sam3d_body':6,'mediapipe_3d':1}, without_pose={'missing_source_frame':792,'no_detection':1}))
            segments = [json.loads(ws.path(p).read_text()) for p in poses['routes_reports']]
            self.assertEqual([r['cut_indices'] for r in segments], [[23],[601]])
            self.assertEqual([r['observed_frames']['a'] for r in segments], [3,5])
            routes = json.loads(ws.path(poses['routes_report']).read_text())
            self.assertEqual(routes['frames'], segments[0]['frames'] + segments[1]['frames'])
            self.assertEqual(routes['observed_frames'], {'a':8})
            self.assertEqual(routes['torso_facing']['tracks']['a']['estimated_frames'], 6)
            before, after = [routes['frames'][i]['tracks']['a'] for i in (600,601)]
            self.assertIsNotNone(before['motion'])
            self.assertIsNone(after['motion'])
            for track in (before, after):
                facing = track['torso_facing']
                self.assertEqual(facing['raw_view_yaw_deg'], facing['view_yaw_deg'])
            self.assertAlmostEqual(abs(before['torso_facing']['view_yaw_deg']-after['torso_facing']['view_yaw_deg']), 90)

    def test_tool_is_offered_to_the_agent(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertIn('measure_video_actor_poses', {t.__name__ for t in local_tools(Workspace(tmp))})

    def test_sam3d_body_poses_on_verified_frames(self):
        with tempfile.TemporaryDirectory() as tmp:
            ws = Workspace(tmp); times = bundle(ws, with_body=True)
            calls = []
            lm = [[0, 0, .9] for _ in range(33)]
            def fake(items):
                calls.extend(i['key'] for i in items)
                return {i['key']: {'landmarks': lm, 'world': None} for i in items}
            result = run(ws, times, mediapipe_runner=fake)
            self.assertEqual(calls, ['a@2'], 'only the frame SAM 3D Body withheld goes to MediaPipe')
            self.assertEqual(result['tracks']['a']['source'], ['mediapipe_2d', 'sam3d_body'])
            self.assertEqual(result['tracks']['a']['posed_frames'], 3)
            frames = json.loads(ws.path(result['report']).read_text())['frames']['a']
            np.testing.assert_allclose(frames['0']['parts']['upper_arm_R']['camera'], [-1, 0, 0], atol=1e-4)
            self.assertEqual(frames['2']['source'], 'mediapipe_2d')
            self.assertEqual(frames['2']['sam3d_body'], 'torso_outside_mask')
            with patch('spatial_harness.reconstruction.gpu_perception.load_config', return_value={}):
                result = run(ws, times)
            self.assertEqual(result['tracks']['a']['without_pose'], {'torso_outside_mask': 1})

    def test_mediapipe_fallback_without_body(self):
        with tempfile.TemporaryDirectory() as tmp:
            ws = Workspace(tmp); times = bundle(ws, with_body=False)
            lm = [[0, 0, .9] for _ in range(33)]; lm[23], lm[25] = [6, 4, .9], [6, 8, .9]
            seen = []
            def fake(items):
                seen.extend(i['key'] for i in items)
                return {'a@0': {'landmarks': lm, 'world': None}, 'a@1': {'landmarks': None, 'world': None},
                        'a@2': {'landmarks': lm, 'world': [[0, 0, j] for j in range(33)]}}
            result = run(ws, times, mediapipe_runner=fake)
            self.assertEqual(seen, ['a@0', 'a@1', 'a@2'])
            self.assertEqual(result['tracks']['a']['source'], ['mediapipe_2d', 'mediapipe_3d'])
            self.assertEqual(result['tracks']['a']['without_pose'], {'no_detection': 1})
            frames = json.loads(ws.path(result['report']).read_text())['frames']['a']
            self.assertEqual(frames['0']['parts']['thigh_L']['image'], [0.0, 1.0])
            self.assertEqual(frames['2']['parts']['thigh_L'], {'camera': [0, 0, 1]})

    def test_withheld_estimates_fall_back_only_on_same_mask(self):
        with tempfile.TemporaryDirectory() as tmp:
            ws = Workspace(tmp)
            times = bundle(ws, with_body=True)
            path = ws.path('evidence/reconstruction/body/a.json')
            data = json.loads(path.read_text())
            data['frames'][0]['mask'] = 'other-person.png'
            data['frames'][0]['status'] = 'no_estimate'
            data['frames'][1]['status'] = 'no_estimate'
            path.write_text(json.dumps(data))
            def detect(items):
                self.assertEqual([i['key'] for i in items], ['a@1', 'a@2'])
                return {i['key']: {'landmarks': [[0, 0, 1]] * 33, 'world': [[0, j, 0] for j in range(33)]}
                        for i in items}
            result = run(ws, times, mediapipe_runner=detect)
            rows = json.loads(ws.path(result['report']).read_text())['frames']['a']
            self.assertEqual(rows['0'], {'status': 'different_mask'})
            for i, reason in [('1', 'no_estimate'), ('2', 'torso_outside_mask')]:
                self.assertEqual((rows[i]['source'], rows[i]['sam3d_body']), ('mediapipe_3d', reason))

    def test_no_body_and_no_mediapipe_says_so(self):
        with tempfile.TemporaryDirectory() as tmp:
            ws = Workspace(tmp); times = bundle(ws, with_body=False)
            with patch('spatial_harness.reconstruction.gpu_perception.load_config', return_value={}):
                result = run(ws, times)
            self.assertEqual(result['tracks']['a']['without_pose'], {'no_pose_model': 3})
            self.assertEqual(result['mediapipe']['status'], 'unavailable')
            self.assertIn('pose section', result['mediapipe']['reason'])

    def test_mediapipe_failure_keeps_sam_and_records_the_child_error(self):
        with tempfile.TemporaryDirectory() as tmp:
            ws = Workspace(tmp)
            pts = bundle(ws, with_body=True)
            def fail(items):
                raise subprocess.CalledProcessError(3, 'python', stderr=b'Could not load libGLES')
            result = run(ws, pts, mediapipe_runner=fail)
            report = json.loads(ws.path(result['report']).read_bytes())
            self.assertEqual(report['tracks']['a']['sources'], {'sam3d_body': 2})
            self.assertEqual(report['mediapipe']['attempted_frames'], 1)
            self.assertIn('libGLES', report['mediapipe']['reason'])
            self.assertEqual(report['frames']['a']['2'], {'status':'mediapipe_failed','sam3d_body':'torso_outside_mask'})

    def test_project_cache_reuses_verified_reports_in_independent_rounds(self):
        from spatial_harness.previs.pose_report_cache import _key, project_cache
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp)/'project'
            project.mkdir()
            (project/'project.json').write_text('{}')
            one, two = [Workspace(project/'jobs'/name/'branch') for name in ('one','two')]
            pts = bundle(one, True)
            bundle(two, True)
            with patch('spatial_harness.reconstruction.gpu_perception.load_config',return_value={}), \
                 patch('spatial_harness.previs.pose_report_cache.original_video_path') as original:
                first = run(one, pts, stop_index=3)
                self.assertFalse(first['cache_hit'])
                self.assertFalse(two.path(first['report']).exists())
                with patch('spatial_harness.previs.video_actor_poses.measure', side_effect=AssertionError('cache miss')):
                    second = run(two, pts, stop_index=3)
                self.assertTrue(second['cache_hit'])
                original.assert_called_once_with(two, 'clip')
                report = two.path(second['report'])
                self.assertNotEqual(report.stat().st_ino, one.path(first['report']).stat().st_ino)
                self.assertEqual(report.read_bytes(), one.path(first['report']).read_bytes())
                self.assertEqual(report.stem, 'poses-'+hashlib.sha256(report.read_bytes()).hexdigest())
                self.assertFalse(report.stat().st_mode & (stat.S_IWUSR | stat.S_IWGRP | stat.S_IWOTH))
                self.assertEqual(set(second['routes_sha256']), set([second['routes_report'],*second['routes_reports']]))
                for path, checksum in second['routes_sha256'].items():
                    self.assertEqual(hashlib.sha256(two.path(path).read_bytes()).hexdigest(), checksum)
                archive = project_cache(one)/(first['cache_key']+'.zip')
                archive.chmod(0o600)
                archive.write_bytes(b'corrupt')
                self.assertFalse(run(two, pts, stop_index=3)['cache_hit'])
                self.assertFalse(run(two, pts, stop_index=3, cut_indices=[1])['cache_hit'])
            def key(tracks=('a',), end=3, cfg=None):
                return _key(two,tracks,0,end,[],cfg,None)[0]
            old = key()
            self.assertNotEqual(old, key(tracks=('b',)))
            self.assertNotEqual(old, key(end=2))
            with patch('spatial_harness.previs.pose_report_cache.CODE', ('video_actor_poses',)):
                self.assertNotEqual(old, key())
            self.assertNotEqual(old,key(cfg={'python':__file__,'model':__file__}))
            mask_path = two.path('evidence/reconstruction/0.png')
            pixels = mask_path.read_bytes()
            Image.new('L', (20, 12), 255).save(mask_path)
            self.assertNotEqual(key(), old)
            mask_path.write_bytes(pixels)
            two.path('evidence/reconstruction/body/a.json').write_text('{"frames":[]}')
            self.assertNotEqual(key(),old)


if __name__ == '__main__':
    unittest.main()
