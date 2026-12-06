"""Compare exported standard figures to independent body observations in torso coordinates."""
import hashlib
import json
from pathlib import Path

import numpy as np

from spatial_harness.previs.video_actor_poses import MHR, body_pose, projection_evidence


def _rotate(q, v):
    xyz = q[:3]
    return v + 2 * np.cross(xyz, np.cross(xyz, v) + q[3] * v)


def pose_issues(ws, doc, accessor):
    manifest = ws.path('evidence/reconstruction/body/manifest.json')
    if not manifest.is_file():
        return []
    nodes = doc['nodes']
    rotations = {}
    for clip in doc.get('animations', []):
        for channel in clip['channels']:
            target = channel['target']
            if target['path'] == 'rotation':
                sampler = clip['samplers'][channel['sampler']]
                values = accessor(sampler['output'])
                if sampler.get('interpolation') == 'CUBICSPLINE':
                    values = values[1::3]
                rotations[target['node']] = (accessor(sampler['input']).ravel(), values)

    def rotation(i, t):
        if i not in rotations:
            return np.array(nodes[i].get('rotation', [0, 0, 0, 1]))
        ts, qs = rotations[i]
        hi = int(np.searchsorted(ts, t))
        if hi == 0 or hi == len(ts):
            return qs[min(hi, len(ts)-1)]
        a, b = qs[hi-1], qs[hi]
        if a.dot(b) < 0:
            b = -b
        q = a + (b-a) * ((t-ts[hi-1]) / (ts[hi]-ts[hi-1]))
        return q / np.linalg.norm(q)

    issues = []
    actors = {e.get('pooh_pose_track') or e.get('asset_id'): n for n in nodes
              if (e := n.get('extras', {})).get('pooh_actor')}
    for track, ref in json.loads(manifest.read_text()).get('tracks', {}).items():
        if not ref:
            continue
        records = {str(r.get('source_frame_index', r['frame_index'])): r
                   for r in json.loads((manifest.parent.parent / ref).read_text())['frames']
                   if r.get('status') == 'estimated'}
        if not records:
            continue
        actor = actors.get(track, {})
        meta = actor.get('extras', {})
        if 'pooh_pose_report' not in meta and all(r.get('torso_keypoints_in_mask', 4) < 4 for r in records.values()):
            continue  # Historical scenes had no receipt at all for crops.
        name = meta.get('asset_label', track)
        try:
            path = ws.path('work/motion-observations') / Path(meta['pooh_pose_report']).name
            raw = path.read_bytes()
            if hashlib.sha256(raw).hexdigest() != meta['pooh_pose_sha256']:
                raise ValueError('报告校验码不一致')
            report = json.loads(raw)
            if not report.get('projection_evidence_version') and all(
                    r.get('torso_keypoints_in_mask', 4) < 4 for r in records.values()):
                continue
            frames = report['frames'][track]
            routes = json.loads(ws.path(report['routes_report']).read_text())['frames']
            evidence_by_frame = {}
            for route in routes:
                index = str(route['source_index'])
                observed = route['tracks'].get(track, {})
                record = records.get(index)
                if (observed.get('status') != 'observed' or not record
                        or record.get('mask', observed.get('mask')) != observed.get('mask')):
                    continue
                evidence = None
                if report.get('projection_evidence_version') and record.get('keypoints_2d') is not None:
                    evidence = projection_evidence(record, manifest.parent.parent / observed['mask'])
                evidence_by_frame[index] = evidence
                supported = ('mask_supported_2d' in evidence['parts'].values() if evidence
                             else record.get('torso_keypoints_in_mask', 4) >= 4)
                if supported != (frames.get(index, {}).get('source') == 'sam3d_body'):
                    raise ValueError(f'报告与原片第 {index} 帧的姿态证据不符')
                if evidence and frames[index].get('projection_evidence', {}).get('parts') != evidence['parts']:
                    raise ValueError(f'第 {index} 帧的部位证据与原片掩码不符')
            if not any(row.get('source') == 'sam3d_body' for row in frames.values()):
                continue
            times = json.loads(meta['pooh_pose_times'])
            counts = meta['pooh_pose_key_counts']
            parts = {nodes[i].get('extras', {}).get('pooh_previs_part'): i for i in actor['children']}
            problems = {}
            expected = dict.fromkeys(MHR, 0)
            for index, row in frames.items():
                if row.get('source') != 'sam3d_body' or row.get('status') != 'observed':
                    continue
                evidence = evidence_by_frame[index]
                directions = body_pose(records[index]['keypoints_camera'], evidence=evidence)
                basis = None
                if directions['chest_front'] and directions['spine_up']:
                    front = np.array(directions['chest_front']['camera'], float)
                    front /= np.linalg.norm(front)
                    up = np.array(directions['spine_up']['camera'], float)
                    up -= front * front.dot(up)
                    if np.linalg.norm(up) >= 1e-6:
                        up /= np.linalg.norm(up)
                        basis = np.array([np.cross(front, up), up, -front])
                if basis is None and not evidence:
                    continue
                t = times[index]
                chest = rotation(parts['chest'], t)
                for key in MHR:
                    if not directions[key]:
                        continue
                    chain = ('upper_arm', 'forearm', 'hand') if key.startswith(('upper_arm','forearm','hand')) else ('thigh','shin','foot')
                    segment, side = key.rsplit('_', 1)
                    if any(not directions[f'{p}_{side}'] for p in chain[:chain.index(segment)]):
                        continue
                    expected[key] += 1
                    if basis is None or (evidence and (evidence['parts'][key] == 'inferred'
                                                       or evidence['parts']['spine_up'] == 'inferred')):
                        continue
                    local = [0, 0, -1] if segment == 'foot' else [0, -1, 0]
                    actual = _rotate(rotation(parts[key], t), np.array(local))
                    wanted = _rotate(chest, basis @ directions[key]['camera'])
                    # Allow small contact refinements and quantization.
                    if not actual.dot(wanted) >= np.cos(np.deg2rad(10)):
                        problems[key] = problems.get(key, 0) + 1
            if counts != expected:
                raise ValueError('四肢关键帧计数与观测不符')
            if problems:
                raise ValueError('四肢方向偏离观测超过 10°（帧数）' + str(problems))
        except (OSError, KeyError, ValueError, TypeError) as error:
            issues.append({'type': 'previs_pose_evidence', 'objects': [name],
                           'text': f'「{name}」无法核对 SAM 3D Body 关键帧：{error}'})
    return issues
