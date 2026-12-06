"""Limb directions for posing previs_person figures, per SAM 3 track and verified original frame.

Source per verified frame: SAM 3D Body, then MediaPipe world landmarks on the same SAM mask, then image directions
when MediaPipe only returns image landmarks. Frames come from measure_video_actor_routes,
so only frames whose decoder PTS, pixel registration and mask time were verified are used. Values are candidates for
posing: the original video decides, and hidden limbs from SAM 3D Body are the model's guess.
"""
import json
import os
import socket
import subprocess
import tempfile
import hashlib
from collections import Counter
from pathlib import Path

import numpy as np
from PIL import Image

from spatial_harness.previs.body_facing import _unit, torso_front
from spatial_harness.previs.video_actor_routes import measure

# previs_person part -> (proximal, distal) keypoint index, per source. MHR70: sam_3d_body/metadata/mhr70.py.
MHR = {'upper_arm_L': (5, 7), 'forearm_L': (7, 62), 'hand_L': (62, 51), 'upper_arm_R': (6, 8), 'forearm_R': (8, 41),
       'hand_R': (41, 30), 'thigh_L': (9, 11), 'shin_L': (11, 13), 'foot_L': (17, 15), 'thigh_R': (10, 12),
       'shin_R': (12, 14), 'foot_R': (20, 18)}
MEDIAPIPE = {'upper_arm_L': (11, 13), 'forearm_L': (13, 15), 'hand_L': (15, 19), 'upper_arm_R': (12, 14),
             'forearm_R': (14, 16), 'hand_R': (16, 20), 'thigh_L': (23, 25), 'shin_L': (25, 27), 'foot_L': (29, 31),
             'thigh_R': (24, 26), 'shin_R': (26, 28), 'foot_R': (30, 32)}
MIN_VISIBILITY = .5
TORSO = (5, 6, 9, 10)
PART_JOINTS = {**MHR, 'head_front': (0, 3, 4), 'spine_up': TORSO, 'chest_front': TORSO,
               'shoulder_line': (5, 6)}


def projection_evidence(record, mask_path):
    """Classify projected endpoints on the registered SAM grid. Mask membership does not establish depth."""
    points = record.get('keypoints_2d')
    if points is None:  # Historical bundles with only an aggregate torso count.
        return None
    with Image.open(mask_path) as image:
        mask = np.asarray(image) > 0
    height, width = mask.shape
    joints = {}
    for index in sorted({i for indices in PART_JOINTS.values() for i in indices}):
        xy = points[index] if index < len(points) else None
        if xy is None or np.shape(xy) != (2,) or not np.isfinite(xy).all():
            joints[index] = {'state': 'unavailable'}
            continue
        x, y = map(round, xy)
        state = 'outside_frame'
        if 0 <= x < width and 0 <= y < height:
            state = 'in_mask' if mask[y, x] else 'outside_mask'
        joints[index] = {'xy': xy, 'state': state}
    parts = {name: 'mask_supported_2d' if all(joints[i]['state'] == 'in_mask' for i in indices) else 'inferred'
             for name, indices in PART_JOINTS.items()}
    return {'grid_size': [width, height], 'joints': joints, 'parts': parts}


def head_front(kp, ears=(3, 4)):
    """Ears to nose, kept level with the ear line; None when the head is edge-on or missing."""
    try:
        nose, le, re = (np.asarray(kp[i], float) for i in (0, *ears))
    except (IndexError, TypeError, ValueError):
        return None
    across = _unit(le - re)
    if across is None:
        return None
    ahead = nose - (le + re) / 2
    return _unit(ahead - ahead.dot(across) * across)


def _pose_3d(kp, limbs, torso, ears, world_to_camera=None):
    ls, rs, lh, rh = (kp[i] for i in torso)
    parts = {part: _unit(kp[b] - kp[a]) for part, (a, b) in limbs.items()}
    parts['chest_front'] = torso_front(dict(left_shoulder=ls, right_shoulder=rs, left_hip=lh, right_hip=rh))
    parts['spine_up'] = _unit((ls + rs - lh - rh) / 2)
    parts['head_front'] = head_front(kp, ears)
    rotation = np.asarray(world_to_camera, float)[:3, :3] if world_to_camera is not None else None
    def pack(v):
        if v is None:
            return None
        row = {'camera': [round(float(x), 4) for x in v]}
        if rotation is not None:
            row['world'] = [round(float(x), 4) for x in rotation.T @ v]
        return row
    return {part: pack(v) for part, v in parts.items()}


def body_pose(kp, world_to_camera=None, evidence=None):
    """Unit directions in the frame's OpenCV camera and, with calibration, the reconstruction world."""
    kp = np.asarray(kp, float)
    pose = _pose_3d(kp, MHR, TORSO, (3, 4), world_to_camera)
    if (evidence and evidence['parts']['shoulder_line'] == 'mask_supported_2d'
            and evidence['parts']['spine_up'] == 'inferred'):
        # Keep the model's shoulder axis. Its rotation about that axis still depends on inferred hips.
        right = _unit(kp[6] - kp[5])
        up_hint = (kp[5] + kp[6] - kp[9] - kp[10]) / 2
        front = _unit(np.cross(up_hint, right)) if right is not None else None
        if front is not None:
            for part, v in [('chest_front', front), ('spine_up', np.cross(right, front))]:
                pose[part] = {'camera': v.round(4).tolist()}
                if world_to_camera is not None:
                    pose[part]['world'] = (np.asarray(world_to_camera)[:3, :3].T @ v).round(4).tolist()
    return pose


def mediapipe_pose(world, landmarks):
    """Hip-relative world landmarks give approximate camera directions. Each contributing joint must be visible."""
    points = np.array(world, dtype=float)
    points[~(np.asarray(landmarks)[:, 2] >= MIN_VISIBILITY)] = np.nan
    return _pose_3d(points, MEDIAPIPE, (11, 12, 23, 24), (7, 8))


def image_pose(landmarks):
    """Image-plane unit directions (x right, y down) from MediaPipe pixels; joints below MIN_VISIBILITY stay unknown."""
    out = {}
    for part, (a, b) in MEDIAPIPE.items():
        pa, pb = landmarks[a], landmarks[b]
        v = _unit(np.subtract(pb[:2], pa[:2])) if min(pa[2], pb[2]) >= MIN_VISIBILITY else None
        out[part] = None if v is None else {'image': [round(float(x), 4) for x in v], 'visibility': round(min(pa[2], pb[2]), 3)}
    return out


def _pose_setup():
    from spatial_harness.reconstruction.gpu_perception import load_config
    try:
        pose = (load_config() or {}).get('pose')
        if not pose:
            return None, 'GPU perception configuration has no pose section'
        for key in ('python', 'model'):
            if not isinstance(pose, dict) or not pose.get(key) or not Path(pose[key]).is_file():
                return None, f'Configured pose.{key} is missing or unavailable'
        return pose, None
    except (ValueError, OSError, TypeError) as exc:
        return None, f'Could not read pose configuration: {exc}'


def mediapipe_config():
    return _pose_setup()[0]


def run_mediapipe(items, config, runner=None):
    """Return image and world landmarks per item from the separate MediaPipe environment."""
    if runner:
        return runner(items)
    with tempfile.TemporaryDirectory(prefix='pose-2d-') as temp:
        request, result = Path(temp) / 'request.json', Path(temp) / 'result.json'
        request.write_text(json.dumps({'model': config['model'], 'items': items}))
        script = Path(__file__).resolve().parents[1] / 'reconstruction' / 'pose_2d.py'
        env = {k: v for k, v in os.environ.items() if k != 'PYTHONPATH'}
        subprocess.run([config['python'], str(script), str(request), str(result)], check=True, capture_output=True,
                       timeout=1800, env=env)
        return json.loads(result.read_text())['items']


def measure_poses(ws, track_ids, start_index=0, stop_index=None, cut_indices=None, mediapipe_runner=None):
    from spatial_harness.previs.pose_report_cache import cached_measurement, project_cache
    config, reason = _pose_setup() if mediapipe_runner is None else ({}, None)
    cache = project_cache(ws) if mediapipe_runner is None else None
    def compute(key=None):
        return _measure_poses(ws, track_ids, start_index, stop_index, cut_indices, mediapipe_runner, config, reason, key)
    if cache is None:
        return compute()
    return cached_measurement(ws, cache, track_ids, start_index, stop_index, cut_indices, config, reason, compute)


def _measure_poses(ws, track_ids, start_index, stop_index, cut_indices, mediapipe_runner, config, reason, cache_key):
    routes = measure(ws, track_ids, start_index, stop_index, cut_indices)
    rows = json.loads(ws.path(routes['report']).read_text())['frames']
    base = ws.path('evidence/reconstruction')
    manifest = json.loads((base / 'manifest.json').read_text())
    frames = {f['source_frame_index']: f for f in manifest['frames'] if 'source_frame_index' in f}
    body = {}
    body_manifest = base / 'body/manifest.json'
    if body_manifest.is_file():
        refs = json.loads(body_manifest.read_text()).get('tracks', {})
        for tid in track_ids:
            if refs.get(tid):
                body[tid] = {r['frame_index']: r for r in json.loads((base / refs[tid]).read_text())['frames']}
    # MediaPipe covers whatever SAM 3D Body does not: tracks without body data, and frames where its estimate is withheld.
    diagnostic = {'status': 'unavailable' if reason else 'not_needed', 'host': socket.gethostname(),
                  'config_file': os.getenv('POOH_GPU_CONFIG'), 'attempted_frames': 0}
    if reason:
        diagnostic['reason'] = reason
    out, fallback = {}, []
    for row in rows:
        i = row['source_index']
        frame = frames.get(i)
        for tid in track_ids:
            value = row['tracks'][tid]
            if value['status'] != 'observed' or frame is None:
                out.setdefault(tid, {})[i] = {'status': value['status']}
                continue
            if tid in body:
                record = body[tid].get(frame['index'])
                evidence = None
                if record and record.get('mask') is not None and record['mask'] != value['mask']:
                    status = 'different_mask'
                elif record is None or record.get('source_frame_index', i) != i or record.get('status') != 'estimated':
                    status = 'no_estimate'
                else:
                    evidence = projection_evidence(record, base / value['mask'])
                    if evidence is None:
                        supported = record.get('torso_keypoints_in_mask', 4) >= 4
                        status = 'torso_outside_mask'
                    else:
                        supported = 'mask_supported_2d' in evidence['parts'].values()
                        status = 'no_supported_segment'
                    if supported:
                        pose = body_pose(record['keypoints_camera'], frame['calibration'].get('world_to_camera'), evidence)
                        out.setdefault(tid, {})[i] = {'status': 'observed', 'source': 'sam3d_body', 'parts': pose}
                        if evidence is not None:
                            if evidence['parts']['shoulder_line'] == 'mask_supported_2d':
                                ls, rs = (np.asarray(evidence['joints'][j]['xy']) for j in (5, 6))
                                cal = frame['calibration']
                                slope = _unit((rs - ls) / np.array([cal.get('fx', 1), cal.get('fy', 1)]))
                                evidence['shoulder_image_direction'] = None if slope is None else slope.tolist()
                            out[tid][i]['projection_evidence'] = evidence
                        continue
                if status == 'different_mask' or config is None:   # a different mask may be someone else
                    out.setdefault(tid, {})[i] = {'status': status}
                    if evidence is not None:
                        out[tid][i]['projection_evidence'] = evidence
                    continue
                fallback.append({'key': f'{tid}@{i}', 'image': str(base / frame['image']), 'mask': str(base / value['mask']),
                                 'body_status': status, 'evidence': evidence})
                out.setdefault(tid, {})[i] = {'status': 'pending'}
            elif config is not None:
                fallback.append({'key': f'{tid}@{i}', 'image': str(base / frame['image']), 'mask': str(base / value['mask'])})
                out.setdefault(tid, {})[i] = {'status': 'pending'}
            else:
                out.setdefault(tid, {})[i] = {'status': 'no_pose_model'}
    if fallback:
        diagnostic['attempted_frames'] = len(fallback)
        try:
            found = run_mediapipe([{k: item[k] for k in ('key', 'image', 'mask')} for item in fallback], config, mediapipe_runner)
            if not isinstance(found, dict) or (mediapipe_runner is None and any(i['key'] not in found for i in fallback)):
                raise ValueError('MediaPipe output is incomplete')
            diagnostic['status'] = 'completed'
        except (subprocess.SubprocessError, OSError, ValueError, KeyError) as exc:
            detail = str(exc)
            if isinstance(exc, subprocess.CalledProcessError):
                stderr = exc.stderr.decode(errors='replace') if isinstance(exc.stderr, bytes) else exc.stderr or ''
                detail = f'exit {exc.returncode}: {stderr.strip()[-420:]}'
            diagnostic.update(status='failed', reason=f'{type(exc).__name__}: {detail}'[:500])
            found = {}
        for item in fallback:
            tid, i = item['key'].rsplit('@', 1)
            detection = found.get(item['key']) or {}
            if isinstance(detection, list):  # older image-only runners return the landmark array directly
                detection = {'landmarks': detection}
            landmarks = detection.get('landmarks')
            if not landmarks:
                row = {'status': 'mediapipe_failed' if diagnostic['status'] == 'failed' else 'no_detection'}
            elif detection.get('world'):
                row = {'status': 'observed', 'source': 'mediapipe_3d', 'parts': mediapipe_pose(detection['world'], landmarks)}
            else:
                row = {'status': 'observed', 'source': 'mediapipe_2d', 'parts': image_pose(landmarks)}
            if item.get('body_status'):
                row['sam3d_body'] = item['body_status']   # why SAM 3D Body was not used on this frame
            if item.get('evidence'):
                row['projection_evidence'] = item['evidence']
            out[tid][int(i)] = row
    summary = {}
    for tid in track_ids:
        values = out[tid].values()
        states = Counter(v['status'] for v in values)
        sources = Counter(v['source'] for v in values if v.get('source'))
        summary[tid] = {'source': next(iter(sources)) if len(sources) == 1 else (sorted(sources) or None),
                        'sources': dict(sources), 'posed_frames': states.pop('observed', 0),
                        'without_pose': dict(states)}
    provenance = {'routes_report': routes['report'], 'routes_reports': routes['routes_reports'],
                  'windows': routes['windows'], 'original_index_interval': routes['original_index_interval'],
                  'cut_indices': routes['cut_indices']}
    from spatial_harness.previs.pose_report_cache import route_hashes, write_readonly
    provenance.update(source_sha256=routes['source_sha256'], mediapipe=diagnostic)
    if cache_key is not None:
        provenance.update(cache_key=cache_key, routes_sha256=route_hashes(ws, provenance))
    payload = json.dumps({
        **provenance,
        'parts': 'previs_person part directions, proximal to distal; chest_front and head_front are the facing directions, spine_up runs hips to shoulders',
        'coordinates': {'sam3d_body': "camera: that frame's OpenCV camera (x right, y down, z forward); world: shared "
                                      'reconstruction world (glTF axes, not gravity aligned)',
                        'mediapipe_3d': 'camera: approximate camera directions (x right, y down, z away), from hip-relative '
                                        'world landmarks in metres. Less accurate than SAM 3D Body.',
                        'mediapipe_2d': 'image: original-frame image plane, x right and y down; no depth'},
        'use': 'Candidate limb directions for posing. Check beats, contacts and occluded limbs in the original; '
               'SAM 3D Body still estimates hidden limbs.',
        'projection_evidence_version': 1,
        'projection_evidence_guide': 'MHR70 joint xy in mask-grid pixels. Shoulders L/R: 5/6; hips L/R: 9/10. '
                                     'mask_supported_2d means every contributing projection is in this person mask. '
                                     'Depth and self-occlusion remain unverified. Inferred parts use model completion.',
        'tracks': summary, 'frames': {tid: {str(k): v for k, v in sorted(f.items())} for tid, f in out.items()}},
        allow_nan=False).encode()
    digest = hashlib.sha256(payload).hexdigest()
    report = ws.path(f'work/motion-observations/poses-{digest}.json')
    write_readonly(report, payload)
    return {'report': str(report.relative_to(ws.root)), **provenance, 'tracks': summary}
