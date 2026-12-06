"""Common-sense checks on a candidate GLB and optional source-camera layout evidence.

The scene is read as mesh pieces in world space (glTF, Y up, metres assumed). Large flat pieces are ground (paths,
meadows, floors). The other pieces are grouped by what touches what, so a person's parts or a fence's rails and posts
form one group, and each group is checked against the ground under it:

- floating: its lowest point is clearly above the ground under it and it rests on nothing else;
- sunk: it goes clearly into the ground (thin upright pieces such as posts may be planted);
- ground steps: two ground pieces that meet differ a lot in height where they meet;
- wardrobe left in place while an articulated actor moves, including in a groundless set.

Only the set where the action is is checked: pieces within NEAR metres of a camera in the file (or of the scene's centre
when it has none); far background such as a skyline is left alone. Animated pieces are left out (their rest pose is not
where they stand).

Actor dimensions use the procedural figure's proportions. The requested-object checklist uses
mesh-bearing names and labels in the active scene and records ambiguous matches for review.
"""
from __future__ import annotations

import hashlib
import json
import struct
import subprocess
from pathlib import Path

import numpy as np

from spatial_harness.previs.video_actor_poses import MEDIAPIPE, mediapipe_config

FLOAT = .05      # metres above the ground counted as floating
SINK = .08       # metres into the ground counted as sunk
STEP = .25       # metres between ground pieces counted as a step
TOUCH = .02      # boxes this close touch
NEAR = 40.       # metres from a camera that count as the set


def _matrix(node):
    if 'matrix' in node:
        return np.array(node['matrix'], dtype=float).reshape(4, 4).T
    t = np.array(node.get('translation', [0, 0, 0]), dtype=float)
    x, y, z, w = node.get('rotation', [0, 0, 0, 1])
    s = np.array(node.get('scale', [1, 1, 1]), dtype=float)
    r = np.array([[1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
                  [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
                  [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)]])
    m = np.eye(4); m[:3, :3] = r * s; m[:3, 3] = t
    return m


def _legacy_pose_call(ws):
    """A legacy job kept tool starts in its envelope, outside the candidate's workspace log."""
    branch = ws.root.name == 'branch' and ws.root.parent.parent.name == 'jobs'
    if branch:
        job_files = [ws.root.parent / 'job.json']
    elif ws.path('jobs').is_dir():
        job_files = ws.path('jobs').glob('*/job.json')
    else:
        return False
    digest = None
    for path in job_files:
        if not path.is_file():
            continue
        job = json.loads(path.read_bytes())
        if not branch and job.get('status') != 'accepted':
            continue
        if any(e.get('stage') == 'tool_start' and (e.get('tool') == 'measure_video_actor_poses' or
               e.get('message') == '正在执行：measure_video_actor_poses') for e in job.get('events', [])):
            if branch:
                return True
            from spatial_harness.agent.edit_context import scene_digest
            digest = digest or scene_digest(ws)
            if job.get('candidate_digest') == digest:
                return True
    return False


def _missing_pose_reports(ws):
    tool = 'measure_video_actor_poses'
    requests = {}
    ledger = ws.path('logs/events.jsonl')
    if ledger.is_file():
        with ledger.open('rb') as stream:
            for line in stream:
                if b'measure_video_actor_poses' not in line:
                    continue
                try:
                    row = json.loads(line)
                except ValueError:
                    continue
                if row.get('tool') != tool and row.get('message') != '正在执行：' + tool:
                    continue
                if row.get('event', row.get('stage')) not in ('tool_start', 'tool_finish'):
                    continue
                scope = (tuple(sorted(row.get('track_ids', []))), row.get('start_index', 0), row.get('stop_index'))
                paths = requests.setdefault(scope, set())
                if row.get('report'):
                    paths.add(row['report'])
    folder = ws.path('work/motion-observations')
    files = {str(p.relative_to(ws.root)) for p in folder.glob('poses-*.json') if p.is_file()}
    if not requests and not files and _legacy_pose_call(ws):
        requests[((), 0, None)] = set()
    missing = {scope for scope, paths in requests.items() if not paths & files}
    if files:
        missing.discard(((), 0, None))  # Name-only calls in older logs have no track or interval to match.
    if missing and files:
        # A retry can cover a narrower failed request, or generate a report via the Python API.
        manifest = ws.path('evidence/reconstruction/manifest.json')
        data = json.loads(manifest.read_bytes()) if manifest.is_file() else {}
        source_count = (data.get('sampling') or {}).get('source_frame_count')
        for path in files:
            try:
                report = json.loads(ws.path(path).read_bytes())
                a, b = report['original_index_interval']
                tracks = report['tracks'].keys()
            except (OSError, ValueError, KeyError, TypeError, AttributeError):
                continue
            for scope in missing.copy():
                ids, start, stop = scope
                end = source_count if stop is None else stop
                if set(ids) <= tracks and a <= start and end is not None and end <= b:
                    missing.remove(scope)
            if not missing:
                break
    return [{'type': 'pose_report_missing', 'objects': list(ids), 'track_ids': list(ids),
             'original_index_interval': [start, stop],
             'text': '已调用 measure_video_actor_poses，但工作区缺少对应的 poses-*.json 姿态报告。'}
            for ids, start, stop in requests if (ids, start, stop) in missing]


def _actor_track(actor, known):
    meta = actor['extras']
    track = meta.get('pooh_pose_track') or meta.get('asset_id') or actor.get('name', '').removesuffix('__carrier')
    if isinstance(track, str) and track not in known and not meta.get('pooh_pose_track'):
        matches = [tid for tid in known if track.endswith('-' + tid)]
        if len(matches) == 1:
            return matches[0]
    return track


def pending_pose_follow(ws):
    """Existing exported carriers with a known person track and no measured performance."""
    base = ws.path('evidence/reconstruction')
    path = ws.path('work/scene.glb')
    if not path.is_file() or not (base/'manifest.json').is_file():
        return []
    from spatial_harness.reconstruction.body_pass import person_tracks
    manifest = json.loads((base/'manifest.json').read_bytes())
    people = {o['id'] for o in person_tracks(manifest)}
    if not mediapipe_config():
        body = base/'body/manifest.json'
        people.intersection_update(json.loads(body.read_bytes())['tracks'] if body.is_file() else ())
    if not people:
        return []
    with path.open('rb') as stream:
        doc = glb_document(stream)
    pending = []
    stack = list(doc['scenes'][doc.get('scene', 0)].get('nodes', []))
    while stack:
        obj = doc['nodes'][stack.pop()]
        stack.extend(obj.get('children', []))
        meta = obj.get('extras') or {}
        if meta.get('pooh_actor') and not meta.get('pooh_follow_frames'):
            track = _actor_track(obj, people)
            if track in people:
                pending.append({'carrier': obj.get('name'), 'track': track})
    return pending


def _follow_issues(ws, actors):
    base = ws.path('evidence/reconstruction')
    if not ((base / 'body/manifest.json').is_file() or mediapipe_config()):
        return []
    issues = _missing_pose_reports(ws)
    if not actors:
        return issues
    observed = {}
    manifest = base / 'manifest.json'
    if manifest.is_file():
        for obj in json.loads(manifest.read_bytes()).get('objects', []):
            indices = {f.get('source_frame_index', f.get('frame_index')) for f in obj.get('frames', []) if f.get('mask')}
            observed[obj['id']] = len(indices - {None})
    for actor in actors:
        meta = actor['extras']
        track = _actor_track(actor, observed)
        name = meta.get('asset_label') or track
        total = meta.get('pooh_follow_frames')
        observed_frames = max(observed.get(track, 0), total if type(total) is int else 0)
        if 'pooh_pose_report_sha256' in meta or total is not None:
            try:
                path = Path(meta['pooh_pose_report'])
                if path.is_absolute():
                    raise ValueError('报告路径必须相对于工作区')
                raw = ws.path(str(path)).read_bytes()
                if hashlib.sha256(raw).hexdigest() != meta.get('pooh_pose_report_sha256'):
                    raise ValueError('报告与导出时的 SHA-256 不一致')
                rows = json.loads(raw)['frames'][track]
                observed_frames = max(observed_frames, sum(row.get('status') == 'observed' for row in rows.values()))
            except (OSError, ValueError, KeyError, TypeError) as error:
                issues.append({'type': 'pose_report_modified', 'objects': [name], 'track': track,
                               'text': f'「{name}」姿态报告校验失败：{error}'})
        try:
            counts = json.loads(meta.get('pooh_follow_limb_frames', '{}'))
        except (TypeError, ValueError):
            counts = {}
        if not isinstance(counts, dict):
            counts = {}
        missing = [p for p in MEDIAPIPE if type(counts.get(p)) is not int or counts[p] * 2 < observed_frames]
        if type(total) is not int or total < 0 or (observed_frames and total == 0):
            missing = list(MEDIAPIPE)
        if missing:
            coverage = (f'有 {observed_frames} 帧人物观测' if track in observed or observed_frames
                        else '尚无对应轨迹的观测帧数')
            issues.append({'type': 'pose_not_followed', 'objects': [name], 'track': track, 'missing_parts': missing,
                           'observed_frames': observed_frames, 'follow_frames': total,
                           'text': f'「{name}」{coverage}，以下部件的姿态关键帧缺失或不足一半：' + '、'.join(missing)})
    return issues


def glb_document(stream):
    header = stream.read(20)
    if len(header) != 20 or header[:4] != b'glTF' or header[16:] != b'JSON':
        raise ValueError('Expected a GLB with a JSON chunk')
    return json.loads(stream.read(struct.unpack_from('<I', header, 12)[0]))


def read_pieces(path, cameras=None, motion_issues=None, *, expected_people=None, pose_workspace=None,
                request_text=None, checklist=None):
    """Every still mesh node as (name, path of names, triangles [n,3,3] in world space); camera positions go to `cameras`."""
    with Path(path).open('rb') as stream:
        j = glb_document(stream)
        chunk = stream.read(8)
        blob = stream.read(struct.unpack_from('<I', chunk)[0]) if chunk else b''
    dtypes = {5120: np.int8, 5121: np.uint8, 5122: np.int16, 5123: np.uint16, 5125: np.uint32, 5126: np.float32}
    width = {'SCALAR': 1, 'VEC2': 2, 'VEC3': 3, 'VEC4': 4}

    def accessor(i):
        a = j['accessors'][i]
        if 'bufferView' not in a:
            return np.zeros((a['count'], width[a['type']]))
        v = j['bufferViews'][a['bufferView']]
        dt = np.dtype(dtypes[a['componentType']])
        k = width[a['type']]
        start = v.get('byteOffset', 0) + a.get('byteOffset', 0)
        stride = v.get('byteStride') or dt.itemsize * k
        out = np.ndarray((a['count'], k), dtype=dt, buffer=blob, offset=start, strides=(stride, dt.itemsize))
        return np.array(out, dtype=float)

    if motion_issues is not None:
        from spatial_harness.previs.previs_wardrobe_sanity import stationary_wardrobe
        motion_issues.extend(stationary_wardrobe(j, accessor, _matrix))

    pieces = []
    actors = []
    world_matrices = {}
    moving = {c['target'].get('node') for a in j.get('animations', []) for c in a.get('channels', [])}

    def walk(i, parent, names, animated=False):
        node = j['nodes'][i]
        if pose_workspace is not None and node.get('extras', {}).get('pooh_actor'):
            actors.append(node)
        world = parent @ _matrix(node)
        world_matrices[i] = world
        here = names + [node.get('name', f'node {i}')]
        animated = animated or i in moving
        if 'camera' in node and cameras is not None:
            cameras.append(world[:3, 3].copy())
        if 'mesh' in node and 'skin' not in node and not animated:   # posed or animated meshes: left out
            tris = []
            for prim in j['meshes'][node['mesh']]['primitives']:
                if prim.get('mode', 4) != 4 or 'POSITION' not in prim['attributes']:
                    continue
                p = accessor(prim['attributes']['POSITION'])
                p = p @ world[:3, :3].T + world[:3, 3]
                idx = accessor(prim['indices']).astype(int).ravel() if 'indices' in prim else np.arange(len(p))
                idx = idx[:len(idx) - len(idx) % 3]
                tris.append(p[idx].reshape(-1, 3, 3))
            if tris:
                pieces.append((here[-1], here, np.concatenate(tris)))
        for c in node.get('children', []):
            walk(c, world, here, animated)

    scene = j['scenes'][j.get('scene', 0)]
    for r in scene['nodes']:
        walk(r, np.eye(4), [])
    if motion_issues is not None:
        from spatial_harness.previs.previs_people import check_people
        motion_issues.extend(check_people(j, expected_people, accessor=accessor, world=world_matrices))
    if motion_issues is not None and pose_workspace is not None:
        motion_issues[:0] = _follow_issues(pose_workspace, actors)
        if expected_people is not None or actors:
            from spatial_harness.previs.previs_pose_sanity import pose_issues
            motion_issues.extend(pose_issues(pose_workspace, j, accessor))
        if len(actors) >= 2 and pose_workspace.path('work/scene.blend').is_file():
            from spatial_harness.previs.actor_core_sanity import actor_core_issues
            motion_issues[:0] = actor_core_issues(pose_workspace)
    if request_text and checklist is not None:
        from spatial_harness.scene.requested_objects import audit
        checklist.extend(audit(j, request_text))
    return pieces


class _Heights:
    """Highest triangle under a point, for a set of triangles binned on x/z."""

    def __init__(self, tris, bins=64):
        self.tris = tris
        lo, hi = tris[:, :, [0, 2]].min((0, 1)), tris[:, :, [0, 2]].max((0, 1))
        self.lo, self.size, self.n = lo, np.maximum(hi - lo, 1e-9) / bins, bins
        tlo, thi = tris[:, :, [0, 2]].min(1), tris[:, :, [0, 2]].max(1)
        a, b = self._cell(tlo), self._cell(thi)
        self.cells = {}
        for t, (x0, z0), (x1, z1) in zip(range(len(tris)), a, b):
            for x in range(x0, x1 + 1):
                for z in range(z0, z1 + 1):
                    self.cells.setdefault((x, z), []).append(t)

    def _cell(self, xz):
        return np.clip(((np.asarray(xz) - self.lo) / self.size).astype(int), 0, self.n - 1)

    def at(self, x, z, below=np.inf):
        """Height of the highest surface at (x, z) that is not above `below`; None when there is none."""
        if not (self.lo[0] - 1e-6 <= x <= self.lo[0] + self.size[0] * self.n + 1e-6 and
                self.lo[1] - 1e-6 <= z <= self.lo[1] + self.size[1] * self.n + 1e-6):
            return None
        c = tuple(self._cell([x, z]))
        best = None
        for t in self.cells.get(c, []):
            a, b, d = self.tris[t]
            u1, v1, u2, v2 = b[0] - a[0], b[2] - a[2], d[0] - a[0], d[2] - a[2]
            det = u1 * v2 - v1 * u2
            if abs(det) < 1e-14:
                continue
            px, pz = x - a[0], z - a[2]
            s, r = (px * v2 - pz * u2) / det, (u1 * pz - v1 * px) / det
            if s < -1e-6 or r < -1e-6 or s + r > 1 + 1e-6:
                continue
            y = a[1] + s * (b[1] - a[1]) + r * (d[1] - a[1])
            if y <= below + 1e-9 and (best is None or y > best):
                best = y
        return best


def check_candidate(ws, limit=20):
    from spatial_harness.previs.previs_people import source_has_people
    from spatial_harness.scene.white_model import enabled
    expected = source_has_people(ws) if enabled(ws.root) else None
    feedback = ws.path('evidence/feedback.json')
    instruction = json.loads(feedback.read_bytes()).get('instruction') if feedback.is_file() else None
    from spatial_harness.scene.layout_review import current_review
    report = check(ws.path('work/scene.glb'), limit, expected_people=expected, pose_workspace=ws, request_text=instruction)
    issues, layout = current_review(ws)
    if layout:
        report['layout_review'] = layout
    if issues:
        report.update(ok=False,count=report['count']+len(issues),issues=(issues+report['issues'])[:limit])
    from spatial_harness.previs.actor_environment import carriers, check as check_environment
    export = ws.path('work/scene.glb')
    people = carriers(export) if export.is_file() else []
    if people:
        environment = [{'type':'settle_missing','objects':[p.get('name','person')],
                        'text':f"「{p.get('name','person')}」缺少着地记录，请先运行 settle()。"}
                       for p in people if 'pooh_settle_frames' not in p['extras']]
        try:
            audit = check_environment(ws)
            environment.extend(audit['issues'])
            report['actor_environment'] = {k:audit[k] for k in ('report','before_count','after_count','overview','settle_summary')}
            report['actor_environment']['headlines'] = [i['text'] for i in environment[:3]]
        except (OSError, ValueError, TimeoutError, subprocess.SubprocessError) as exc:
            report['actor_environment'] = {'status':'unverified','reason':str(exc),
                                           'headlines':[i['text'] for i in environment[:3]]}
            if report['ok']:
                report['ok'] = None
        if environment:
            report.update(ok=False, count=report['count']+len(environment), issues=(environment+report['issues'])[:limit])
    return report


def check(path, limit=20, *, expected_people=None, pose_workspace=None, request_text=None):
    """Common-sense problems of the scene in `path` (a GLB), most important first, at most `limit`."""
    cams = []
    motion_issues = []
    checklist = []
    pieces = read_pieces(path, cams, motion_issues, expected_people=expected_people, pose_workspace=pose_workspace,
                         request_text=request_text, checklist=checklist)
    def result(geometry_issues, note):
        missing, uncertain = [], []
        for item in checklist:
            name = item['requested']
            if item['status'] == 'missing':
                missing.append({'type': 'requested_object_missing', 'objects': [name],
                                'text': f'缺少要求清单中的「{name}」：导出场景中未找到对应物体。'})
            elif item['status'] == 'needs_review':
                uncertain.append({'type': 'requested_object_unverified', 'objects': [name],
                                  'text': f'「{name}」需人工确认，名称无法核实全部要求。'})
        first = [i for i in motion_issues if i['type'] == 'person_proportions']
        rest = [i for i in motion_issues if i['type'] != 'person_proportions']
        issues = missing + first + rest + geometry_issues + uncertain
        return {'ok': not issues, 'issues': issues[:limit], 'count': len(issues), 'note': note,
                'requested_objects': checklist}
    if pieces:
        centres = np.array([t.reshape(-1, 3).mean(0) for _, _, t in pieces])
        anchors = np.array(cams) if cams else np.median(centres, axis=0)[None]
        near = np.linalg.norm(centres[:, None] - anchors[None], axis=2).min(1) <= NEAR
        pieces = [p for p, ok in zip(pieces, near) if ok]
    if not pieces:
        return result([], 'no static meshes for ground checks')
    boxes = np.array([[t.reshape(-1, 3).min(0), t.reshape(-1, 3).max(0)] for _, _, t in pieces])
    ext = boxes[:, 1] - boxes[:, 0]
    foot = ext[:, 0] * ext[:, 2]
    # Ground: wide, flat pieces (much wider than tall) covering a real share of the scene, whose upward faces cover most
    # of their own footprint (a long rail or a row of windows spans a big box but covers little of it).
    def cover(t):
        n = np.cross(t[:, 1] - t[:, 0], t[:, 2] - t[:, 0]); a = np.linalg.norm(n, axis=1)
        upward = np.abs(n[:, 1]) > .7 * np.maximum(a, 1e-12)
        return float(np.abs(n[upward, 1]).sum() / 2)
    covered = np.array([cover(t) for _, _, t in pieces]) / np.maximum(foot, 1e-9)
    ground = (np.minimum(ext[:, 0], ext[:, 2]) > 4 * np.maximum(ext[:, 1], 1e-3)) & (foot > .02 * foot.max()) & (covered > .5)
    if not ground.any():
        return result([], 'no ground pieces found')
    gtris = np.concatenate([pieces[i][2] for i in np.flatnonzero(ground)])
    up = np.abs(np.cross(gtris[:, 1] - gtris[:, 0], gtris[:, 2] - gtris[:, 0])[:, 1])
    floor = _Heights(gtris[up > 1e-12])
    per_ground = {int(i): _Heights(pieces[i][2]) for i in np.flatnonzero(ground)}
    issues = []

    # Backdrops (a sky dome, a far wall of the world) span most of the scene: not things that stand anywhere.
    span = boxes[:, 1].max(0) - boxes[:, 0].min(0)
    backdrop = ((ext[:, [0, 2]] > .6 * span[[0, 2]]).any(1)) & (ext[:, 1] > .5 * span[1]) & ~ground
    rest = [i for i in range(len(pieces)) if not ground[i] and not backdrop[i]]
    name = lambda i: ' · '.join(pieces[i][1][-2:]) if len(pieces[i][1]) > 1 else pieces[i][0]

    def bottom_of(i):
        pts = pieces[i][2].reshape(-1, 3)
        b = pts[pts[:, 1] <= boxes[i, 0, 1] + .02]
        return float(b[:, 0].mean()), float(b[:, 2].mean())

    # Sinking, piece by piece: what goes into the ground under it (thin upright pieces such as posts may be planted).
    worst = {}
    for i in rest:
        x, z = bottom_of(i)
        g = floor.at(x, z, below=boxes[i, 1, 1])
        if g is not None and g-boxes[i,0,1] > SINK and len(pieces[i][1]) > 1:
            # A wide tabletop can qualify as a horizontal support. Its own legs meet its
            # underside; judge their feet against the other surfaces beneath the assembly.
            parent_path = pieces[i][1][:-1]
            overhead = {j for j in per_ground if pieces[j][1][:-1] == parent_path
                        and boxes[j,0,1] > boxes[i,0,1]+SINK and boxes[i,1,1] <= boxes[j,1,1]+TOUCH}
            if overhead:
                levels = [patch.at(x,z,below=boxes[i,1,1]) for j,patch in per_ground.items() if j not in overhead]
                g = max((h for h in levels if h is not None),default=None)
        if g is None:
            continue
        gap = boxes[i, 0, 1] - g
        thin = max(ext[i, 0], ext[i, 2]) < .5 * ext[i, 1]
        top = pieces[i][1][0]
        if gap < -SINK and not thin and (top not in worst or -gap > worst[top]['metres']):
            worst[top] = {'type': 'sunk', 'objects': [name(i)], 'metres': round(float(-gap), 2), 'at': [round(x, 2), round(float(g), 2), round(z, 2)],
                          'text': f'「{name(i)}」陷进地面 {-gap:.2f} m'}
    issues += worst.values()

    # Floating: groups of touching pieces whose lowest point is above the ground under it, resting on nothing.
    parent = {i: i for i in rest}

    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]; i = parent[i]
        return i
    for a_i, a in enumerate(rest):
        for b in rest[a_i + 1:]:
            if np.all(boxes[a, 0] <= boxes[b, 1] + TOUCH) and np.all(boxes[b, 0] <= boxes[a, 1] + TOUCH):
                parent[find(a)] = find(b)
    groups = {}
    for i in rest:
        groups.setdefault(find(i), []).append(i)

    def label(ids):
        tops = sorted({pieces[i][1][0] for i in ids})
        return tops[0] if len(tops) == 1 else '、'.join(tops[:3]) + (' 等' if len(tops) > 3 else '')

    for ids in groups.values():
        lowest = min(ids, key=lambda i: boxes[i, 0, 1])
        x, z = bottom_of(lowest)
        g = floor.at(x, z, below=boxes[ids, 1, 1].max())
        if g is None:
            continue
        gap = boxes[lowest, 0, 1] - g
        if gap > FLOAT:
            issues.append({'type': 'floating', 'objects': [label(ids)], 'metres': round(float(gap), 2), 'at': [round(x, 2), round(float(g), 2), round(z, 2)],
                           'text': f'「{label(ids)}」悬空 {gap:.2f} m，下面没有支撑'})

    # Ground pieces that meet: compare their heights along the shared edge.
    gids = list(per_ground)
    for a_i, a in enumerate(gids):
        for b in gids[a_i + 1:]:
            ov_lo = np.maximum(boxes[a, 0, [0, 2]], boxes[b, 0, [0, 2]]) - .3
            ov_hi = np.minimum(boxes[a, 1, [0, 2]], boxes[b, 1, [0, 2]]) + .3
            if np.any(ov_lo > ov_hi):
                continue
            worst, where = 0.0, None
            for x in np.linspace(ov_lo[0], ov_hi[0], 12):
                for z in np.linspace(ov_lo[1], ov_hi[1], 12):
                    ha = [per_ground[a].at(x + dx, z + dz) for dx, dz in ((0, 0), (.25, 0), (-.25, 0), (0, .25), (0, -.25))]
                    hb = [per_ground[b].at(x + dx, z + dz) for dx, dz in ((0, 0), (.25, 0), (-.25, 0), (0, .25), (0, -.25))]
                    ha, hb = [h for h in ha if h is not None], [h for h in hb if h is not None]
                    if ha and hb:
                        d = max(ha) - max(hb)
                        if abs(d) > abs(worst):
                            worst, where = d, (x, z)
            if abs(worst) > STEP:
                hi_, lo_ = (pieces[a][0], pieces[b][0]) if worst > 0 else (pieces[b][0], pieces[a][0])
                issues.append({'type': 'ground_step', 'objects': [hi_, lo_], 'metres': round(abs(float(worst)), 2),
                               'at': [round(float(where[0]), 2), None, round(float(where[1]), 2)],
                               'text': f'地面不连贯：「{hi_}」比相邻的「{lo_}」高 {abs(worst):.2f} m'})

    order = {'floating': 0, 'ground_step': 1, 'sunk': 2}
    issues.sort(key=lambda x: (order[x['type']], -(x['metres'] or 0)))
    return result(issues, f'Ground checks assume metres (glTF, Y up); only within {NEAR:.0f} m of a camera.')


if __name__ == '__main__':
    import sys
    print(json.dumps(check(sys.argv[1]), ensure_ascii=False, indent=1))
