import asyncio
import base64
import importlib.util
import io
import json
import os
import re
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch
from PIL import Image
from starlette.testclient import TestClient
from spatial_harness.agent import director_runtime, film_prompt
from spatial_harness.app.film_generate import aligned, backends, fitted, framed, info, parse, plan
from spatial_harness.app.workbench import create_app

ROOT = Path(__file__).resolve().parents[1]
H3 = {'id': 'h3', 'name': 'H3', 'command': ['x'], 'width': 960, 'height': 544, 'min_frames': 120, 'max_frames': 345, 'step': 17, 'offset': 5, 'notice': '', 'timeout_seconds': 60, 'prompt': 'facts', 'first_frame': False}


def words(n, cuts=()):
    """A description that passes: n words, with the cuts in place."""
    marks = ['Style. [Shot 1] Opens.'] + [f'[Shot {i + 2}] At {film_prompt.stamp(t)}, the shot cuts to a face.' for i, t in enumerate(cuts)]
    text = ' '.join(marks)
    return json.dumps({'summary': 'Two people talk.', 'detailed_description': text + ' cloth' * (n - len(text.split())), 'overall_soundscape': 'Wind.'})


def ffmpeg():
    try:
        import imageio_ffmpeg
        return os.getenv('FFMPEG_BIN') or imageio_ffmpeg.get_ffmpeg_exe()
    except ImportError:
        return os.getenv('FFMPEG_BIN')


def still():
    out = io.BytesIO()
    Image.new('RGB', (64, 36), (9, 99, 9)).save(out, 'JPEG')
    return 'data:image/jpeg;base64,' + base64.b64encode(out.getvalue()).decode()


def adapter(name='h3_ref2va'):
    spec = importlib.util.spec_from_file_location(name, ROOT / f'integrations/video-backends/{name}.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class PlanTests(unittest.TestCase):
    def test_lengths_the_model_takes(self):
        self.assertEqual([aligned(n, H3) for n in (1, 120, 124, 125, 292, 345)], [124, 124, 124, 141, 294, 345])

    def test_shots_share_clips_and_the_film_is_covered_once(self):
        self.assertEqual(plan(292, [0, 38, 82, 194, 224], H3), [(0, 292, 294)])
        for total, starts in ((700, [0, 200, 330, 400, 650]), (900, [0]), (24, [0]), (346, [0, 345]), (1440, list(range(0, 1440, 100)))):
            clips = plan(total, starts, H3)
            self.assertEqual([c[0] for c in clips], [sum(c[1] for c in clips[:i]) for i in range(len(clips))])
            self.assertEqual(sum(c[1] for c in clips), total)
            for first, n, padded in clips:
                self.assertTrue(n <= padded and 120 <= padded <= 345 and (padded - 5) % 17 == 0)
                if first and total != 900:
                    self.assertIn(first, starts)
        self.assertEqual(fitted(1280, 720, (960, 544)), (960, 540))
        self.assertEqual(fitted(720, 1280, (544, 960)), (540, 960))

    def test_backends_are_checked(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d, 'b.json')
            self.assertEqual(backends(None) if not os.getenv('POOH_VIDEO_BACKENDS') else {}, {})
            path.write_text((ROOT / 'integrations/video-backends/backends.example.json').read_text())
            self.assertIn('LICENSE', backends(path)['h3']['notice'])
            for change in ({'command': 'rm -rf x'}, {'command': []}, {'width': 959}, {'max_frames': 100}, {'id': '../x'}, {'shell': True}, {'min_frames': True}):
                path.write_text(json.dumps([{**H3, **change}]))
                with self.assertRaises(ValueError):
                    backends(path)

    def test_requests_are_checked(self):
        good = {'backend': 'h3', 'export': 'a' * 32, 'starts': [0, 10], 'shots': ['a', 'b'], 'references': [still()]}
        self.assertEqual(len(parse(good, {'h3': H3})[2]), 1)
        for change in ({'backend': 'x'}, {'export': '../../x'}, {'starts': [1, 10]}, {'starts': [0, 0]}, {'shots': ['a']}, {'seed': -1}, {'references': ['x']}, {'command': ['sh']}, {'sound': 1}, {'look': 'x' * 2001}):
            with self.assertRaises(ValueError):
                parse({**good, **change}, {'h3': H3})
        asked = {'h3': {**H3, 'notice': 'read the licence'}}
        with self.assertRaises(ValueError):
            parse(good, asked)
        parse({**good, 'confirmed': True}, asked)


class PromptTests(unittest.TestCase):
    def test_a_good_answer_passes_and_faults_are_named(self):
        self.assertEqual(film_prompt.read(words(420), [])[1], [])
        self.assertEqual(film_prompt.read('Sure ```json\n' + words(420, [1.6, 3.4]) + '\n```', [1.6, 3.4])[1], [])
        for reply, cuts in ((words(200), []), (words(600), []), ('no', []), ('{"summary":"x"}', []), (words(420), [2.0]), (words(420, [2.0]), [2.5]), (words(420, [2.0]), []),
                            (words(420).replace('cloth', '\u5e03', 1), []), (words(420).replace('cloth', '<Video 1>', 1), []), (words(420).replace('cloth', '00:02.5', 1), [])):
            self.assertTrue(film_prompt.read(reply, cuts)[1], reply[:60])
        self.assertEqual(film_prompt.stamp(61.6), '01:01.600')

    def test_bars_repeat_the_edge(self):
        self.assertIn('fillborders=left=0:right=0:top=6:bottom=6:mode=smear', framed((1280, 720), (1344, 768)))
        self.assertNotIn('fillborders', framed((1344, 768), (1344, 768)))


class AdapterTests(unittest.TestCase):
    JOB = {'schema': 'pooh.video-job.v1', 'fps': 24, 'width': 960, 'height': 544, 'seed': 1, 'scene': 'Two people talk at a gate.', 'look': '', 'references': ['reference-1.jpg', 'reference-2.jpg'],
           'clips': [{'guide': 'g.mp4', 'output': 'c.mp4', 'frames': 124, 'keep_frames': 60, 'shots': [{'start': 0.0, 'text': 'Wide.'}, {'start': 1.5, 'text': 'Close.'}]}]}

    def test_prompt_names_every_reference_shot_and_the_held_tail(self):
        text = adapter().prompt(self.JOB, self.JOB['clips'][0])
        for part in ('<Video 1>', '<Picture 1>', '<Picture 2>', 'Two people talk at a gate.', '[Shot 1] 0.00-1.50 s. Wide.', '[Shot 2] 1.50-2.50 s. Close.', 'From 2.50 s to 5.17 s', 'looks', 'non_diegetic_music'):
            self.assertIn(part, text)
        self.assertNotIn('<Picture 3>', text)

    def test_dry_run_writes_prompts_and_loads_nothing(self):
        with tempfile.TemporaryDirectory() as d:
            Path(d, 'job.json').write_text(json.dumps(self.JOB))
            env = {**os.environ, 'POOH_H3_MODEL': '/nowhere', 'POOH_H3_DRY_RUN': '1'}
            subprocess.run([sys.executable, str(ROOT / 'integrations/video-backends/h3_ref2va.py'), d], check=True, env=env)
            self.assertTrue(Path(d, 'prompt-01.txt').is_file() and not Path(d, 'c.mp4').exists())
            Path(d, 'job.json').write_text(json.dumps({**self.JOB, 'clips': [{**self.JOB['clips'][0], 'frames': 125}]}))
            self.assertNotEqual(subprocess.run([sys.executable, str(ROOT / 'integrations/video-backends/h3_ref2va.py'), d], env=env, capture_output=True).returncode, 0)


# Stands in for a model: hands back the guide, tinted, or misbehaves as told.
FAKE = '''
import json, os, subprocess, sys, time
folder, how = sys.argv[2], sys.argv[1]
job = json.load(open(folder + '/job.json'))
open(folder + '/env.txt', 'w').write('\\n'.join(os.environ))
json.dump({'value': .5, 'stage': 'half'}, open(folder + '/progress.json', 'w'))
if how == 'fail': sys.exit(3)
if how == 'sleep': time.sleep(60)
for c in job['clips']:
    n = c['frames'] if how == 'ok' else 5
    subprocess.run([os.environ['FFMPEG_BIN'], '-v', 'error', '-y', '-i', folder + '/' + c['guide'], '-vf', 'hue=s=0', '-frames:v', str(n), folder + '/' + c['output']], check=True)
'''


@unittest.skipUnless(ffmpeg(), 'ffmpeg is not installed')
class JobTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.dir = Path(self.temp.name)
        (self.dir / 'fake.py').write_text(FAKE)
        small = {'width': 320, 'height': 192, 'min_frames': 24, 'max_frames': 50, 'step': 4, 'offset': 2, 'timeout_seconds': 60}
        (self.dir / 'backends.json').write_text(json.dumps([{'id': how, 'command': [sys.executable, str(self.dir / 'fake.py'), how], **small} for how in ('ok', 'fail', 'short', 'sleep')]
                                                         + [{'id': 'six', 'command': [sys.executable, str(self.dir / 'fake.py'), 'ok'], **small, 'prompt': 'six-part', 'first_frame': True}]))
        self.env = patch.dict(os.environ, {'FFMPEG_BIN': ffmpeg(), 'POOH_VIDEO_BACKENDS': str(self.dir / 'backends.json'), 'SOME_API_KEY': 'secret'})
        self.env.start()
        self.bridge = type('Bridge', (), {'execution_lock': asyncio.Lock(), '__getattr__': lambda s, n: AsyncMock()})()
        self.open(allow_execution=True, codex_connection=self.bridge)
        self.export = 'e' * 32
        film = self.dir / 'root' / self.pid / 'evidence/previs-exports' / self.export / 'film.mp4'
        film.parent.mkdir(parents=True)
        subprocess.run([ffmpeg(), '-v', 'error', '-f', 'lavfi', '-i', 'testsrc=s=320x180:r=24:d=3', '-frames:v', '70', str(film)], check=True)

    def open(self, **options):
        (self.dir / 'root').mkdir(exist_ok=True)
        self.client = TestClient(create_app(self.dir / 'root', **options))
        self.client.__enter__()
        self.headers = {'x-workbench-token': self.client.get('/api/bootstrap').json()['token']}
        self.pid = self.client.post('/api/studio/projects', headers=self.headers, json={'title': 'test'}).json()['id']
        self.url = f'/api/projects/{self.pid}/generate'

    def tearDown(self):
        self.client.__exit__(None, None, None)
        self.env.stop()
        self.temp.cleanup()

    def start(self, backend, **more):
        return self.client.post(self.url, headers=self.headers, json={'backend': backend, 'export': self.export, 'starts': [0, 30], 'shots': ['one', 'two'], 'references': [still()], **more})

    def wait(self, jid):
        for _ in range(600):
            job = self.client.get(f'{self.url}/{jid}', headers=self.headers).json()
            if job['status'] not in ('queued', 'running'):
                return job
            time.sleep(.05)
        self.fail('job did not finish')

    def test_a_film_is_made_and_cut_back_to_its_own_length(self):
        self.assertEqual([b['id'] for b in self.client.get(self.url, headers=self.headers).json()['backends']], ['ok', 'fail', 'short', 'sleep', 'six'])
        self.assertEqual(self.client.post(self.url, json={}).status_code, 403)
        video = self.dir / 'root' / self.pid / 'evidence/videos/a.mp4'
        video.parent.mkdir(parents=True, exist_ok=True)
        subprocess.run([ffmpeg(), '-v', 'error', '-f', 'lavfi', '-i', 'color=s=64x64:d=2', '-f', 'lavfi', '-i', 'sine=d=2', '-shortest', str(video)], check=True)
        with patch('spatial_harness.app.film_generate.source_video', return_value='evidence/videos/a.mp4'):
            started = self.start('ok')
            self.assertEqual(started.status_code, 202, started.text)
            job = self.wait(started.json()['id'])
        self.assertEqual((job['status'], job['clips'], job['sound']), ('done', 2, True), job)
        folder = self.dir / 'root' / self.pid / 'evidence/generate' / job['id']
        self.assertEqual(info(folder / 'film.mp4'), (320, 180, 70))
        data = json.loads((folder / 'job.json').read_text())
        self.assertEqual([(c['frames'], c['keep_frames'], [s['text'] for s in c['shots']]) for c in data['clips']], [(30, 30, ['one']), (42, 40, ['two'])])
        self.assertEqual(info(folder / 'guide-02.mp4'), (320, 192, 42))
        self.assertEqual(data['references'], ['reference-1.jpg'])
        self.assertNotIn('SOME_API_KEY', (folder / 'env.txt').read_text())
        self.assertEqual(self.client.get(self.url.replace('/generate', '/files/') + job['film']).status_code, 200)

    def test_codex_writes_each_clip_is_corrected_once_and_the_first_frame_goes_along(self):
        calls = []

        async def codex(bridge, folder, request, on_event, **more):
            calls.append(more)
            return {'reply': words(50 if len(calls) == 1 else 420)}
        with patch.object(director_runtime, 'run', codex):
            job = self.wait(self.start('six', first=still(), look='dusk').json()['id'])
        self.assertEqual(job['status'], 'done', job)
        self.assertEqual(len(calls), 3)  # clip 1, its correction, clip 2
        self.assertIn('350 to 500', calls[1]['text'])
        self.assertIn('dusk', calls[0]['text'])
        self.assertEqual([p.name for p in calls[0]['sources']], ['reference-1.jpg', 'first-01.png'])
        self.assertEqual([p.name for p in calls[2]['sources']], ['reference-1.jpg'])
        folder = self.dir / 'root' / self.pid / 'evidence/generate' / job['id']
        data = json.loads((folder / 'job.json').read_text())
        self.assertEqual([c.get('first') for c in data['clips']], ['first-01.png', None])
        self.assertEqual(Image.open(folder / 'first-01.png').size, (320, 192))
        self.assertTrue(all(len(c['prompt']['detailed_description'].split()) == 420 for c in data['clips']))

        async def poor(bridge, folder, request, on_event, **more):
            return {'reply': 'no'}
        with patch.object(director_runtime, 'run', poor):
            job = self.wait(self.start('six').json()['id'])
        self.assertEqual(job['status'], 'failed')
        self.assertFalse((self.dir / 'root' / self.pid / 'evidence/generate' / job['id'] / 'backend.log').exists())
        self.assertEqual(self.start('ok', first='original').status_code, 400)
        self.assertEqual(self.start('six', first='/etc/passwd').status_code, 400)

    def test_failures_are_stated_and_a_run_can_be_stopped(self):
        for how, words in (('fail', 'backend.log'), ('short', '短')):
            job = self.wait(self.start(how).json()['id'])
            self.assertEqual(job['status'], 'failed')
            self.assertIn(words, job['message'])
        jid = self.start('sleep').json()['id']
        self.assertEqual(self.start('ok').status_code, 409)
        for _ in range(100):
            job = self.client.get(f'{self.url}/{jid}', headers=self.headers).json()
            if job.get('progress'):
                break
            time.sleep(.05)
        self.assertEqual((job['progress'], job['stage']), (.5, 'half'))
        self.assertEqual(self.client.delete(f'{self.url}/{jid}', headers=self.headers).json()['status'], 'cancelled')
        self.assertEqual(self.start('ok', export='f' * 32).status_code, 400)

    def test_nothing_is_offered_without_execution_or_configuration(self):
        self.client.__exit__(None, None, None)
        self.open(allow_execution=False)
        self.assertEqual(self.client.get(self.url, headers=self.headers).json()['backends'], [])
        self.assertEqual(self.start('ok').status_code, 403)


if __name__ == '__main__':
    unittest.main()
