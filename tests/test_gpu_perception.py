"""GPU enhancement on import. No CUDA here: model outputs are synthetic, everything around them is real
(MoGe export contract, single-image pack, normal alignment, bundle import, server flow, fallbacks)."""
import io
import json
from pathlib import Path
import tempfile
import time
import unittest
from urllib.parse import quote
import zipfile

import numpy as np
from PIL import Image
from starlette.testclient import TestClient

from spatial_harness.app.workbench import create_app
from spatial_harness.core import Workspace
from spatial_harness.reconstruction.gpu_perception import GpuPerception, detect
from spatial_harness.reconstruction import moge_export, single_image
from spatial_harness.reconstruction.bundle import import_bundle
from spatial_harness.reconstruction.evidence_maps import encode_maps
from spatial_harness.reconstruction.geometry import unproject, write_ply
from spatial_harness.reconstruction.normals import attach
from spatial_harness.reconstruction.worker import video_hash, view_images
import test_workbench


def fake_moge(path, normal=(0., 0., -1.), depth_value=3.):
    """A MoGe result for this image: flat surface, focal = width/2, centred principal point."""
    with Image.open(path) as im:
        w, h = im.size
    k = np.array([[w / 2, 0, (w - 1) / 2], [0, w / 2, (h - 1) / 2], [0, 0, 1.]])
    depth = np.full((h, w), depth_value, dtype='float32')
    return {'points': unproject(depth, k, np.eye(4)).astype('float32'), 'depth': depth,
            'mask': np.ones((h, w), bool),
            'intrinsics': [[k[0, 0] / w, 0, (k[0, 2] + .5) / w], [0, k[1, 1] / h, (k[1, 2] + .5) / h], [0, 0, 1]],
            'normal': np.broadcast_to(np.asarray(normal, dtype='float32'), (h, w, 3)).copy()}


def fake_sam(image, prompts, output):
    output = Path(output)
    output.mkdir(parents=True)
    with Image.open(image) as im:
        w, h = im.size
    mask = np.zeros((h, w), 'uint8')
    mask[h // 4:h // 2, w // 4:w // 2] = 255
    Image.fromarray(mask).save(output / 'm.png')
    single_image.write_json(output / 'segmentation.json', {
        'status': 'complete', 'model': 'SAM3 image', 'image_sha256': single_image.sha(image), 'image_size': [w, h],
        'checkpoint_sha256': 'fixture', 'prompts': prompts,
        'objects': [{'id': 'p0-o0', 'label': prompts[0], 'score': .9, 'mask': 'm.png', 'mask_sha256': single_image.sha(output / 'm.png')}]})


def rot_y(deg):
    a = np.radians(deg)
    return np.array([[np.cos(a), 0, np.sin(a)], [0, 1, 0], [-np.sin(a), 0, np.cos(a)]])


def fake_vggt_bundle(out, count=2, size=(16, 12)):
    """What the worker writes: frames, PNG maps, residual clouds and a manifest; then the ZIP."""
    w, h = size
    (out / 'frames').mkdir(parents=True)
    manifest = {'schema': 'spatial-perception-v1', 'research_only': True, 'source_kind': 'multi_view_images',
                'time_basis': 'view_order_not_time', 'coordinates': 'glTF via diag(1,-1,-1)', 'units': 'unknown',
                'models': {'geometry': 'VGGT-Omega', 'segmentation': 'SAM 3'}, 'frames': [], 'objects': []}
    for i in range(count):
        Image.new('RGB', (w, h), (40 * i + 20, 90, 140)).save(out / f'frames/{i:06d}.jpg', quality=95)
        depth = np.full((h, w), 1.5, dtype='float32')
        maps = encode_maps(out, i, depth, np.ones((h, w), bool), units='shared units', scale_status='unknown')
        (out / f'maps/{i:06d}.json').write_text(json.dumps(maps))
        write_ply(out / f'residual/{i:06d}.ply', np.zeros((4, 3)), np.zeros((4, 3)))
        e = np.eye(4)
        e[:3, :3] = rot_y(90 * i)
        manifest['frames'].append({'index': i, 'time_seconds': float(i), 'image': f'frames/{i:06d}.jpg',
                                   'residual': f'residual/{i:06d}.ply', 'evidence_maps': f'maps/{i:06d}.json',
                                   'calibration': {'width': w, 'height': h, 'fx': 8., 'fy': 8., 'cx': 7.5, 'cy': 5.5,
                                                   'world_to_camera': e.tolist()}})
    write_ply(out / 'scene.ply', np.zeros((4, 3)), np.zeros((4, 3)))
    manifest['preview_cloud'] = 'scene.ply'
    import hashlib
    manifest['artifacts'] = {str(p.relative_to(out)): hashlib.sha256(p.read_bytes()).hexdigest() for p in out.rglob('*') if p.is_file()}
    (out / 'manifest.json').write_text(json.dumps(manifest))
    with zipfile.ZipFile(out.with_suffix('.zip'), 'x') as z:
        for p in out.rglob('*'):
            if p.is_file():
                z.write(p, p.relative_to(out))
    return out.with_suffix('.zip')


def in_process_runner(normal=(0., 0., -1.)):
    """Stands in for the GPU subprocesses: same arguments, synthetic model output."""
    def run(cmd):
        module, args = cmd[2], [str(a) for a in cmd[3:]]
        def opt(name, many=False):
            i = args.index(name)
            if not many:
                return args[i + 1]
            out = []
            for a in args[i + 1:]:
                if a.startswith('--'):
                    break
                out.append(a)
            return out
        if module.endswith('moge_export'):
            moge_export.export(opt('--images', True), opt('--checkpoint'), opt('--output'),
                               model=object(), run=lambda p: fake_moge(p, normal))
        elif module.endswith('single_image'):
            fake_sam(opt('--image'), opt('--prompts', True), opt('--output'))
        elif module.endswith('worker'):
            src = Path(args[0])
            fake_vggt_bundle(Path(args[1]), count=len(view_images(src)) if src.is_dir() else 3)
        else:
            raise AssertionError(module)
    return run


class DetectTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(); self.addCleanup(self.temp.cleanup)
        root = Path(self.temp.name)
        for name in ('python', 'sam3.pt', 'moge', 'vggt.pt'):
            (root / name).write_text('x')
        self.config = {'python': str(root / 'python'), 'checkpoints': {
            'sam3': str(root / 'sam3.pt'), 'moge': str(root / 'moge'), 'vggt_omega': str(root / 'vggt.pt')}}

    def test_no_config_or_no_cuda_is_unavailable(self):
        self.assertEqual(detect(None, gpus=[])['state'], 'unavailable')
        self.assertEqual(detect(self.config, cuda_ok=lambda p: False)['state'], 'unavailable')

    def test_vggt_needs_explicit_research_use(self):
        caps = detect(self.config, cuda_ok=lambda p: True)['capabilities']
        self.assertFalse(caps['image']); self.assertFalse(caps['multiview']); self.assertFalse(caps['video'])
        caps = detect({**self.config, 'vggt_research_use': True}, cuda_ok=lambda p: True)['capabilities']
        self.assertTrue(caps['image']); self.assertTrue(caps['multiview'])

    def test_photos_need_vggt_omega_and_sam3_and_there_are_no_normals(self):
        config = {**self.config, 'vggt_research_use': True, 'checkpoints': {k: v for k, v in self.config['checkpoints'].items() if k != 'moge'}}
        caps = detect(config, cuda_ok=lambda p: True)['capabilities']
        self.assertTrue(caps['image']); self.assertTrue(caps['multiview']); self.assertFalse(caps['normals'])
        no_sam = {**config, 'checkpoints': {'vggt_omega': config['checkpoints']['vggt_omega']}}
        self.assertFalse(detect(no_sam, cuda_ok=lambda p: True)['capabilities']['image'])

class TargetChoiceTests(unittest.TestCase):
    """What SAM 3 finds: chosen by the signed-in agent, else defaults for any scene."""
    def test_interrupted_video_uses_only_a_finished_archive_and_keeps_step_choices(self):
        import zipfile
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            run = root/'work/perception/previous'
            run.mkdir(parents=True)
            (run/'frame-selection.json').write_text('{}')
            (run/'video-request.json').write_text(json.dumps({'steps':['vggt','sam'],'video_id':'v','geometry':'da3'}))
            (run/'bundle.zip').write_bytes(b'incomplete')
            self.assertIsNone(GpuPerception.interrupted_video(root))
            with zipfile.ZipFile(run/'bundle.zip','w') as archive:
                archive.writestr('manifest.json','{}')
            status = GpuPerception.interrupted_video(root)
            self.assertEqual(status['options'],{'steps':['vggt','sam'],'video_id':'v','geometry':'da3'})
            self.assertTrue(status['recoverable'])

    def test_video_planner_sees_only_the_selected_clip_in_time_order(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            refs = []
            for i in reversed(range(10)):
                for vid in ('one', 'two'):
                    name = f'{vid}-{i}.jpg'
                    (root / name).touch()
                    refs.append({'path':name, 'source_video':{'id':vid, 'time_seconds':i}})
            gpu = GpuPerception({})
            seen = []
            def planner(images, kind):
                seen.extend(p.name for p in images)
                return {'prompts':['person', 'bicycle']}
            gpu._choose_targets('p', {'videos':[{'id':'two'}], 'references':refs}, root, 'video', root, planner)
            self.assertEqual(len(seen), 8)
            self.assertEqual(seen, sorted(seen))
            self.assertEqual((seen[0], seen[-1]), ('two-0.jpg', 'two-9.jpg'))
            self.assertTrue(all(s.startswith('two-') for s in seen))
            self.assertEqual(gpu._prompts(), ['person', 'bicycle'])

    def test_reply_parsing(self):
        from spatial_harness.reconstruction.segment_targets import parse, DEFAULT
        prompts, why = parse('Sure: {"targets":[{"prompt":"Person","why":"leans on the fence"},{"prompt":"brown sheep"},{"prompt":"person"},'
                             '{"prompt":"<script>"},{"prompt":"wooden fence"}]} done')
        self.assertEqual(prompts, ['person', 'brown sheep', 'wooden fence']); self.assertEqual(why['person'], 'leans on the fence')
        with self.assertRaises(ValueError): parse('no json here')
        with self.assertRaises(ValueError): parse('{"targets":[{"prompt":"!!"}]}')
        self.assertNotIn('sofa', DEFAULT); self.assertIn('animal', DEFAULT)


class StepChoiceTests(unittest.TestCase):
    """The import dialog lets the user turn GPU steps off; each kind still needs its core model."""
    def setUp(self):
        self.gpu = GpuPerception(config={}, cuda_ok=lambda p: False, gpus=[])
        self.gpu.snapshot = lambda: {'state': 'ready', 'capabilities': {'image': True, 'multiview': True, 'video': True}}
        self.started = []
        self.gpu._run = lambda *args: self.started.append(args)

    def test_required_step_off_skips_quietly(self):
        for project, steps in [({'references': [{}]}, ['sam']), ({'references': [{}, {}]}, ['moge', 'sam']),
                               ({'videos': [{}]}, []), ({'videos': [{}]}, ['moge'])]:
            run = self.gpu.start('p', project, '.', None, steps)
            self.assertEqual(run['state'], 'skipped')
            self.assertTrue(run['quiet'])
        self.assertEqual(self.started, [])

    def test_chosen_steps_reach_the_run(self):
        self.gpu.start('p', {'videos': [{}]}, '.', None, ['vggt', 'moge'])
        for _ in range(100):
            if self.started:
                break
            time.sleep(.01)
        self.assertEqual(self.started[0][5], frozenset({'vggt'}))   # steps; the planner follows
        self.gpu.steps = frozenset({'vggt'})
        self.assertFalse(self.gpu._wants('sam'))
        self.gpu.steps = None
        self.assertTrue(self.gpu._wants('sam'))


class PipelineTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(); self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)

    def test_moge_export_feeds_single_image_pack(self):
        Image.new('RGB', (10, 8), (90, 90, 90)).save(self.root / 'photo.png')
        image = single_image.prepare(self.root / 'photo.png', self.root / 'input')
        metric = moge_export.export([image], 'ckpt', self.root / 'metric', model=object(), run=fake_moge)
        fake_sam(image, ['table'], self.root / 'sam')
        archive = single_image.pack(self.root / 'input', metric, self.root / 'sam/segmentation.json', self.root / 'bundle')
        m = import_bundle(Workspace(self.root / 'ws'), archive.read_bytes())
        self.assertEqual(m['source_kind'], 'single_image')
        maps = json.loads((self.root / 'ws/evidence/reconstruction/maps.json').read_text())
        self.assertEqual(maps['normal_coordinates'], 'OpenCV camera')

    def test_moge_rejects_resized_output(self):
        Image.new('RGB', (10, 8)).save(self.root / 'a.png')
        bad = lambda p: fake_moge(self.root / 'b.png')
        Image.new('RGB', (12, 8)).save(self.root / 'b.png')
        with self.assertRaises(ValueError):
            moge_export.export([self.root / 'a.png'], 'c', self.root / 'm', model=object(), run=bad)

    def test_normals_join_shared_world_and_bundle_imports(self):
        out = self.root / 'bundle'
        fake_vggt_bundle(out)
        # A wall facing the camera in every frame: camera normal (0,0,-1).
        metric = moge_export.export(sorted((out / 'frames').glob('*.jpg')), 'c', self.root / 'metric',
                                    model=object(), run=lambda p: fake_moge(p, depth_value=3.))
        archive = attach(out, metric)
        ws = Workspace(self.root / 'ws')
        m = import_bundle(ws, archive.read_bytes())
        self.assertEqual(m['normals_status'], '2/2 frames')
        self.assertAlmostEqual(m['metric_scale_hint']['metres_per_unit'], 2.0, places=2)  # 3 m / 1.5 units
        rec = ws.path('evidence/reconstruction')
        for frame, expected in zip(m['frames'], [(0, 0, -1), (1, 0, 0)]):
            maps = json.loads((rec / frame['evidence_maps']).read_text())
            n = np.asarray(Image.open(rec / maps['normal']), dtype=float)[0, 0] / 127.5 - 1
            world = np.asarray(maps['normal_world_rotation']) @ (n / np.linalg.norm(n))
            np.testing.assert_allclose(world, expected, atol=.02)

    def test_normals_refuse_frames_that_are_not_the_bundle_images(self):
        out = self.root / 'bundle'
        fake_vggt_bundle(out)
        Image.new('RGB', (16, 12), (1, 2, 3)).save(self.root / 'other.jpg')
        metric = moge_export.export([self.root / 'other.jpg'], 'c', self.root / 'metric', model=object(), run=fake_moge)
        with self.assertRaises(ValueError):
            attach(out, metric)

    def test_multiview_folder_is_ordered_and_hashed(self):
        views = self.root / 'views'; views.mkdir()
        for i in (2, 0, 1):
            Image.new('RGB', (4, 4), (i, i, i)).save(views / f'{i:03d}.png')
        self.assertEqual([p.name for p in view_images(views)], ['000.png', '001.png', '002.png'])
        self.assertEqual(len(video_hash(views)), 64)


class DenseSamplingTests(unittest.TestCase):
    def test_short_clip_keeps_every_frame(self):
        from spatial_harness.reconstruction.frame_timeline import dense_fps, select_indices
        pts = [i / 30 for i in range(30)]
        self.assertEqual(len(select_indices(pts, target_fps=dense_fps(pts, 30))), 30)

    def test_long_clip_is_as_dense_as_600_frames_allow_and_spans_it(self):
        from spatial_harness.reconstruction.frame_timeline import dense_fps, select_indices
        pts = [i / 30 for i in range(30 * 60)]  # one minute at 30 fps
        chosen = select_indices(pts, target_fps=dense_fps(pts, 30))
        self.assertTrue(540 <= len(chosen) <= 600, len(chosen))
        self.assertEqual((chosen[0], chosen[-1]), (0, len(pts) - 1))

    def test_cap_is_respected(self):
        from spatial_harness.reconstruction.frame_timeline import dense_fps
        pts = [i / 30 for i in range(30 * 10)]
        self.assertLessEqual(dense_fps(pts, 1.0), 1.0)


PNG = io.BytesIO(); Image.new('RGB', (24, 16), (120, 110, 100)).save(PNG, 'PNG'); PNG = PNG.getvalue()


class ServerFlowTests(unittest.TestCase):
    def make(self, gpu):
        self.temp = tempfile.TemporaryDirectory(); self.addCleanup(self.temp.cleanup)
        app = create_app(Path(self.temp.name), allow_execution=True, runner=test_workbench.fake_runner, gpu_perception=gpu)
        self.c = TestClient(app).__enter__(); self.addCleanup(self.c.__exit__, None, None, None)
        self.h = {'x-workbench-token': self.c.get('/api/bootstrap').json()['token']}
        p = self.c.post('/api/projects', content=b'glTF-empty', headers={**self.h, 'x-filename': 'image-start.glb', 'x-title': quote('图片')}).json()
        self.base = '/api/projects/' + p['id']

    def add_photo(self, n=1):
        for i in range(n):
            self.c.post(self.base + '/references', content=PNG, headers={**self.h, 'x-filename': f'p{i}.png'})

    def wait(self):
        for _ in range(100):
            run = self.c.get(self.base + '/perception', headers=self.h).json()
            if run['state'] not in ('queued', 'running'):
                return run
            time.sleep(.05)
        self.fail('GPU run did not finish')

    def gpu(self, runner, **extra):
        holder = tempfile.TemporaryDirectory(); self.addCleanup(holder.cleanup)
        root = Path(holder.name)
        for name in ('python', 'sam3.pt', 'moge', 'vggt.pt'):
            (root / name).write_text('x')
        config = {'python': str(root / 'python'), 'vggt_research_use': True, 'checkpoints': {
            'sam3': str(root / 'sam3.pt'), 'moge': str(root / 'moge'), 'vggt_omega': str(root / 'vggt.pt')}, **extra}
        return GpuPerception(config, cuda_ok=lambda p: True, runner=runner)

    def test_without_gpu_import_skips_quietly(self):
        self.make(GpuPerception({}, cuda_ok=lambda p: False))
        self.add_photo()
        run = self.c.post(self.base + '/perception', headers=self.h).json()
        self.assertEqual(run['state'], 'skipped'); self.assertTrue(run['quiet'])
        self.assertIsNone(self.c.get(self.base).json()['project'].get('cloud'))
        self.assertNotIn('prior', self.c.get(self.base).json()['project'])  # no GPU: no badge

    def test_an_agent_choice_becomes_the_sam_prompts_and_is_saved(self):
        calls = []
        base = in_process_runner()
        def record(cmd):
            calls.append([str(c) for c in cmd]); base(cmd)
        gpu = self.gpu(record)
        self.make(gpu)
        self.add_photo()
        project = self.c.get(self.base).json()['project']
        root = Path(self.temp.name) / project['id']
        seen = []
        def planner(images, kind):
            seen.append((len(images), kind)); return {'agent': 'test', 'model': 'm', 'prompts': ['person', 'sheep', 'wooden fence'], 'why': {}}
        gpu.start(project['id'], project, root, lambda raw: None, None, planner)
        for _ in range(200):
            if gpu.run_status(project['id']).get('state') not in ('queued', 'running'):
                break
            time.sleep(.02)
        worker = next(c for c in calls if c[2].endswith('worker'))
        self.assertEqual(worker[worker.index('--prompts') + 1:worker.index('--prompts') + 4], ['person', 'sheep', 'wooden fence'])
        self.assertEqual(seen, [(1, 'image')])
        choice = json.loads(next((root / 'work/perception').glob('*/segmentation-choice.json')).read_text())
        self.assertEqual(choice['used'], ['person', 'sheep', 'wooden fence']); self.assertEqual(choice['agent'], 'test')

    def test_single_photo_goes_through_vggt_omega_and_sam3(self):
        calls = []
        base = in_process_runner()
        def record(cmd):
            calls.append(cmd[2]); base(cmd)
        self.make(self.gpu(record))
        self.add_photo()
        self.assertEqual(self.c.post(self.base + '/perception', headers=self.h).status_code, 202)
        run = self.wait()
        self.assertEqual(run['state'], 'done', run)
        self.assertEqual(run['kind'], 'image'); self.assertEqual(run['message'], '已加入 VGGT-Ω 深度和相机、SAM 3 分割')
        self.assertTrue(all(c.endswith('worker') for c in calls), calls)   # no MoGe
        project = self.c.get(self.base).json()['project']
        self.assertEqual(project['cloud'], 'evidence/reconstruction/scene.ply')
        # A second start is refused quietly: evidence is immutable once imported.
        self.assertEqual(self.c.post(self.base + '/perception', headers=self.h).json()['state'], 'skipped')

    def test_several_photos_get_vggt_bundle(self):
        self.make(self.gpu(in_process_runner()))
        self.add_photo(3)
        self.c.post(self.base + '/perception', headers=self.h)
        run = self.wait()
        self.assertEqual(run['state'], 'done', run)
        self.assertEqual(run['kind'], 'multiview')
        brief = json.loads((Path(self.temp.name) / self.base.rsplit('/', 1)[1] / 'evidence/brief.json').read_text())
        self.assertEqual(brief['source_kind'], 'multi_view_images')
        self.assertNotIn('normals', brief.get('perception_models', {}))
        prior = self.c.get(self.base).json()['project']['prior']
        self.assertEqual(prior['sources'], ['VGGT-Ω 相机与点云（3 帧）', 'SAM 3 物体分割'])

        def broken(cmd):
            raise RuntimeError('CUDA out of memory')
        self.make(self.gpu(broken))
        self.add_photo()
        self.c.post(self.base + '/perception', headers=self.h)
        run = self.wait()
        self.assertEqual(run['state'], 'failed')
        self.assertIn('CUDA out of memory', run['message'])

    def test_model_failure_falls_back_without_touching_project(self):
        def broken(cmd):
            raise RuntimeError('CUDA out of memory')
        self.make(self.gpu(broken))
        self.add_photo()
        self.c.post(self.base + '/perception', headers=self.h)
        run = self.wait()
        self.assertEqual(run['state'], 'failed')
        self.assertIn('CUDA out of memory', run['message'])
        self.assertIsNone(self.c.get(self.base).json()['project'].get('cloud'))

    def test_legacy_moge_step_is_accepted_without_running_it(self):
        base = in_process_runner()
        calls = []
        def record(cmd):
            calls.append(cmd[2])
            base(cmd)
        self.make(self.gpu(record))
        self.add_photo(2)
        response = self.c.post(self.base + '/perception', headers=self.h, json={'steps': ['vggt', 'sam', 'moge']})
        self.assertEqual(response.status_code, 202)
        run = self.wait()
        self.assertEqual(run['state'], 'done', run)
        self.assertEqual(run['steps'], ['sam', 'vggt'])
        self.assertEqual(calls, ['spatial_harness.reconstruction.worker'])
        self.assertTrue(self.c.get(self.base).json()['project'].get('cloud'))

    def test_video_uses_dense_real_frame_selection(self):
        from unittest import mock
        from spatial_harness import gpu_perception
        from spatial_harness.reconstruction import frame_timeline
        calls = []
        base = in_process_runner()
        def record(cmd):
            calls.append([str(c) for c in cmd]); base(cmd)
        pts = [i / 30 for i in range(30 * 40)]  # 40 s at 30 fps: more than 600 frames, so it is spread over the clip
        with mock.patch.object(gpu_perception.shutil, 'which', return_value='/usr/bin/ffmpeg'), \
             mock.patch.object(frame_timeline, 'probe', return_value=pts):
            self.make(self.gpu(record))
            video = b'\x00\x00\x00\x18ftypmp42' + b'\x00' * 64
            self.c.post(self.base + '/videos', content=video, headers={**self.h, 'x-filename': 'clip.mp4'})
            self.add_photo(8)  # the browser's own keyframes are still added; the video decides the kind
            self.c.post(self.base + '/perception', headers=self.h)
            run = self.wait()
        self.assertEqual(run['state'], 'done', run)
        self.assertEqual(run['kind'], 'video')
        self.assertIn('覆盖全片', run['message'])
        worker = next(c for c in calls if c[2].endswith('worker'))
        self.assertNotIn('--frames', worker)
        plan = json.loads(Path(worker[worker.index('--frame-selection') + 1]).read_text())
        self.assertTrue(len(plan['frames']) <= 600)
        self.assertEqual(plan['frames'][-1]['source_frame_index'], len(pts) - 1)
        self.assertEqual(plan['selection'], 'nearest_original_pts_with_window_endpoints')

    def test_status_route_and_token(self):
        self.make(self.gpu(in_process_runner()))
        self.assertEqual(self.c.post(self.base + '/perception').status_code, 403)
        for _ in range(50):
            status = self.c.get('/api/gpu', headers=self.h).json()
            if status['state'] != 'checking':
                break
            time.sleep(.02)
        self.assertEqual(status['state'], 'ready')


if __name__ == '__main__':
    unittest.main()


def da3_folder(root, name):
    folder = Path(root) / name
    folder.mkdir()
    (folder / 'config.json').write_text('{}')
    (folder / 'model.safetensors').write_text('x')
    return str(folder)


class GeometryChoiceTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(); self.addCleanup(self.temp.cleanup)
        root = Path(self.temp.name)
        for name in ('python', 'sam3.pt', 'vggt.pt'):
            (root / name).write_text('x')
        self.base = {'python': str(root / 'python'), 'vggt_research_use': True,
                     'checkpoints': {'sam3': str(root / 'sam3.pt'), 'vggt_omega': str(root / 'vggt.pt')}}
        self.root = root

    def test_licences_follow_the_da3_checkpoint(self):
        from spatial_harness.reconstruction.geometry_models import da3_name, licence
        self.assertEqual(licence('da3', '/w/DA3-BASE'), {'name': 'Apache-2.0', 'commercial': True, 'model': 'DA3-BASE'})
        self.assertFalse(licence('da3', 'depth-anything/DA3-LARGE-1.1')['commercial'])
        self.assertFalse(licence('da3', '/w/some-model')['commercial'])   # unknown counts as non-commercial
        self.assertEqual(da3_name('/hub/models--depth-anything--DA3-GIANT-1.1/snapshots/abc'), 'DA3-GIANT-1.1')
        self.assertFalse(licence('vggt_omega', '/w/vggt.pt')['commercial'])

    def test_vggt_stays_default_and_da3_is_listed(self):
        config = {**self.base, 'checkpoints': {**self.base['checkpoints'], 'da3': da3_folder(self.root, 'DA3-BASE')}}
        info = detect(config, cuda_ok=lambda p: True)
        self.assertEqual(info['default_geometry'], 'vggt_omega')
        self.assertEqual([(m['id'], m['commercial'], m['available']) for m in info['geometry_models']],
                         [('vggt_omega', False, True), ('da3', True, True)])
        self.assertEqual(detect({**config, 'geometry_model': 'da3'}, cuda_ok=lambda p: True)['default_geometry'], 'da3')

    def test_noncommercial_da3_needs_its_own_confirmation(self):
        config = {**self.base, 'vggt_research_use': False,
                  'checkpoints': {**self.base['checkpoints'], 'da3': da3_folder(self.root, 'DA3-LARGE-1.1')}}
        info = detect(config, cuda_ok=lambda p: True)
        self.assertIsNone(info['default_geometry'])
        self.assertFalse(info['capabilities']['image'])
        info = detect({**config, 'da3_research_use': True}, cuda_ok=lambda p: True)
        self.assertEqual(info['default_geometry'], 'da3')
        self.assertTrue(info['capabilities']['image'])

    def test_chosen_da3_reaches_the_worker(self):
        calls = []
        base = in_process_runner()
        def record(cmd):
            calls.append([str(c) for c in cmd]); base(cmd)
        config = {**self.base, 'checkpoints': {**self.base['checkpoints'], 'da3': da3_folder(self.root, 'DA3-BASE')},
                  'geometry_paths': {'da3': ['/code/da3/src']}}
        gpu = GpuPerception(config, cuda_ok=lambda p: True, runner=record)
        for _ in range(100):
            if gpu.snapshot()['state'] != 'checking':
                break
            time.sleep(.02)
        project_root = self.root / 'project'
        (project_root / 'references').mkdir(parents=True)
        (project_root / 'references/p.png').write_bytes(PNG)
        project = {'references': [{'path': 'references/p.png'}]}
        with self.assertRaisesRegex(ValueError, '几何模型'):
            gpu.start('p1', project, project_root, lambda raw: None, geometry='nope')
        gpu.start('p1', project, project_root, lambda raw: None, geometry='da3')
        for _ in range(200):
            if gpu.run_status('p1').get('state') not in ('queued', 'running'):
                break
            time.sleep(.02)
        self.assertEqual(gpu.run_status('p1')['state'], 'done', gpu.run_status('p1'))
        self.assertIn('Depth Anything 3', gpu.run_status('p1')['message'])
        worker = next(c for c in calls if c[2].endswith('worker'))
        self.assertEqual(worker[worker.index('--geometry') + 1], 'da3')
        self.assertTrue(worker[worker.index('--geometry-checkpoint') + 1].endswith('DA3-BASE'))
        self.assertEqual(worker[worker.index('--geometry-path') + 1], '/code/da3/src')
        self.assertNotIn('--research-use', worker)   # Apache-2.0 weights
        second = self.root / 'project2'
        (second / 'references').mkdir(parents=True)
        (second / 'references/p.png').write_bytes(PNG)
        gpu.start('p2', project, second, lambda raw: None)
        for _ in range(200):
            if gpu.run_status('p2').get('state') not in ('queued', 'running'):
                break
            time.sleep(.02)
        worker = [c for c in calls if c[2].endswith('worker')][-1]
        self.assertEqual(worker[worker.index('--geometry') + 1], 'vggt_omega')
        self.assertIn('--research-use', worker)


class BodyStepTests(unittest.TestCase):
    def test_body_capability_and_choice(self):
        from spatial_harness.reconstruction.gpu_perception import body_ready
        with tempfile.TemporaryDirectory() as t:
            root = Path(t)
            for name in ('python', 'sam3.pt', 'vggt.pt', 'body-python', 'code', 'model.ckpt', 'mhr.pt'):
                (root / name).write_text('x')
            body = {k: str(root / v) for k, v in (('python', 'body-python'), ('code', 'code'), ('checkpoint', 'model.ckpt'), ('mhr', 'mhr.pt'))}
            config = {'python': str(root / 'python'), 'vggt_research_use': True,
                      'checkpoints': {'sam3': str(root / 'sam3.pt'), 'vggt_omega': str(root / 'vggt.pt')}}
            self.assertFalse(detect(config, cuda_ok=lambda p: True)['capabilities']['body'])
            self.assertTrue(detect({**config, 'sam3d_body': body}, cuda_ok=lambda p: True)['capabilities']['body'])
            self.assertFalse(body_ready({'sam3d_body': {**body, 'mhr': str(root / 'missing.pt')}}))
            calls = []
            gpu = GpuPerception({**config, 'sam3d_body': body}, cuda_ok=lambda p: True, runner=lambda c: calls.append(c), gpus=[])
            out = root / 'bundle'; out.mkdir()
            (out / 'manifest.json').write_text(json.dumps({'objects': [{'id': 'p0-o0', 'label': 'person'}]}))
            gpu.steps = frozenset({'vggt', 'sam'})          # The user cleared the Body facing option.
            gpu._body(out)
            self.assertEqual(calls, [])
            gpu.steps = frozenset({'vggt', 'sam', 'body'})
            gpu._body(out)
            self.assertTrue(calls and calls[0][2].endswith('body_pass'))


class ConfigPathTests(unittest.TestCase):
    def test_home_and_variables_in_paths_are_expanded(self):
        import os, json, tempfile
        from spatial_harness.reconstruction.gpu_perception import load_config
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, 'c.json')
            open(p, 'w').write(json.dumps({'python': '~/env/bin/python', 'checkpoints': {'sam3': '$POOH_TEST_DIR/sam3.pt'},
                                           'geometry_paths': {'da3': ['~/da3/src']}, 'vggt_research_use': False}))
            os.environ['POOH_TEST_DIR'] = '/models'
            try:
                c = load_config(p)
            finally:
                os.environ.pop('POOH_TEST_DIR')
        self.assertEqual(c['python'], os.path.expanduser('~/env/bin/python'))
        self.assertEqual(c['checkpoints']['sam3'], '/models/sam3.pt')
        self.assertEqual(c['geometry_paths']['da3'], [os.path.expanduser('~/da3/src')])
        self.assertIs(c['vggt_research_use'], False)
