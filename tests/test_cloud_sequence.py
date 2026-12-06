import json
import tempfile
import unittest
from pathlib import Path

from spatial_harness.reconstruction import cloud_sequence


def frame(root, i, t, cloud=True):
    (root / 'maps').mkdir(exist_ok=True)
    (root / 'high-confidence').mkdir(exist_ok=True)
    maps = {}
    if cloud:
        path = f'high-confidence/{i:06d}.ply'
        (root / path).write_bytes(b'ply')
        maps['high_confidence'] = {'cloud': path}
    (root / f'maps/{i:06d}.json').write_text(json.dumps(maps))
    return {'index': i, 'time_seconds': t, 'evidence_maps': f'maps/{i:06d}.json', 'calibration': {'width': 4}}


class CloudSequenceTest(unittest.TestCase):
    def test_video_frames_become_a_timeline(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            m = {'frames': [frame(root, 0, 0.0), frame(root, 1, 0.5, cloud=False), frame(root, 2, 1.0)]}
            self.assertEqual(cloud_sequence.write(root, m), 'evidence/reconstruction/cloud-sequence.json')
            seq = json.loads((root / 'cloud-sequence.json').read_text())
            self.assertEqual(seq['schema'], 'spatial-cloud-sequence-v1')
            self.assertEqual([f['clip_time_seconds'] for f in seq['frames']], [0.0, 1.0])   # frame without a cloud skipped
            self.assertEqual(seq['frames'][1]['path'], 'evidence/reconstruction/high-confidence/000002.ply')
            self.assertEqual(seq['frames'][0]['calibration'], {'width': 4})

    def test_older_imports_join_background_and_objects(self):
        from spatial_harness.reconstruction.geometry import write_ply
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            frames = []
            for i in range(2):
                f = frame(root, i, i * .5, cloud=False)
                f['residual'] = f'residual/{i:06d}.ply'
                write_ply(root / f['residual'], [[0, 0, i]] * 3, [[9, 9, 9]] * 3)
                write_ply(root / f'objects/p0-o0/{i:06d}.ply', [[1, 1, i]] * 2, [[200, 0, 0]] * 2)
                frames.append(f)
            objects = [{'id': 'p0-o0', 'frames': [{'frame_index': i, 'path': f'objects/p0-o0/{i:06d}.ply'} for i in range(2)]}]
            cloud_sequence.write(root, {'frames': frames, 'objects': objects})
            rows = json.loads((root / 'cloud-sequence.json').read_text())['frames']
            self.assertEqual(rows[1]['path'], 'evidence/reconstruction/frame-clouds/000001.ply')
            joined = cloud_sequence.read_ply(root / 'frame-clouds/000001.ply')
            self.assertEqual(len(joined), 5)
            self.assertEqual(sorted({tuple(p) for p in joined['xyz'].tolist()}), [(0, 0, 1), (1, 1, 1)])

    def test_one_moment_has_no_timeline(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            self.assertIsNone(cloud_sequence.write(root, {'frames': [frame(root, 0, 0.0)]}))
            self.assertFalse((root / 'cloud-sequence.json').exists())

    def test_long_clips_fit_the_viewer(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            m = {'frames': [frame(root, i, i / 10) for i in range(600)]}
            cloud_sequence.write(root, m)
            rows = json.loads((root / 'cloud-sequence.json').read_text())['frames']
            self.assertEqual(len(rows), cloud_sequence.MAX_FRAMES)
            self.assertEqual((rows[0]['index'], rows[-1]['index']), (0, 599))


if __name__ == '__main__':
    unittest.main()
