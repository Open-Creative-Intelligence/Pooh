import contextlib
import hashlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import io
import json
import os
from pathlib import Path
import struct
import subprocess
import tempfile
import threading
import unittest
from unittest.mock import patch

from scripts import platform_run as runner


class Clock:
    def __init__(self):
        self.waits = []

    def monotonic(self):
        return sum(self.waits)

    def sleep(self, seconds):
        self.waits.append(seconds)


class Site(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def respond(self, data, status=200):
        raw = json.dumps(data).encode()  # Match even escaped Chinese busy messages.
        self.send_response(status)
        self.send_header('Content-Length', str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def do_GET(self):
        s = self.server
        s.calls.append(('GET', self.path))
        if self.path == '/api/bootstrap':
            return self.respond({'token': s.token})
        if self.path == '/api/codex/connection':
            return self.respond({'busy': False})
        if self.path.endswith('/perception'):
            if s.drop_gpu:
                s.drop_gpu -= 1
                s.token = 'replacement'
                return  # Close the HTTP connection before replying.
            if self.headers['x-workbench-token'] != s.token:
                return self.respond({'error': 'expired'}, 403)
            self.make_bundle()
            return self.respond({'state': s.gpu, 'message': '测试 GPU 证据'})
        if self.path == s.path:
            if s.job and s.drop_job:
                s.drop_job -= 1
                return
            return self.respond({'project': {'version': 'v1', 'references': [{'id': 'reference'}]},
                                 'feedback': [s.feedback] if s.feedback else [],
                                 'jobs': [s.job] if s.job else []})
        self.respond({}, 404)

    def make_bundle(self):
        s = self.server
        bundle = s.project / 'work/perception/analysis/bundle'
        bundle.mkdir(parents=True, exist_ok=True)
        manifest = {'source_video_sha256': hashlib.sha256(s.upload).hexdigest(), 'objects': [
            {'label': 'person', 'id': 'a', 'frames': [{'frame_index': 0}, {'frame_index': 1}]},
            {'label': 'person', 'id': 'b', 'frames': [{'frame_index': 1}]}],
            'segmentation_targets': {'planning_status': 'ok', 'targets': [
                {'sam_prompt': 'person'}, {'sam_prompt': 'box'}]}}
        if s.missing == 'targets':
            del manifest['segmentation_targets']
        (bundle / 'manifest.json').write_text(json.dumps(manifest))
        if s.missing != 'body':
            body = bundle / 'body'
            body.mkdir(exist_ok=True)
            (body / 'manifest.json').write_text('{"tracks":{"a":"body/a.json"}}')
            (body / 'a.json').write_text('{}')

    def do_POST(self):
        s = self.server
        raw = self.rfile.read(int(self.headers['Content-Length']))
        endpoint = self.path.rsplit('/', 1)[1]
        s.calls.append(('POST', self.path))
        if endpoint in s.busy:
            if not s.stays_busy:
                s.busy.remove(endpoint)
            return self.respond({'error': 'Codex 正在修改场景，请等待'}, 400)
        if endpoint == 'projects':
            s.count += 1
            s.project = s.root / str(s.count)
            s.project.mkdir()
            s.path = '/api/projects/' + s.project.name
            s.job = None
            s.feedback = None
            return self.respond({'id': s.project.name}, 201)
        if endpoint == 'videos':
            s.upload = raw
            return self.respond({'id': 'video'}, 201)
        data = json.loads(raw)
        if endpoint == 'perception':
            s.options = data
            return self.respond({'state': 'queued'})
        if endpoint == 'feedback':
            s.feedback = {**data, 'id': 'fb'}
            if s.change_feedback:
                s.feedback['instruction'] += '!'
            if s.drop_feedback:
                return
            return self.respond(s.feedback, 201)
        if endpoint == 'jobs':
            s.job_request = data
            candidate = 'jobs/job/branch/work/scene.glb'
            path = s.project / candidate
            path.parent.mkdir(parents=True)
            actors = [{'name': 'Ada', 'extras': {'pooh_actor': True, 'pooh_representation': 'full',
                                                'pooh_follow_frames': 17}},
                      {'name': 'Bea', 'extras': {'pooh_actor': True}}, {'name': 'box'}]
            chunk = json.dumps({'nodes': actors}).encode()
            chunk += b' ' * (-len(chunk) % 4)
            path.write_bytes(struct.pack('<4sIII4s', b'glTF', 2, 20 + len(chunk), len(chunk), b'JSON') + chunk)
            s.job = dict(id='job', feedback_id='fb', candidate=candidate, status=s.terminal,
                         events=[{'stage': 'tool_start', 'tool': 'scene_index'},
                                 {'stage': 'tool_error', 'tool': 'scene_index'}],
                         usage=dict(input_tokens=21, output_tokens=4), elapsed_seconds=32,
                         sanity={'count': 3, 'by_type': {'overlap': 2, 'floating': 1},
                                 'issues': [{'type': 'overlap'}, {'type': 'overlap'}]})
            if s.drop_submit:
                return
            return self.respond({'id': 'job', 'status': 'queued'}, 202)
        self.respond({}, 404)


class PlatformRunTest(unittest.TestCase):
    def setUp(self):
        temp = self.enterContext(tempfile.TemporaryDirectory())
        self.root = Path(temp)
        self.video = self.root / 'walk.mp4'
        self.video.write_bytes(b'offline fixture')
        self.out = self.root / 'out'
        s = self.site = ThreadingHTTPServer(('127.0.0.1', 0), Site)
        s.root = self.root
        s.count, s.token, s.gpu, s.terminal = 0, 'initial', 'done', 'review'
        s.missing, s.drop_job, s.drop_gpu, s.drop_submit = None, 0, 0, False
        s.change_feedback, s.drop_feedback = False, False
        s.calls, s.busy, s.stays_busy = [], set(), False
        thread = threading.Thread(target=s.serve_forever, kwargs={'poll_interval': .01})
        thread.start()
        self.addCleanup(thread.join)
        self.addCleanup(s.server_close)
        self.addCleanup(s.shutdown)
        self.clock = self.enterContext(patch.object(runner, 'time', Clock()))
        self.enterContext(patch.dict(os.environ, POOH_PLATFORM_URL=f'http://127.0.0.1:{s.server_port}',
                                    SPATIAL_NEW_PROJECT_STORAGE=temp))
        self.stdout = self.enterContext(contextlib.redirect_stdout(io.StringIO()))
        self.enterContext(contextlib.redirect_stderr(io.StringIO()))

    def invoke(self, *extra):
        return runner.main([str(self.video), '--title', '走路', '--out', str(self.out), *extra])

    def record(self):
        return json.loads((self.out / 'run-record.json').read_bytes())

    def posted(self):
        return [path.rsplit('/', 1)[1] for method, path in self.site.calls if method == 'POST']

    def test_complete_record_and_exact_page_request(self):
        self.assertEqual(self.invoke(), 0)
        r = self.record()
        self.assertEqual(self.posted(), ['projects', 'videos', 'perception', 'feedback', 'jobs'])
        self.assertEqual(self.site.options, {'steps': ['vggt', 'sam', 'body'], 'geometry': 'vggt_omega',
                                            'codex_model': 'gpt-6.2-astra', 'codex_effort': 'high'})
        self.assertEqual((r['status'], r['project_id'], r['feedback_id']), ('done', '1', 'fb'))
        self.assertEqual(r['video_sha256'], hashlib.sha256(self.video.read_bytes()).hexdigest())
        gpu = r['perception']
        self.assertEqual((gpu['directory'], gpu['status'], gpu['body_track_count']), ('analysis', 'done', 1))
        self.assertEqual([(t['sam_prompt'], t['frame_count']) for t in gpu['segmentation_targets']],
                         [('person', 2), ('box', 0)])
        content = Path(r['request']['path']).read_bytes()
        self.assertEqual(content, self.site.feedback['instruction'].encode())
        self.assertEqual(hashlib.sha256(content).hexdigest(), r['request']['sha256'])
        # Byte-for-byte baseline of the original import-window reference for this GPU message.
        self.assertEqual(r['request']['sha256'], '211521e79bbb4558f306f75ae2786707f68313ec1730c232ad30cf996f29b693')
        self.assertEqual(self.site.feedback['request'], '用视频生成动态白模（4D）')
        self.assertEqual(self.site.feedback['reference_ids'], ['reference'])
        self.assertEqual((r['job']['id'], r['job']['status'], r['job']['total_tokens'],
                          r['job']['elapsed_seconds']), ('job', 'review', 25, 32))
        self.assertEqual((r['tool_calls'], r['tool_error_count']), (['scene_index'], 1))
        self.assertEqual(r['common_sense'], {'count': 3, 'by_type': {'overlap': 2, 'floating': 1}, 'unlisted_count': 0})
        self.assertEqual([(p['name'], p['pooh_representation'], p['pooh_follow_frames']) for p in r['people']],
                         [('Ada', 'full', 17), ('Bea', None, None)])
        self.assertEqual(self.invoke(), 1)
        self.assertEqual(self.site.count, 1)

    def test_static_and_selected_options(self):
        self.site.missing = 'body'
        self.assertEqual(self.invoke('--mode', 'static', '--steps', 'vggt,sam', '--geometry', 'da3',
                                     '--codex-model', 'model', '--codex-effort', 'medium'), 0)
        self.assertEqual(self.site.feedback['request'], '用视频关键帧生成白模')
        self.assertNotIn('这是整段 4D 任务', self.site.feedback['instruction'])
        for key in ('codex_model', 'codex_effort'):
            self.assertEqual(self.site.options[key], self.site.job_request[key])
        self.assertEqual(self.site.options['geometry'], 'da3')
        self.assertIsNone(self.record()['perception']['body_track_count'])

    def test_gpu_failures_stop_before_feedback(self):
        for state, missing in [('failed', None), ('skipped', None), ('done', 'body'), ('done', 'targets')]:
            with self.subTest(state=state, missing=missing):
                self.out = self.root / f'{state}-{missing}'
                self.site.gpu, self.site.missing = state, missing
                self.assertEqual(self.invoke(), 1)
                self.assertEqual(self.record()['stage'], 'perception_evidence' if missing else 'perception')
                self.assertNotIn('jobs', self.posted())
                self.assertNotIn('feedback', self.posted())

    def test_busy_retries_at_each_write(self):
        self.site.busy = {'perception', 'feedback', 'jobs'}
        self.assertEqual(self.invoke(), 0)
        self.assertEqual(self.clock.waits.count(60), 3)
        for endpoint in ('perception', 'feedback', 'jobs'):
            self.assertEqual(self.posted().count(endpoint), 2)

    def test_busy_stops_after_one_hour(self):
        self.site.busy, self.site.stays_busy = {'perception'}, True
        self.assertEqual(self.invoke(), 1)
        self.assertEqual(sum(self.clock.waits), 3600)
        self.assertNotIn('jobs', self.posted())

    def test_reconnect_refreshes_token_and_observes_same_job(self):
        self.site.drop_gpu = self.site.drop_job = 1
        self.assertEqual(self.invoke(), 0)
        self.assertEqual(self.clock.waits.count(60), 2)
        self.assertEqual(self.site.calls.count(('GET', '/api/bootstrap')), 2)
        self.assertEqual(self.posted().count('perception'), 1)
        self.assertEqual(self.posted().count('jobs'), 1)

    def test_interrupted_or_lost_submission_never_replayed(self):
        self.site.drop_submit, self.site.drop_job, self.site.terminal = True, 1, 'interrupted'
        self.assertEqual(self.invoke(), 1)
        self.assertIn(60, self.clock.waits)
        self.assertEqual(self.record()['status'], 'interrupted')
        self.assertEqual(self.record()['job']['status'], 'interrupted')
        self.assertEqual(self.posted().count('jobs'), 1)

    def test_feedback_acknowledgment(self):
        self.site.drop_feedback = True
        self.assertEqual(self.invoke(), 0)
        self.assertEqual(self.posted().count('feedback'), 1)
        self.site.change_feedback, self.site.drop_feedback = True, False
        self.out = self.root / 'another'
        self.assertEqual(self.invoke(), 1)
        self.assertEqual(self.record()['stage'], 'feedback')
        self.assertEqual(self.posted().count('jobs'), 1)

    def test_slurm_worker_contacts_the_successor_allocation(self):
        # Execute the actual HTTP worker against the fake site, substituting only
        # the two scheduler commands that would enter a real allocation.
        local_run = subprocess.run
        job_ids = iter(['101', '102'])
        commands = []

        def scheduler(argv, **kwargs):
            if argv[0] == 'squeue':
                return subprocess.CompletedProcess(argv, 0, next(job_ids) + '\n', '')
            commands.append(argv)
            return local_run(argv[argv.index('-n1') + 1:], **kwargs)

        api = runner.Platform(os.environ['POOH_PLATFORM_URL'], runner.Slurm())
        with patch.object(runner.subprocess, 'run', scheduler):
            api.bootstrap()
            self.assertFalse(api.call('/api/codex/connection')['busy'])
        self.assertEqual([c[1] for c in commands], ['--jobid=101', '--jobid=102'])

    def test_perception_lost_after_requeue(self):
        self.site.drop_gpu, self.site.gpu = 1, 'none'
        self.assertEqual(self.invoke(), 1)
        self.assertEqual(self.record()['status'], 'interrupted')
        self.assertNotIn('feedback', self.posted())

    def test_offline_timeout_preserves_job_id(self):
        self.site.drop_job = 100
        self.assertEqual(self.invoke(), 1)
        self.assertEqual(self.clock.waits.count(60), 20)
        self.assertEqual(self.record()['job']['id'], 'job')
        self.assertEqual(self.record()['stage'], 'wait_job')
        self.assertEqual(self.posted().count('jobs'), 1)

    def test_renderer_failure_and_cli_injection(self):
        for flag in ('--project-id', '--request', '--instruction'):
            with self.assertRaises(SystemExit):
                self.invoke(flag, 'override')
        self.assertEqual(self.site.calls, [])
        with patch.dict(os.environ, NODE_BIN='/missing/node'):
            self.assertEqual(self.invoke(), 1)
        self.assertEqual(self.record()['stage'], 'request')
        self.assertNotIn('feedback', self.posted())

    def test_batch_continues_and_rejects_extra_fields(self):
        batch = self.root / 'list.json'
        batch.write_text(json.dumps([{'video': 'walk.mp4', 'title': 'one', 'project_id': 'old'},
                                     {'video': 'absent.mp4', 'title': 'two'},
                                     {'video': 'walk.mp4', 'title': 'three'}]))
        self.assertEqual(runner.main(['--batch', str(batch), '--out', str(self.out)]), 1)
        records = [json.loads(p.read_bytes()) for p in sorted(self.out.glob('*/run-record.json'))]
        self.assertEqual([r['status'] for r in records], ['failed', 'failed', 'done'])
        self.assertEqual(records[2]['title'], 'three')
        self.assertEqual(self.site.count, 1)
        self.assertIn('Title\tStatus\tStage\tRecord', self.stdout.getvalue())
