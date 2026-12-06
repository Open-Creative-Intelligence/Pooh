"""Torso facing from SAM 3D Body keypoints, in the same view-yaw terms as previs_facing.

SAM 3D Body works on one image at a time. Its keypoints (plus pred_cam_t) are in that frame's OpenCV
camera: x right, y down, z forward. The torso front comes from the shoulders and hips only, which stay
readable when hands and feet do not. A per-frame estimate can jump to the mirrored front/back answer;
such frames are flagged for the original rather than averaged away, and smoothing never crosses a cut.
"""
import json
import math

import numpy as np
from PIL import Image

# MHR70 indices (sam_3d_body/metadata/mhr70.py). Left and right are the person's own.
KEYPOINTS = {'nose': 0, 'left_ear': 3, 'right_ear': 4, 'left_shoulder': 5, 'right_shoulder': 6,
             'left_hip': 9, 'right_hip': 10}
FLIP_DEGREES = 120      # further than this from the neighbours' mean front: suspected front/back mirror
NEIGHBOURS = 3          # frames each side that vote on the neighbours' mean
SMOOTH_SIGMA = 1.0      # frames; a light pass that keeps a turn's timing


def _unit(v):
    v = np.asarray(v, float)
    n = np.linalg.norm(v)
    return v / n if n > 1e-9 and np.isfinite(n) else None


def torso_front(points):
    """Front of the torso from named camera-space points. None when the torso is edge-on or degenerate.

    The person's left and up span the torso plane; front = left x up in any right-handed frame."""
    try:
        ls, rs, lh, rh = (np.asarray(points[k], float) for k in ('left_shoulder', 'right_shoulder', 'left_hip', 'right_hip'))
    except (KeyError, TypeError, ValueError):
        return None
    up = _unit((ls + rs) / 2 - (lh + rh) / 2)
    left = (ls - rs) + (lh - rh)
    if up is None:
        return None
    left = _unit(left - left.dot(up) * up)
    if left is None:
        return None
    return _unit(np.cross(left, up))


def body_centre(points):
    try:
        return np.mean([np.asarray(points[k], float) for k in ('left_shoulder', 'right_shoulder', 'left_hip', 'right_hip')], axis=0)
    except (KeyError, TypeError, ValueError):
        return None


def view_angles(front, body):
    """previs_facing convention: 0 faces the lens, positive turns to screen right. Camera at the origin, OpenCV axes."""
    toward = _unit(-np.asarray(body, float))
    if toward is None or front is None:
        return None, None
    right = _unit(np.cross([0., -1., 0.], toward))
    if right is None:
        return None, None
    up = np.cross(toward, right)
    x, z = float(front.dot(right)), float(front.dot(toward))
    horizontal = math.hypot(x, z)
    yaw = math.degrees(math.atan2(x, z)) if horizontal > 1e-6 else None
    return yaw, math.degrees(math.atan2(float(front.dot(up)), horizontal))


def _angle(a, b):
    return math.degrees(math.acos(max(-1., min(1., float(a.dot(b))))))


def facing_track(frames, cuts=()):
    """frames: ordered dicts {source_index, points (named camera points) | None, world_to_camera (4x4) | None}.

    Fronts are compared and smoothed in the shared reconstruction world when every frame has a camera,
    so a panning camera does not read as a turn; otherwise in camera space. Returns one row per frame."""
    cuts = set(cuts)
    rotations = [np.asarray(f['world_to_camera'], float)[:3, :3] if f.get('world_to_camera') is not None else None for f in frames]
    in_world = all(r is not None for f, r in zip(frames, rotations) if f.get('points'))
    raw, centres = [], []
    for f, r in zip(frames, rotations):
        points = f.get('points')
        front = torso_front(points) if points else None
        centres.append(body_centre(points) if points else None)
        raw.append(None if front is None else (r.T @ front if in_world else front))
    segment, current = [], 0
    for f in frames:
        current += f['source_index'] in cuts
        segment.append(current)
    n = len(frames)
    flags = [None] * n
    for i in range(n):
        if raw[i] is None:
            continue
        near = [raw[j] for j in range(max(0, i - NEIGHBOURS), min(n, i + NEIGHBOURS + 1))
                if j != i and raw[j] is not None and segment[j] == segment[i]]
        mean = _unit(np.sum(near, axis=0)) if len(near) >= 2 else None
        if mean is not None and _angle(raw[i], mean) > FLIP_DEGREES:
            flags[i] = 'suspected_flip'
    rows = []
    for i, f in enumerate(frames):
        row = {'source_index': f['source_index']}
        if raw[i] is None:
            rows.append({**row, 'status': 'no_estimate' if not f.get('points') else 'edge_on_or_degenerate'})
            continue
        weights = []
        for j in range(max(0, i - 3), min(n, i + 4)):
            if raw[j] is not None and flags[j] is None and segment[j] == segment[i]:
                weights.append((math.exp(-.5 * ((j - i) / SMOOTH_SIGMA) ** 2), raw[j]))
        smooth = _unit(sum(w * v for w, v in weights)) if weights else None
        to_camera = rotations[i] if in_world else np.eye(3)
        yaw, elevation = view_angles(to_camera @ raw[i], centres[i])
        smooth_yaw = view_angles(to_camera @ smooth, centres[i])[0] if smooth is not None else None
        rows.append({**row, 'status': flags[i] or 'observed',
                     'raw_view_yaw_deg': None if yaw is None else round(yaw, 1),
                     'view_elevation_deg': None if elevation is None else round(elevation, 1),
                     'view_yaw_deg': None if smooth_yaw is None else round(smooth_yaw, 1),
                     'front': [round(float(v), 4) for v in raw[i]],
                     'front_space': 'reconstruction_world' if in_world else 'camera'})
    return rows


def sector(yaw):
    """Nearest previs_timeline facing sector for a view yaw."""
    from spatial_harness.previs.previs_timeline import FACING_SECTORS
    return None if yaw is None else FACING_SECTORS[round((yaw % 360) / 45) % 8]


def shoulder_hint(record, mask_file):
    """A provisional chest direction for upright people with two supported shoulders and occluded hips.
    Camera up is an assumption. Veto substantial roll or disagreement with the estimated torso plane.
    Keep this single-frame hint separate from measured/smoothed yaw and head orientation.
    """
    xy = np.asarray(record.get('keypoints_2d', []), float)
    residual = record.get('reprojection_median_px')
    if xy.ndim != 2 or xy.shape[1] != 2 or len(xy) <= KEYPOINTS['right_hip'] or residual is None:
        return None
    pair = xy[[KEYPOINTS['left_shoulder'], KEYPOINTS['right_shoulder']]]
    if not np.isfinite(pair).all() or not math.isfinite(residual) or residual < 0:
        return None
    span = np.linalg.norm(pair[0] - pair[1])
    if span < 4 or residual > min(2., .1 * span):
        return None
    with Image.open(mask_file) as image:
        mask = np.asarray(image) > 0
    if mask.ndim != 2 or not all(0 <= x < mask.shape[1] and 0 <= y < mask.shape[0] and mask[y, x]
                                 for x, y in np.rint(pair).astype(int)):
        return None
    points = record.get('points', {})
    if not all(k in points and np.asarray(points[k]).shape == (3,) and np.isfinite(points[k]).all()
               for k in ('left_shoulder', 'right_shoulder', 'left_hip', 'right_hip')):
        return None
    shoulders = np.asarray([points['left_shoulder'], points['right_shoulder']], float)
    axis = _unit(shoulders[0] - shoulders[1])
    if axis is None or abs(axis[1]) > .5 or np.any(shoulders[:, 2] <= 0):
        return None
    front = _unit(np.cross(axis, [0., -1., 0.]))
    centre = shoulders.mean(axis=0)
    yaw, _ = view_angles(front, centre)
    torso_yaw, _ = view_angles(torso_front(points), centre)
    if yaw is None or torso_yaw is None or abs((yaw - torso_yaw + 180) % 360 - 180) > 22.5:
        return None
    return round(yaw, 1)


def torso_facing(ws, source_file, track_ids, observed, start, stop, cuts, verified):
    """SAM 3D Body torso facing per original frame, when the bundle carries body observations.

    verified: {track: {source_index: mask path}} for frames whose route value passed every check (decoder PTS,
    pixel registration, mask time, non-empty mask). Only those frames feed facing, and only when the estimate was
    conditioned on that same mask; every other frame says why it has no facing. Values are candidates for posing."""
    if not ws.path('evidence/reconstruction/body/manifest.json').is_file():
        return {'rows': {}, 'summary': {'status': 'unavailable', 'note': 'No SAM 3D Body observations in this reconstruction'}}
    body = json.loads(source_file('body/manifest.json').read_text())
    rows, summary = {}, {'status': 'measured', 'model': body.get('model'),
                         'convention': 'view_yaw_deg: 0 faces the lens, positive turns to screen right (previs_facing); '
                                       'raw_view_yaw_deg is the single-frame value, view_yaw_deg is lightly smoothed within a shot',
                         'use': 'Candidate chest yaw only; check suspected_flip frames, beats and occlusions in the original.',
                         'tracks': {}}
    for tid in track_ids:
        ref = body['tracks'].get(tid)
        if not ref:
            summary['tracks'][tid] = {'status': 'not_estimated'}
            continue
        records = {r['frame_index']: r for r in json.loads(source_file(ref).read_text())['frames'] if r.get('status') == 'estimated'}
        frames, held, hints = [], {}, {}
        for i in range(start, stop):
            frame = observed.get(i)
            record = records.get(frame['index']) if frame else None
            reason = None
            if record is None:
                pass
            elif record.get('source_frame_index', i) != i:
                reason = 'body_frame_mismatch'
            elif record.get('source_pts_seconds') is not None and (
                    not isinstance(record['source_pts_seconds'], (int, float))
                    or not isinstance(frame.get('source_pts_seconds'), (int, float))
                    or not math.isclose(record['source_pts_seconds'], frame['source_pts_seconds'], rel_tol=0., abs_tol=1e-5)):
                reason = 'body_pts_mismatch'
            elif i not in verified.get(tid, {}):
                reason = 'route_not_verified'      # registration, PTS or mask time failed for this frame
            elif record.get('mask') is not None and record['mask'] != verified[tid][i]:
                reason = 'different_mask'
            elif record.get('torso_keypoints_in_mask', 4) < 4:
                reason = 'torso_outside_mask'      # shoulders or hips guessed beyond the visible person
                if record.get('mask') and record.get('keypoints_2d'):
                    hint = shoulder_hint(record, source_file(verified[tid][i]))
                    if hint is not None:
                        hints[i] = hint
            if reason:
                held[i] = reason
                record = None
            frames.append({'source_index': i, 'points': record['points'] if record else None,
                           'world_to_camera': frame['calibration'].get('world_to_camera') if frame else None})
        track = facing_track(frames, cuts)
        for r in track:
            if r['source_index'] in held:
                r['status'] = held[r['source_index']]
            if r['source_index'] in hints:
                r['shoulder_candidate_yaw_deg'] = hints[r['source_index']]
        measured = [r['source_index'] for r in track if r['status'] == 'observed']
        def examples(indices):
            return list(dict.fromkeys(indices[i] for i in (0, len(indices)//2, -1))) if indices else []
        rows[tid] = {r['source_index']: r for r in track}
        summary['tracks'][tid] = {
            'estimated_frames': sum(r['status'] in ('observed', 'suspected_flip') for r in track),
            'shoulder_candidates': len(hints),
            'review_source_indices': {'observed': examples(measured), 'shoulders_only': examples(list(hints))},
            'withheld_frames': {k: sum(v == k for v in held.values()) for k in sorted(set(held.values()))},
            'suspected_flips': [r['source_index'] for r in track if r['status'] == 'suspected_flip'],
            'front_space': next((r['front_space'] for r in track if 'front_space' in r), None)}
    return {'rows': rows, 'summary': summary}
