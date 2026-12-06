import io
import os
import re
import shutil
import struct
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from PIL import Image
from starlette.testclient import TestClient
from spatial_harness.app.film_export import parse_shots, parse_sound, split
from spatial_harness.app.workbench import create_app


def ffmpeg():
    if os.getenv('FFMPEG_BIN') or shutil.which('ffmpeg'):
        return os.getenv('FFMPEG_BIN') or shutil.which('ffmpeg')
    try:
        import imageio_ffmpeg
        return imageio_ffmpeg.get_ffmpeg_exe()
    except ImportError:
        return None


def jpeg(shade, size=(1280, 720)):
    out = io.BytesIO()
    Image.new('RGB', size, (shade, shade, shade)).save(out, 'JPEG')
    return out.getvalue()


def batch(*frames):
    return b''.join(struct.pack('>I', len(f)) + f for f in frames)


class FilmTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.env = patch.dict(os.environ, {'SPATIAL_EXPORT_ROOT': self.temp.name + '/exports', **({'FFMPEG_BIN': ffmpeg()} if ffmpeg() else {})})
        self.env.start()
        self.client = TestClient(create_app(Path(self.temp.name)))
        self.client.__enter__()
        self.headers = {'x-workbench-token': self.client.get('/api/bootstrap').json()['token']}
        project = self.client.post('/api/studio/projects', headers=self.headers, json={'title': 'test'}).json()
        self.url = f"/api/projects/{project['id']}/film"

    def tearDown(self):
        self.client.__exit__(None, None, None)
        self.env.stop()
        self.temp.cleanup()

    def begin(self, **change):
        return self.client.post(self.url, headers=self.headers, json={'width': 1280, 'height': 720, 'fps': 24, 'frames': 30, **change})

    def send(self, sid, start, *frames):
        return self.client.post(f'{self.url}/{sid}/frames?start={start}', headers=self.headers, content=batch(*frames))

    def test_settings_frames_and_guard(self):
        for bad in ({'width': 1000}, {'fps': 60}, {'frames': 0}, {'frames': 99999}, {'frames': True}, {'fps': '24'}):
            self.assertEqual(self.begin(**bad).status_code, 400)
        self.assertEqual(self.client.post(self.url, json={}).status_code, 403)
        sid = self.begin(frames=2).json()['id']
        self.assertEqual(self.send(sid, 0, jpeg(1, (640, 360))).status_code, 400)
        self.assertEqual(self.send(sid, 0, b'not a picture').status_code, 400)
        self.assertEqual(self.send(sid, 1, jpeg(1), jpeg(2)).status_code, 400)
        self.assertEqual(self.send(sid, '-1', jpeg(1)).status_code, 400)
        self.assertEqual(self.send(sid, 0, jpeg(1)).json(), {'received': 1})
        self.assertIn('1', self.client.post(f'{self.url}/{sid}/finish', headers=self.headers, json={}).json()['error'])
        self.assertEqual(self.client.delete(f'{self.url}/{sid}', headers=self.headers).status_code, 200)
        self.assertEqual(self.send(sid, 1, jpeg(1)).status_code, 400)
        self.assertEqual(list(Path(self.temp.name, 'exports').iterdir()), [])

    def test_a_new_export_replaces_an_abandoned_one(self):
        first = self.begin().json()['id']
        self.begin()
        self.assertEqual(self.send(first, 0, jpeg(1)).status_code, 400)

    def test_batches_and_shot_lists(self):
        self.assertEqual(split(batch(b'aaaa', b'bbbbb')), [b'aaaa', b'bbbbb'])
        for bad in (b'\0\0', struct.pack('>I', 99) + b'x', struct.pack('>I', 0)):
            with self.assertRaises(ValueError):
                split(bad)
        for bad in ([[0, 0]], [[5, 6]], [[-1, 2]], [['0', 1]], 'x', [[0, 1, 2]], [[0, True]]):
            with self.assertRaises(ValueError):
                parse_shots(bad, 10)

    @unittest.skipUnless(ffmpeg(), 'ffmpeg is not installed')
    def test_film_has_every_frame_and_shots_are_cut_exactly(self):
        signature = 'a' * 64
        sid = self.begin(play=signature).json()['id']
        shades = [40] * 12 + [200] * 18
        for start in range(0, 30, 10):
            self.assertEqual(self.send(sid, start, *[jpeg(s) for s in shades[start:start + 10]]).status_code, 200)
        out = self.client.post(f'{self.url}/{sid}/finish', headers=self.headers, json={'shots': [[0, 12], [12, 18]]}).json()
        self.assertEqual((out['frames'], len(out['shots'])), (30, 2))
        def inspect():
            return self.client.get(self.url+'-health', params={'play': signature}, headers=self.headers).json()['films']
        self.assertEqual(inspect(), [{'id': sid, 'frames': 30, 'seconds': 1.25, 'fps': 24}])
        values = {}
        for path in [out['film'], *out['shots']]:
            data = self.client.get(self.url.replace('/film', '/files/') + path).content
            file = Path(self.temp.name, 'x.mp4')
            file.write_bytes(data)
            raw = subprocess.run([ffmpeg(), '-v', 'error', '-i', str(file), '-vf', 'crop=2:2:640:360', '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-'], capture_output=True, check=True).stdout
            values[path] = list(raw[::12])
        with patch('spatial_harness.app.film_export.measured_video', side_effect=ValueError('bad track')):
            self.assertEqual(inspect()[0]['frames'], 0)
        film, first, second = (values[p] for p in [out['film'], *out['shots']])
        self.assertEqual((len(film), len(first), len(second)), (30, 12, 18))
        self.assertTrue(all(abs(v - 40) < 8 for v in first) and all(abs(v - 200) < 8 for v in second), (first[:2], second[:2]))
        self.assertEqual(list(Path(self.temp.name, 'exports').iterdir()), [])


    @unittest.skipUnless(ffmpeg(), 'ffmpeg is not installed')
    def test_the_sound_of_the_original_is_cut_with_the_shots(self):
        pid = self.url.split('/')[3]
        video = Path(self.temp.name, pid, 'evidence/videos/a.mp4')
        video.parent.mkdir(parents=True, exist_ok=True)
        # one second of silence, then a tone; two seconds in all
        subprocess.run([ffmpeg(), '-v', 'error', '-f', 'lavfi', '-i', 'color=black:s=64x64:d=2', '-f', 'lavfi', '-i', "aevalsrc='if(gte(t,1),0.5*sin(2*PI*440*t),0)':d=2:s=48000", '-shortest', str(video)], check=True)
        loud = lambda file, a, b: float(re.findall(r'mean_volume: (-?[\d.]+|-inf)', subprocess.run([ffmpeg(), '-ss', str(a), '-t', str(b - a), '-i', str(file), '-af', 'volumedetect', '-vn', '-f', 'null', '-'], capture_output=True).stderr.decode())[0])
        with patch('spatial_harness.app.film_export.source_video', return_value='evidence/videos/a.mp4'):
            self.assertEqual(self.client.get(self.url + '-sound', headers=self.headers).json(), {'sound': True})

            def export(origin, frames=72):
                sid = self.begin(frames=frames).json()['id']
                for start in range(0, frames, 12):
                    self.send(sid, start, *[jpeg(90)] * min(12, frames - start))
                return self.client.post(f'{self.url}/{sid}/finish', headers=self.headers, json={'shots': [[0, 24], [24, frames - 24]], 'sound': {'origin': origin}}).json()
            out, files = export(0), []
            self.assertTrue(out['sound'])
            for i, path in enumerate([out['film'], *out['shots']]):
                files.append(Path(self.temp.name, f'{i}.mp4'))
                files[-1].write_bytes(self.client.get(self.url.replace('/film', '/files/') + path).content)
            film, first, second = files
            self.assertLess(loud(film, .1, .9), -60)
            self.assertGreater(loud(film, 1.1, 1.9), -20)
            self.assertLess(loud(film, 2.1, 2.9), -60)  # the film is longer than the sound
            self.assertLess(loud(first, 0, .9), -60)
            self.assertGreater(loud(second, .05, .9), -20)
            late = export(.5)
            film.write_bytes(self.client.get(self.url.replace('/film', '/files/') + late['film']).content)
            self.assertGreater(loud(film, .6, 1.4), -20)
            self.assertLess(loud(film, 0, .4), -60)
            over = export(9, 30)
            self.assertIn('film', over)  # no sound there, but a film
        self.assertEqual(self.client.get(self.url + '-sound', headers=self.headers).json(), {'sound': False})
        for bad in ({}, {'origin': -1}, {'origin': '0'}, {'origin': True}, {'origin': 0, 'path': '/etc'}, 'x'):
            with self.assertRaises(ValueError):
                parse_sound(bad)


if __name__ == '__main__':
    unittest.main()
