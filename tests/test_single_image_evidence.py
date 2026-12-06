import json
from pathlib import Path
import tempfile
import unittest

import numpy as np
from PIL import Image

from spatial_harness.core import Workspace
from spatial_harness.reconstruction.single_image import prepare, pack, sha, write_json
from spatial_harness.reconstruction.geometry import unproject
from spatial_harness.reconstruction.bundle import import_bundle, summary
from spatial_harness.reconstruction.scene_evidence import prepare as inspect_evidence


class SingleImageEvidenceTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        Image.new('RGB', (8, 6), (50, 100, 150)).save(self.root / 'photo.png')
        image = prepare(self.root / 'photo.png', self.root / 'input')
        metric = self.root / 'metric'
        folder = metric / '000000'
        folder.mkdir(parents=True)
        k = np.array([[4., 0, 3.5], [0, 4., 2.5], [0, 0, 1.]])
        depth = np.full((6, 8), 3., dtype='float32')
        valid = np.ones((6, 8), dtype=bool)
        valid[0, 0] = False
        points = unproject(depth, k, np.eye(4)).astype('float32')
        normal = np.zeros_like(points)
        normal[..., 2] = -1
        arrays = dict(depth_m=depth, valid=valid, points_camera_m=points,
                      normals_camera=normal, normal_valid=valid)
        files = {}
        for name, array in arrays.items():
            path = folder / (name + '.npy')
            np.save(path, array, allow_pickle=False)
            files[name] = {'path': path.name, 'sha256': sha(path)}
        self.metric = {'model': 'MoGe-3', 'status': 'exported_requires_metric_validation',
                       'checkpoint_sha256': 'test-fixture-not-model', 'frames': [
                           {'directory': '000000', 'image_sha256': sha(image), 'image_size': [8, 6],
                            'files': files, 'intrinsics_pixel_centres': k.tolist(),
                            'normal_source': 'model_prediction'}]}
        write_json(metric / 'metric-depth.json', self.metric)
        sam = self.root / 'sam'
        sam.mkdir()
        mask = np.zeros((6, 8), dtype='uint8')
        mask[1:4, 2:6] = 255
        Image.fromarray(mask).save(sam / 'mask.png')
        self.sam = {'status': 'complete', 'image_sha256': sha(image), 'image_size': [8, 6],
                    'checkpoint_sha256': 'test-fixture-not-model', 'objects': [
                        {'id': 'proposal', 'label': 'box', 'score': .8, 'mask': 'mask.png',
                         'mask_sha256': sha(sam / 'mask.png')}]}
        write_json(sam / 'segmentation.json', self.sam)

    def build(self):
        return pack(self.root / 'input', self.root / 'metric/metric-depth.json',
                    self.root / 'sam/segmentation.json', self.root / 'bundle')

    def test_package_import_agent_and_source_camera_reprojection(self):
        archive = self.build()
        ws = Workspace(self.root / 'workspace')
        manifest = import_bundle(ws, archive.read_bytes())
        brief = summary(ws)
        self.assertEqual(brief['camera_pose_status'], 'canonical_input_camera_not_estimated_world_pose')
        self.assertFalse(manifest['geometry_verified'])
        c = manifest['frames'][0]['calibration']
        from spatial_harness.reconstruction.motion import read_points
        points = read_points(ws.path('evidence/reconstruction/object-000.ply'))
        camera = points @ np.asarray(c['world_to_camera'])[:3, :3].T
        pixels = camera @ np.asarray(self.metric['frames'][0]['intrinsics_pixel_centres']).T
        pixels = pixels[:, :2] / pixels[:, 2:]
        y, x = np.mgrid[1:4, 2:6]
        np.testing.assert_allclose(pixels, np.stack([x, y], -1).reshape(-1, 2), atol=1e-5)
        evidence = inspect_evidence(ws)
        self.assertEqual(evidence['source_kind'], 'single_image')
        self.assertEqual(evidence['time_basis'], 'single_image_not_temporal')
        self.assertEqual(evidence['evidence_maps'][0]['metadata'], 'evidence/reconstruction/maps.json')
        maps = json.loads((self.root / 'bundle/maps.json').read_text())
        codes = np.asarray(Image.open(self.root / 'bundle/depth.png'))
        self.assertEqual(codes[0, 0], 0)
        np.testing.assert_allclose(codes[1:] * maps['depth_metres_per_code'], 3, atol=maps['depth_max_quantization_error_m'])
        self.assertEqual(maps['normal_source'], 'model_prediction')
        self.assertIsNone(maps['confidence'])
        with self.assertRaises(FileExistsError):
            self.build()

    def test_rejects_same_dimensions_but_different_source_image(self):
        self.sam['image_sha256'] = 'wrong'
        write_json(self.root / 'sam/segmentation.json', self.sam)
        with self.assertRaisesRegex(ValueError, 'hash/grid'):
            self.build()
        self.assertFalse((self.root / 'bundle').exists())

    def test_rejects_mask_resizing_and_file_tampering(self):
        Image.new('L', (4, 3), 255).save(self.root / 'sam/mask.png')
        with self.assertRaisesRegex(ValueError, 'changed'):
            self.build()
        self.sam['objects'][0]['mask_sha256'] = sha(self.root / 'sam/mask.png')
        write_json(self.root / 'sam/segmentation.json', self.sam)
        with self.assertRaisesRegex(ValueError, 'grid'):
            self.build()

    def test_wrong_camera_is_rejected_instead_of_fitting_cloud(self):
        self.metric['frames'][0]['intrinsics_pixel_centres'][0][2] += 1
        write_json(self.root / 'metric/metric-depth.json', self.metric)
        with self.assertRaisesRegex(ValueError, 'project'):
            self.build()

    def test_no_mask_detection_keeps_background_and_unknown_status(self):
        self.sam['objects'] = []
        write_json(self.root / 'sam/segmentation.json', self.sam)
        archive = self.build()
        ws = Workspace(self.root / 'workspace')
        import_bundle(ws, archive.read_bytes())
        evidence = inspect_evidence(ws)
        self.assertFalse(evidence['segmentation_available'])
        self.assertEqual(evidence['background_frames'][0]['point_count'], 47)

    def test_exif_orientation_is_applied_once_without_resizing(self):
        original = Image.new('RGB', (12, 8))
        exif = original.getexif()
        exif[274] = 6
        original.save(self.root / 'rotated.jpg', exif=exif)
        path = prepare(self.root / 'rotated.jpg', self.root / 'oriented')
        with Image.open(path) as im:
            self.assertEqual(im.size, (8, 12))
            self.assertIsNone(im.getexif().get(274))
        record = json.loads((path.parent / 'input.json').read_text())
        self.assertEqual(record['encoded_size'], [12, 8])
        self.assertEqual(record['exif_orientation_applied'], 6)

    def test_web_import_preserves_png_and_exposes_single_image_camera_status(self):
        from starlette.testclient import TestClient
        from spatial_harness.app.workbench import create_app
        archive = self.build()
        with TestClient(create_app(self.root / 'web-workspace')) as client:
            headers = {'x-workbench-token': client.get('/api/bootstrap').json()['token']}
            project = client.post('/api/projects', content=b'glTF-empty',
                                  headers={**headers, 'x-filename': 'empty.glb'}).json()
            response = client.post('/api/projects/' + project['id'] + '/reconstruction',
                                   content=archive.read_bytes(), headers=headers)
            self.assertEqual(response.status_code, 201, response.text)
            ref = response.json()['references'][0]
            self.assertTrue(ref['path'].endswith('.png'))
            self.assertEqual(ref['name'], '单图空间证据')
            data = client.get('/api/projects/' + project['id'] + '/files/' + ref['path'])
            self.assertEqual(data.content, (self.root / 'input/image.png').read_bytes())
            self.assertIn('image/png', data.headers['content-type'])


if __name__ == '__main__':
    unittest.main()
