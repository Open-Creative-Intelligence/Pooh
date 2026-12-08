#!/usr/bin/env python3
"""Validate a new video project through the workbench. See AGENTS.md for cluster usage."""
import argparse
import base64
from collections import Counter, defaultdict
from datetime import datetime
import getpass
import hashlib
import http.client
import io
import json
import os
from pathlib import Path
import shutil
import struct
import subprocess
import sys
import tempfile
import time
from urllib.error import HTTPError, URLError
from urllib.parse import quote
from urllib.request import Request, urlopen


HERE = Path(__file__).resolve().parent
LOCAL_URL = os.environ.get('POOH_PLATFORM_LOCAL_URL','http://127.0.0.1:8766')
# Slurm job name of the running workbench site (deploy/example/site.sbatch uses pooh-site).
SITE_JOB = os.environ.get('POOH_SITE_JOB', 'pooh-site')
PROJECTS = Path(os.environ.get('SPATIAL_NEW_PROJECT_STORAGE', 'runs/workbench'))
MINUTE = 60
POLL = 15
ACTIVE = {'queued', 'running', 'planning', 'editing'}


def exchange(url, headers, data):
    request = Request(url, data=data, headers=headers)
    try:
        response = urlopen(request, timeout=30 if data is None else 600)
    except HTTPError as exc:
        response = exc
    with response:
        return response.status, response.read()


def slurm_http():
    # Worker inside the site's private network namespace. Tokens and upload bytes
    # travel on stdin, never in Slurm command lines or the run record.
    url, headers, post = json.loads(sys.stdin.buffer.readline())
    status, body = exchange(url, headers, sys.stdin.buffer.read() if post else None)
    sys.stdout.buffer.write(str(status).encode() + b'\n' + body)


class Slurm:
    """Keep the driver outside the four-hour allocation and rediscover each successor."""

    def __call__(self, url, headers, data):
        try:
            return self.request(url, headers, data)
        except FileNotFoundError as error:
            raise RuntimeError('Slurm platform validation needs squeue and srun. '
                               'Set POOH_PLATFORM_URL for a directly reachable workbench.') from error

    def request(self, url, headers, data):
        query = subprocess.run(
            ['squeue', '-h', '-u', getpass.getuser(), '-n', SITE_JOB,
             '-t', 'RUNNING', '-o', '%i'], capture_output=True, text=True, timeout=15)
        ids = query.stdout.split()
        if query.returncode or len(ids) != 1:
            raise ConnectionError(f'waiting for the running {SITE_JOB} allocation')
        worker = 'import sys; sys.path.insert(0,sys.argv[1]); from platform_run import slurm_http; slurm_http()'
        packet = json.dumps([url, headers, data is not None]).encode() + b'\n' + (data or b'')
        reply = subprocess.run(
            ['srun', '--jobid=' + ids[0], '--overlap', '-N1', '-n1', sys.executable,
             '-c', worker, str(HERE)], input=packet, capture_output=True,
            timeout=60 if data is None else 630)
        if reply.returncode:
            raise ConnectionError('Slurm HTTP worker lost its connection to the platform')
        status, body = reply.stdout.split(b'\n', 1)
        return int(status), body


class Unconfirmed(RuntimeError):
    """The server may have received a write whose reply was lost."""


class Interrupted(RuntimeError):
    pass


class Platform:
    def __init__(self, url, transport=exchange):
        self.url = url.rstrip('/')
        self.transport = transport
        self.token = None

    def call(self, path, data=None, *, headers=None, busy_since=None):
        headers = dict(headers or {})
        if data is not None and not isinstance(data, bytes):
            headers['Content-Type'] = 'application/json'
            data = json.dumps(data, ensure_ascii=False).encode()
        offline = None
        refreshed = False
        while True:
            if self.token:
                headers['x-workbench-token'] = self.token
            try:
                status, raw = self.transport(self.url + path, headers, data)
                if status in (502, 503, 504):
                    raise ConnectionError(f'HTTP {status}')
            except (URLError, OSError, http.client.HTTPException, subprocess.TimeoutExpired) as exc:
                if data is not None:
                    raise Unconfirmed(f'{path}: submission unconfirmed after connection loss') from exc
                if offline is None:
                    offline = time.monotonic()
                wait_minute(offline, 20, f'{path}: platform unreachable')
                continue
            offline = None
            if status == 403 and path != '/api/bootstrap' and not refreshed:
                # The guard rejected this request before executing it. A successor
                # site has a new token even if polling never saw a network error.
                self.bootstrap()
                refreshed = True
                continue
            if status >= 400:
                message = raw.decode(errors='replace')
                try:
                    message = str(json.loads(message)['error'])
                except (ValueError, TypeError, KeyError):
                    pass
                if busy_since is not None and status in (400, 409, 423, 429) and any(
                        word in message for word in ('正在修改场景', '请先等待', '该场景已有任务正在运行')):
                    wait_minute(busy_since, 60, f'{path}: {message}')
                    continue
                raise RuntimeError(f'{path}: HTTP {status} {message[:400]}')
            return json.loads(raw)

    def bootstrap(self):
        self.token = self.call('/api/bootstrap')['token']


def wait_minute(start, minutes, reason):
    remaining = start + minutes * MINUTE - time.monotonic()
    if remaining <= 0:
        raise RuntimeError(f'{reason} (timed out after {minutes} minutes)')
    print(f'{reason}; waiting', flush=True)
    time.sleep(min(MINUTE, remaining))


def empty_scene():
    chunk = b'{"asset":{"version":"2.0"},"scenes":[{"nodes":[]}],"scene":0}'
    chunk += b' ' * (-len(chunk) % 4)
    return struct.pack('<4sIII4s', b'glTF', 2, 20 + len(chunk), len(chunk), b'JSON') + chunk


def screenshot():
    from PIL import Image
    buffer = io.BytesIO()
    Image.new('RGB', (960, 540), (58, 60, 66)).save(buffer, 'PNG')
    return 'data:image/png;base64,' + base64.b64encode(buffer.getvalue()).decode()


def page_request(mode, message):
    node = os.environ.get('NODE_BIN') or shutil.which('node')
    if not node:
        bundled = sorted((HERE.parent / 'runtime').glob('node-*/bin/node'))
        vscode = sorted((Path.home() / '.vscode-server/cli/servers').glob('*/server/node'))
        node = next((p for p in reversed(vscode + bundled) if os.access(p, os.X_OK)), None)
    if not node:
        raise ValueError('Node.js is required. Set NODE_BIN or put node on PATH.')
    result = subprocess.run([node, str(HERE / 'platform_request.js')],
                            input=json.dumps({'mode': mode, 'message': message}).encode(),
                            capture_output=True, timeout=30)
    if result.returncode:
        raise RuntimeError(result.stderr.decode(errors='replace').strip())
    return json.loads(result.stdout)


def read_json(path):
    return json.loads(path.read_bytes())


def perception_evidence(bundle, record):
    gpu = record['perception']
    manifest = read_json(bundle / 'manifest.json')
    if manifest['source_video_sha256'] != record['video_sha256']:
        raise ValueError('manifest belongs to a different video')
    targets = manifest['segmentation_targets']
    if isinstance(targets, dict):
        gpu['planning_status'] = targets.get('planning_status')
        targets = targets['targets']
    if not isinstance(targets, list) or not targets:
        raise ValueError('missing segmentation targets')
    frames = defaultdict(set)
    tracks_by_label = defaultdict(list)
    for track in manifest['objects']:
        observed = {frame['frame_index'] for frame in track['frames']}
        frames[track['label']].update(observed)
        tracks_by_label[track['label']].append({'id': track['id'], 'frame_count': len(observed)})
    gpu['segmentation_targets'] = [
        {**target, 'frame_count': len(frames[target['sam_prompt']]), 'tracks': tracks_by_label[target['sam_prompt']]}
        for target in targets]
    if gpu.get('planning_status') in ('failed', 'unavailable') and 'sam' in record['steps']:
        raise ValueError(f"segmentation planning {gpu['planning_status']}")
    if 'body' in record['steps'] or (bundle / 'body').is_dir():
        tracks = read_json(bundle / 'body/manifest.json')['tracks']
        if not isinstance(tracks, dict):
            raise ValueError('invalid body track manifest')
        for relative in tracks.values():
            if Path(relative).parent != Path('body') or not (bundle / relative).is_file():
                raise ValueError(f'missing body track {relative}')
        gpu['body_track_count'] = len(tracks)


def glb_people(path):
    with path.open('rb') as handle:
        magic, version, total, length, kind = struct.unpack('<4sIII4s', handle.read(20))
        if (magic, version, kind) != (b'glTF', 2, b'JSON') or total != path.stat().st_size or length > total - 20:
            raise ValueError(f'invalid GLB header: {path}')
        scene = json.loads(handle.read(length))
    people = []
    for node in scene.get('nodes', []):
        meta = node.get('extras', {})
        if meta.get('pooh_actor') or 'pooh_representation' in meta:
            people.append({'name': node.get('name'), 'asset_label': meta.get('asset_label'),
                           'pooh_representation': meta.get('pooh_representation'),
                           'pooh_follow_frames': meta.get('pooh_follow_frames'),
                           **{k:meta[k] for k in ('pooh_settle_frames','pooh_settle_airborne','pooh_settle_max_offset',
                              'pooh_settle_max_offset_ratio','pooh_settle_modes') if k in meta}})
    return people


def job_evidence(job, record):
    events = job['events']
    usage = job.get('usage') or {}
    inputs, outputs = usage.get('input_tokens'), usage.get('output_tokens')
    record['job'].update(status=job['status'], elapsed_seconds=job.get('elapsed_seconds'),
                         usage=usage, total_tokens=inputs + outputs if None not in (inputs, outputs) else None)
    record['tool_calls'] = [event['tool'] for event in events if event['stage'] == 'tool_start']
    record['tool_error_count'] = sum(event['stage'] == 'tool_error' for event in events)
    sanity = job.get('sanity') or {}
    if sanity.get('count') is not None:
        counts = sanity.get('by_type')
        if counts is None:  # Older sites return a count and at most twenty examples.
            counts = Counter(issue['type'] for issue in sanity['issues'])
        record['common_sense'] = {'count': sanity['count'], 'by_type': dict(counts),
                                  'unlisted_count': sanity['count'] - sum(counts.values())}


def wait_for_job(api, path, job, feedback_id, checkpoint):
    # With a lost POST reply only the job tied to this exact feedback can be ours.
    while True:
        jobs = api.call(path)['jobs']
        matches = [j for j in jobs if j['id'] == job['id']] if job['id'] else [
            j for j in jobs if j['feedback_id'] == feedback_id]
        if len(matches) != 1:
            raise Unconfirmed('cannot identify the submitted job in project history')
        current = matches[0]
        if (job['id'], job['status']) != (current['id'], current['status']):
            job.update(id=current['id'], status=current['status'])
            checkpoint()
        if current['status'] not in ACTIVE:
            return current
        time.sleep(POLL)


def workflow(api, root, record, out, checkpoint):
    def stage(name):
        record['stage'] = name
        checkpoint()
        print(f"{record['title']} — {name}", flush=True)

    stage('bootstrap')
    api.bootstrap()
    video = Path(record['video'])
    stage('video')
    raw = video.read_bytes()
    record['video_sha256'] = hashlib.sha256(raw).hexdigest()
    stage('create_project')
    binary = {'Content-Type': 'application/octet-stream'}
    pid = api.call('/api/projects', empty_scene(), headers={
        **binary, 'x-title': quote(record['title'], safe=''), 'x-filename': 'import-start.glb'})['id']
    if not pid or Path(pid).name != pid or pid in ('.', '..'):
        raise ValueError('invalid project ID from platform')
    record['project_id'] = pid
    path = '/api/projects/' + quote(pid, safe='')
    stage('upload')
    api.call(path + '/videos', raw, headers={**binary, 'x-filename': quote(video.name, safe='')})
    del raw
    project_root = root / pid
    stage('perception')
    start = time.monotonic()
    while api.call('/api/codex/connection')['busy']:
        wait_minute(start, 60, 'Codex 正在修改场景')
    selection = {key: record[key] for key in ('codex_model', 'codex_effort')}
    gpu_path = path + '/perception'
    try:
        run = api.call(gpu_path, {**selection, 'steps': record['steps'], 'geometry': record['geometry']},
                       busy_since=start)
    except Unconfirmed:
        run = api.call(gpu_path)
        if run['state'] == 'none':
            raise Unconfirmed('GPU submission unconfirmed after reconnect')
    gpu = record['perception']
    while run['state'] in ('queued', 'running') and not run.get('recoverable'):
        if (gpu['status'], gpu.get('message')) != (run['state'], run.get('message')):
            gpu.update(status=run['state'], message=run.get('message'))
            checkpoint()
        time.sleep(POLL)
        run = api.call(gpu_path)
    gpu.update(status=run['state'], message=run.get('message'))
    runs = sorted(p for p in (project_root / 'work/perception').glob('*') if p.is_dir())
    if len(runs) == 1:
        gpu['directory'] = runs[0].name
    if run['state'] in ('none', 'interrupted') or run.get('recoverable'):
        gpu['status'] = 'interrupted'
        raise Interrupted('GPU run interrupted')
    if run['state'] != 'done':
        raise ValueError(f"GPU {run['state']}: {run.get('message', '')}")
    stage('perception_evidence')
    if len(runs) != 1:
        raise ValueError(f'expected one GPU run in the new project, found {len(runs)}')
    perception_evidence(runs[0] / 'bundle', record)
    stage('request')
    text = page_request(record['mode'], run['message'])
    content = text['instruction'].encode('utf-8')
    request_file = out / 'request.txt'
    with request_file.open('xb') as handle:
        handle.write(content)
    record['request'] = {'path': str(request_file), 'sha256': hashlib.sha256(content).hexdigest()}
    stage('feedback')
    project = api.call(path)['project']
    payload = {
        **text, 'version': project['version'], 'layer': 'model',
        'mark': {'mode': 'none', 'objects': [], 'samples': [], 'polygon': [], 'reference_regions': []},
        'reference_ids': [r['id'] for r in project.get('references', [])],
        'camera': {'output_profile': 'white_model'}, 'screenshot': screenshot()}
    try:
        feedback = api.call(path + '/feedback', payload, busy_since=time.monotonic())
    except Unconfirmed:
        matches = [f for f in api.call(path)['feedback']
                   if all(f.get(key) == payload[key] for key in ('instruction', 'request', 'version'))]
        if len(matches) != 1:
            raise Unconfirmed('feedback submission unconfirmed after reconnect')
        feedback = matches[0]
    record['feedback_id'] = feedback['id']
    if any(feedback[key] != text[key] for key in ('instruction', 'request')):
        raise ValueError('saved feedback differs from the page request')
    stage('jobs')
    try:
        job = api.call(path + '/jobs', {**selection, 'engine': 'codex', 'backend': 'codex',
                       'orchestrator': 'codex', 'feedback_id': feedback['id']}, busy_since=time.monotonic())
        record['job'].update(id=job['id'], status=job['status'])
    except Unconfirmed:
        pass  # Read history below. Never repeat the submission.
    stage('wait_job')
    job = wait_for_job(api, path, record['job'], feedback['id'], checkpoint)
    job_evidence(job, record)
    if job['status'] == 'interrupted':
        raise Interrupted(job.get('message') or 'generation interrupted')
    if job['status'] != 'review':
        raise ValueError(f"job {job['id']} ended with {job['status']}: {job.get('message', '')}")
    stage('candidate_evidence')
    candidate = job['candidate']
    if candidate != f"jobs/{job['id']}/branch/work/scene.glb":
        raise ValueError('unexpected candidate location')
    record['candidate'] = candidate
    record['people'] = glb_people(project_root / candidate)
    audit = (project_root / candidate).parent / 'checks/actor-environment.json'
    if audit.is_file():
        data = read_json(audit)
        record['actor_environment'] = {k:data.get(k) for k in ('before_count','after_count','settle_summary','report')}
        record['actor_environment']['export_matches'] = data.get('inputs',{}).get('export') == hashlib.sha256(
            (project_root / candidate).read_bytes()).hexdigest()
    if record['common_sense']['count'] is None:
        raise ValueError('common-sense check unavailable')
    if record['common_sense']['unlisted_count']:
        raise ValueError('incomplete common-sense issue counts in the platform job')
    record.update(status='done', stage='complete')


def run_one(item, out, args, api, root, relative_to):
    out.mkdir(parents=True, exist_ok=True)
    path = out / 'run-record.json'
    path.touch(exist_ok=False)  # Claim this output before any platform mutation.
    record = dict(status='running', stage='input', error=None, project_id=None, feedback_id=None,
                  video=None, title=None, video_sha256=None, mode=args.mode, steps=args.steps,
                  geometry=args.geometry, codex_model=args.codex_model, codex_effort=args.codex_effort,
                  perception=dict(directory=None, status=None, segmentation_targets=None, body_track_count=None),
                  request=dict(path=None, sha256=None), job=dict(id=None, status=None, elapsed_seconds=None,
                  total_tokens=None, usage=None), tool_calls=None, tool_error_count=None,
                  common_sense=dict(count=None, by_type=None), candidate=None, people=None)

    def checkpoint():
        with tempfile.NamedTemporaryFile(dir=out, mode='w', encoding='utf-8', delete=False) as tmp:
            json.dump(record, tmp, ensure_ascii=False, indent=2)
            tmp.write('\n')
        Path(tmp.name).replace(path)

    try:
        if not isinstance(item, dict) or set(item) != {'video', 'title'}:
            raise ValueError('expected exactly video and title')
        for key in ('title', 'video'):
            if not isinstance(item[key], str) or not item[key].strip():
                raise ValueError(f'expected a nonempty {key}')
        record.update(title=item['title'], video=str((relative_to / item['video']).resolve()))
        if not Path(record['video']).is_file():
            raise ValueError(f"video file does not exist: {record['video']}")
        if (out / 'request.txt').exists():
            raise FileExistsError(f'{out}/request.txt already exists')
        workflow(api, root, record, out, checkpoint)
    except (Exception, KeyboardInterrupt) as exc:
        record.update(status='interrupted' if isinstance(exc, (Interrupted, KeyboardInterrupt)) else 'failed',
                      error=str(exc) or type(exc).__name__)
        print(f"{record['stage']}: {record['error']}", file=sys.stderr, flush=True)
        if isinstance(exc, KeyboardInterrupt):
            raise
    finally:
        checkpoint()
    return record


def steps(value):
    items = value.split(',')
    if len(set(items)) != len(items) or not set(items) <= {'vggt', 'sam', 'body'} or 'vggt' not in items:
        raise argparse.ArgumentTypeError('select vggt and optionally sam,body, each once')
    return items


def view_image_run(project, out, url, *, references=False, offline=False):
    """Use the deployed browser UI on an independent copy of an accepted scene."""
    import re
    if not re.fullmatch('[a-f0-9]{32}',project):
        raise ValueError('invalid source project ID')
    root=Path(os.environ.get('SPATIAL_NEW_PROJECT_STORAGE',PROJECTS))
    out.mkdir(parents=True,exist_ok=True)
    path=out/'run-record.json'
    path.touch(exist_ok=False)
    record=dict(status='running',stage='bootstrap',source_project=project,cases=[])
    def save():
        tmp=out/'run-record.tmp'
        tmp.write_text(json.dumps(record,indent=2,ensure_ascii=False))
        tmp.replace(path)
    save()
    try:
        api=Platform(url or LOCAL_URL,exchange if url else Slurm())
        api.bootstrap()
        start=time.monotonic()
        while api.call('/api/codex/connection')['busy']:
            wait_minute(start,60,'Codex is busy')
        record['stage']='create copy';save()
        title='AI 出图验收 · '+read_json(root/project/'project.json')['title']
        fresh=api.call('/api/projects',empty_scene(),headers={'Content-Type':'application/octet-stream',
            'x-title':quote(title,safe=''),'x-filename':'copy-start.glb'})['id']
        if not re.fullmatch('[a-f0-9]{32}',fresh) or fresh==project:
            raise ValueError('invalid copy project ID')
        record.update(project_id=fresh,stage='browser verification');save()
        # Only the browser needs the allocation network. The owning driver and its record survive restart.
        runner=[sys.executable,str(HERE.parent/('tests/browser_view_image_references.py' if references else 'tests/browser_view_images.py')),url or LOCAL_URL,
                str(root/project),str(root/fresh),str(out)]+(['--offline'] if offline else [])
        if not url:
            ids=subprocess.check_output(['squeue','-h','-u',getpass.getuser(),'-n',SITE_JOB,
                                         '-t','RUNNING','-o','%i'],text=True).split()
            if len(ids)!=1:
                raise Interrupted('site allocation changed before browser launch')
            runner=['srun','--jobid='+ids[0],'--overlap','-N1','-n1',*runner]
        result=subprocess.run(runner)
        record=read_json(path)
        if result.returncode:
            raise Interrupted(record.get('error') or 'browser validation interrupted; inspect existing tasks before another submission')
        record.update(status='done',stage='complete')
    except BaseException as exc:
        record.update(status='interrupted' if isinstance(exc,(Interrupted,KeyboardInterrupt)) else 'failed',error=str(exc));save()
        raise
    save()
    print(path,flush=True)
    return 0


def view_image_baseline_run(project,task,out,url):
    """One explicitly requested replacement baseline on an existing validation copy."""
    import re
    if not all(re.fullmatch('[a-f0-9]{32}',x) for x in (project,task)):
        raise ValueError('invalid project/task ID')
    root=Path(os.environ.get('SPATIAL_NEW_PROJECT_STORAGE',PROJECTS))
    metadata=read_json(root/project/'project.json')
    if not metadata.get('title','').startswith('AI 出图验收'):
        raise ValueError('Baseline replacement requires an existing validation copy')
    source=read_json(root/project/'evidence/view-images'/task/'task.json')
    if source.get('status')!='candidate_available' or source.get('comparison_of'):
        raise ValueError('A completed new-method candidate is required')
    out.mkdir(parents=True,exist_ok=True);path=out/'run-record.json';path.touch(exist_ok=False)
    record=dict(status='running',stage='baseline comparison',project_id=project,source_project=project,comparison_task=task,cases=[])
    def save():path.write_text(json.dumps(record,ensure_ascii=False,indent=2))
    save()
    try:
        api=Platform(url or LOCAL_URL,exchange if url else Slurm());api.bootstrap();start=time.monotonic()
        while api.call('/api/codex/connection')['busy']:wait_minute(start,60,'Codex is busy')
        runner=[sys.executable,str(HERE.parent/'tests/browser_view_image_references.py'),url or LOCAL_URL,
                str(root/project),str(root/project),str(out),'--baseline-task',task]
        if not url:
            ids=subprocess.check_output(['squeue','-h','-u',getpass.getuser(),'-n',SITE_JOB,'-t','RUNNING','-o','%i'],text=True).split()
            if len(ids)!=1:raise Interrupted('site allocation changed before baseline validation')
            runner=['srun','--jobid='+ids[0],'--overlap','-N1','-n1',*runner]
        result=subprocess.run(runner);record=read_json(path)
        if result.returncode:raise Interrupted(record.get('error') or 'baseline validation failed')
        record.update(status='done',stage='complete')
    except BaseException as exc:
        record.update(status='interrupted',error=str(exc));save();raise
    save();print(path,flush=True);return 0


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument('video', nargs='?')
    parser.add_argument('--title')
    parser.add_argument('--batch', type=Path)
    parser.add_argument('--blocks-project', nargs='+', type=Path, help='validate blocks on fresh copies of these project directories')
    parser.add_argument('--phone', action='store_true', help='validate phone camera on a fresh synthetic project without model calls')
    parser.add_argument('--phone-model', type=Path, help='use this GLB in a new, isolated phone test project')
    parser.add_argument('--view-image-quick-edit',help='quick-edit acceptance on a fresh copy; browser doubles by default')
    parser.add_argument('--quick-edit-resume-record',type=Path,help='continue only unsubmitted quick-edit cases, keeping completed results')
    parser.add_argument('--quick-edit-native',action='store_true',help='two one-attempt native local edits on the copy')
    parser.add_argument('--view-image-consistency',help='three native images on a new copy: wide adopted, close baseline, close with established appearance')
    parser.add_argument('--video-breakdown',type=Path,help='synthetic video import and cut acceptance in the browser')
    parser.add_argument('--location-verify',nargs=2,metavar=('PROJECT','VIDEO'),help='verify the most frequent location on the site GPU')
    parser.add_argument('--breakdown-full',type=Path,help='organize a whole private test video in a fresh project with native Codex')
    parser.add_argument('--breakdown-require-scenes',action='store_true',help='require the scene-level CPU model before the full native call')
    parser.add_argument('--breakdown-mock',action='store_true',help='exercise pause/retry using an explicitly simulated local site')
    parser.add_argument('--breakdown-transitions',type=Path,help='validate gradual-transition labels against trusted frame annotations')
    parser.add_argument('--breakdown-native',action='store_true',help='one real thumbnail organization batch on the synthetic acceptance footage')
    parser.add_argument('--animation-keyframes',help='two same-camera animation snapshots on a copy; no model calls')
    parser.add_argument('--object-binding',help='object reference binding browser smoke on a copy; no model calls')
    parser.add_argument('--frame-list',help='six-frame checklist browser smoke on a copy; no paid model calls')
    parser.add_argument('--director-timing',action='store_true',help='verify source animation timing on a disposable site with a simulated Codex bridge')
    parser.add_argument('--agent-login', action='store_true', help='verify MiniMax login UI on a disposable site with an offline official-CLI-shaped peer')
    parser.add_argument('--reference-materials', action='store_true', help='verify two photo palettes through Blender, the browser and GLB export')
    parser.add_argument('--timeline-view',help='verify timeline scrubbing preserves viewing mode on a fresh copy, no model calls')
    parser.add_argument('--view-image-canvas',help='canvas browser smoke on a fresh project copy, with mocked model calls')
    parser.add_argument('--view-image-baseline',nargs=2,metavar=('PROJECT','TASK'),help='generate one corrected legacy comparison on an existing validation copy')
    parser.add_argument('--view-images-offline',action='store_true',help='prepare and inspect image inputs only; never call plan review or image generation')
    parser.add_argument('--view-image-references',action='store_true',help='with --view-images-project, validate the reference/control upgrade against the frozen v2 baseline')
    parser.add_argument('--view-images-project',help='copy the kitchen acceptance project and confirm exactly three native image jobs in the browser')
    parser.add_argument('--mode', choices=('4d', 'static'), default='4d')
    parser.add_argument('--steps', type=steps, default='vggt,sam,body')
    parser.add_argument('--geometry', choices=('vggt_omega', 'da3'), default='vggt_omega')
    parser.add_argument('--codex-model', default='gpt-6.2-astra')
    parser.add_argument('--codex-effort', default='high')
    parser.add_argument('--out', type=Path)
    args = parser.parse_args(argv)
    if args.phone_model and not args.phone:
        parser.error('--phone-model requires --phone')
    out = (args.out or Path('platform-run-' + datetime.now().strftime('%Y%m%d-%H%M%S-%f'))).resolve()
    if args.blocks_project:
        if args.phone or args.video or args.batch or args.view_images_project:
            parser.error('--blocks-project is exclusive with other validation modes')
        from platform_blocks import run
        return run(out, os.getenv('POOH_PLATFORM_URL'), Platform, args.blocks_project)
    if args.phone:
        if args.batch or args.video or args.title or args.view_images_project:
            parser.error('--phone is exclusive with other platform modes')
        from platform_phone import run
        return run(out, os.getenv('POOH_PLATFORM_URL'), Platform, args.phone_model)
    if args.view_image_quick_edit or args.quick_edit_resume_record:
        from platform_canvas import run
        return run(args.view_image_quick_edit or read_json(args.quick_edit_resume_record)['source_project'],out,os.getenv('POOH_PLATFORM_URL'),quick_edit=True,native=args.quick_edit_native,resume=args.quick_edit_resume_record)
    if args.view_image_consistency:
        from platform_canvas import run
        return run(args.view_image_consistency,out,os.getenv('POOH_PLATFORM_URL'),consistency=True)
    if args.location_verify:
        from platform_location_verify import run
        return run(*args.location_verify,out,os.getenv('POOH_PLATFORM_URL'))
    if args.breakdown_full:
        from platform_video_breakdown_full import run
        url=os.environ.get('POOH_PLATFORM_URL')
        if not url:
            parser.error('--breakdown-full requires POOH_PLATFORM_URL with a stable private relay')
        return run(args.breakdown_full.resolve(),out,url.rstrip('/'),require_scenes=args.breakdown_require_scenes)
    if args.video_breakdown:
        from platform_video_breakdown import run
        if args.breakdown_mock and args.breakdown_native:
            parser.error('choose native or simulated breakdown validation')
        if args.breakdown_transitions and (args.breakdown_native or args.breakdown_mock):
            parser.error('transition validation only runs local video inspection')
        return run(args.video_breakdown.resolve(),out,os.getenv('POOH_PLATFORM_URL'),args.breakdown_native,
                   args.breakdown_mock, args.breakdown_transitions.resolve() if args.breakdown_transitions else None)
    if args.animation_keyframes:
        from platform_canvas import run
        return run(args.animation_keyframes,out,os.getenv('POOH_PLATFORM_URL'),animation_keyframes=True)
    if args.object_binding:
        from platform_canvas import run
        return run(args.object_binding,out,os.getenv('POOH_PLATFORM_URL'),object_binding=True)
    if args.frame_list:
        from platform_canvas import run
        return run(args.frame_list,out,os.getenv('POOH_PLATFORM_URL'),frame_list=True)
    if args.director_timing:
        return subprocess.call([sys.executable, str(HERE.parent / 'tests/browser_director_timing.py'), str(out)])
    if args.agent_login:
        return subprocess.call([sys.executable, str(HERE.parent / 'tests/browser_agent_login.py'), str(out)])
    if args.reference_materials:
        return subprocess.call([sys.executable, str(HERE.parent / 'tests/browser_reference_materials.py'), str(out)])
    if args.timeline_view:
        from platform_canvas import run
        return run(args.timeline_view,out,os.getenv('POOH_PLATFORM_URL'),timeline=True)
    if args.view_image_canvas:
        from platform_canvas import run
        return run(args.view_image_canvas,out,os.getenv('POOH_PLATFORM_URL'))
    if args.view_image_baseline:
        if args.video or args.batch or args.view_images_project or args.phone or args.blocks_project:
            parser.error('--view-image-baseline is exclusive with other modes')
        return view_image_baseline_run(*args.view_image_baseline,out,os.getenv('POOH_PLATFORM_URL'))
    if args.view_images_project:
        if args.batch or args.video or args.title:
            parser.error('--view-images-project is exclusive with a video import')
        return view_image_run(args.view_images_project,out,os.getenv('POOH_PLATFORM_URL'),references=args.view_image_references,offline=args.view_images_offline)
    base = Path.cwd()
    if args.batch:
        if args.video is not None or args.title is not None:
            parser.error('--batch is exclusive with VIDEO and --title')
        try:
            items = read_json(args.batch)
        except (ValueError, OSError) as exc:
            parser.error(str(exc))
        if not isinstance(items, list) or not items:
            parser.error('--batch needs a nonempty JSON list')
        base = args.batch.resolve().parent
    else:
        if not args.video or not args.title:
            parser.error('provide VIDEO --title TITLE or --batch LIST')
        items = [dict(video=args.video, title=args.title)]
    url = os.getenv('POOH_PLATFORM_URL')
    transport = Slurm() if not url and shutil.which('squeue') else exchange
    api = Platform(url or LOCAL_URL, transport)
    root = Path(os.environ.get('SPATIAL_NEW_PROJECT_STORAGE', PROJECTS))
    rows = []
    for index, item in enumerate(items, 1):
        folder = out / f'{index:03d}' if args.batch else out
        try:
            record = run_one(item, folder, args, api, root, base)
            rows.append((record['title'] or str(index), record['status'], record['stage'], folder / 'run-record.json'))
        except OSError as exc:
            print(f'output {folder}: {exc}', file=sys.stderr)
            rows.append((str(index), 'failed', 'output', '—'))
    print('Title\tStatus\tStage\tRecord')
    for row in rows:
        print(*row, sep='\t')
    return int(any(row[1] != 'done' for row in rows))


if __name__ == '__main__':
    raise SystemExit(main())
