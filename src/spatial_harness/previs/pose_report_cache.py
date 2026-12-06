"""Project-scoped, immutable measurements. Candidates receive independent copies of every referenced report."""
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import tempfile
import zipfile

from spatial_harness.reconstruction.frame_timeline import sha256
from spatial_harness.reconstruction.source_frame_alignment import original_video_path

FOLDER = Path('work/motion-observations')
CACHE_DIR = 'pose-report-cache'
CODE = ('pose_report_cache', 'video_actor_poses', 'video_actor_routes', 'body_facing', 'previs_timeline',
        '../reconstruction/source_frame_alignment', '../reconstruction/frame_timeline', '../reconstruction/pose_2d')


def project_cache(ws):
    root = ws.root
    if root.name == 'branch' and root.parent.parent.name == 'jobs':
        root = root.parents[2]
    if (root/'project.json').is_file():
        return root/'evidence'/CACHE_DIR
    return None


def write_readonly(path, payload):
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as temp:
        name = Path(temp.name)
        try:
            temp.write(payload)
            temp.flush()
            name.chmod(0o444)
            name.replace(path)
        finally:
            name.unlink(missing_ok=True)


def route_hashes(ws, report):
    return {p: sha256(ws.path(p)) for p in dict.fromkeys([report['routes_report'], *report['routes_reports']])}


def _key(ws, tracks, start, stop, cuts, config, reason):
    folder = ws.path('evidence/reconstruction')
    data = (folder/'manifest.json').read_bytes()
    manifest = json.loads(data)
    body = {}
    path = folder/'body/manifest.json'
    if path.is_file():
        raw = path.read_bytes()
        body['manifest'] = hashlib.sha256(raw).hexdigest()
        for tid, ref in json.loads(raw)['tracks'].items():
            if tid in tracks:
                body[tid] = sha256(ws.path('evidence/reconstruction/' + ref))
    model = None
    if config:
        python = Path(config['python']).resolve()
        model = [str(python), python.stat().st_mtime_ns, sha256(config['model'])]
    stop = stop if stop is not None else (manifest.get('sampling') or {}).get('source_frame_count')
    indices = {frame['index'] for frame in manifest['frames'] if frame.get('source_frame_index') is not None
               and frame['source_frame_index'] >= start and (stop is None or frame['source_frame_index'] < stop)}
    masks = {entry['mask'] for obj in manifest.get('objects', []) if obj['id'] in tracks
             for entry in obj['frames'] if entry['frame_index'] in indices and entry.get('mask')}
    inputs = {'video': manifest['source_video_sha256'], 'bundle': hashlib.sha256(data).hexdigest(), 'body': body,
              'masks': {ref: sha256(ws.path('evidence/reconstruction/' + ref))
                        for ref in masks if ws.path('evidence/reconstruction/' + ref).is_file()},
              'tracks': sorted(tracks), 'interval': [start, stop], 'cuts': sorted(set(cuts or [])), 'pose': model,
              'unavailable': reason, 'code': [sha256(Path(__file__).parent/(f+'.py')) for f in CODE]}
    return hashlib.sha256(json.dumps(inputs, sort_keys=True).encode()).hexdigest(), inputs['video']


def _restore(ws, archive, key, source):
    with zipfile.ZipFile(archive) as saved:
        name, = [n for n in saved.namelist() if re.fullmatch(r'poses-[0-9a-f]{64}\.json', n)]
        payload = saved.read(name)
        if name != 'poses-' + hashlib.sha256(payload).hexdigest() + '.json':
            raise ValueError('Pose file checksum mismatch')
        doc = json.loads(payload)
        if doc['cache_key'] != key or doc['source_sha256'] != source:
            raise ValueError('Cached measurement input mismatch')
        routes = {doc['routes_report'], *doc['routes_reports']}
        if routes != doc['routes_sha256'].keys():
            raise ValueError('Incomplete route receipts')
        files = {name: payload}
        for relative in routes:
            path = Path(relative)
            if path.parent != FOLDER or not re.fullmatch(r'routes-[0-9a-f]{32}\.json', path.name):
                raise ValueError('Invalid cached route path')
            raw = saved.read(path.name)
            if hashlib.sha256(raw).hexdigest() != doc['routes_sha256'][relative]:
                raise ValueError('Route file checksum mismatch')
            files[path.name] = raw
    # Publish dependencies before the pose report so follow() always sees a complete set.
    folder = ws.path(str(FOLDER))
    for path in routes:
        write_readonly(folder/Path(path).name, files[Path(path).name])
    write_readonly(folder/name, payload)
    result = {k: doc[k] for k in ('tracks','windows','original_index_interval','cut_indices','routes_report',
                                    'routes_reports','routes_sha256','cache_key','source_sha256','mediapipe')}
    return {**result, 'report': str(FOLDER/name), 'cache_hit': True}


def cached_measurement(ws, cache, tracks, start, stop, cuts, config, reason, compute):
    key, source = _key(ws, tracks, start, stop, cuts, config, reason)
    cache.mkdir(parents=True, exist_ok=True)
    archive = cache/(key + '.zip')
    with (cache/(key + '.lock')).open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        if archive.is_file():
            original_video_path(ws, source)  # The matching bytes have the same previously verified PTS.
            try:
                return _restore(ws, archive, key, source)
            except (zipfile.BadZipFile, KeyError, ValueError):
                pass
        result = compute(key)
        if result['mediapipe']['status'] != 'failed':
            with tempfile.NamedTemporaryFile(dir=cache, delete=False) as temp:
                path = Path(temp.name)
            try:
                with zipfile.ZipFile(path, 'w', compression=zipfile.ZIP_DEFLATED) as saved:
                    for ref in [*result['routes_sha256'], result['report']]:
                        saved.write(ws.path(ref), arcname=Path(ref).name)
                path.chmod(0o444)
                os.replace(path, archive)
            finally:
                path.unlink(missing_ok=True)
        return {**result, 'cache_hit': False}
