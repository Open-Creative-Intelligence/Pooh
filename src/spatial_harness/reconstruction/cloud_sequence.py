"""Per-frame point-cloud timeline for the viewer's playback (schema spatial-cloud-sequence-v1)."""
import json
from pathlib import Path

import numpy as np

from .frame_timeline import spread

SCHEMA = 'spatial-cloud-sequence-v1'
NAME = 'cloud-sequence.json'
MAX_FRAMES = 512        # the viewer refuses longer timelines
BUDGET = 48_000_000     # bytes of per-frame clouds the viewer downloads (its hard limit is 128 MB)
PLY = np.dtype([('xyz', '<f4', (3,)), ('rgb', 'u1', (3,))])


def frame_cloud(root, frame):
    """The frame's shared-world high-confidence cloud, relative to the reconstruction folder, or None."""
    maps = frame.get('evidence_maps')
    if not maps or not (root / maps).is_file():
        return None
    cloud = (json.loads((root / maps).read_text()).get('high_confidence') or {}).get('cloud')
    return cloud if cloud and (root / cloud).is_file() else None


def read_ply(path):
    """Points written by geometry.write_ply (binary xyz float + rgb uchar)."""
    raw = Path(path).read_bytes()
    end = raw.index(b'end_header\n') + len(b'end_header\n')
    count = int(next(l for l in raw[:end].decode().splitlines() if l.startswith('element vertex')).split()[-1])
    return np.frombuffer(raw, PLY, count, end)


def joined_cloud(root, frame, objects, limit):
    """Older imports have no high-confidence tier: join the frame's background (residual) and tracked-object clouds."""
    from .geometry import write_ply
    paths = [frame.get('residual')] + objects.get(frame['index'], [])
    parts = []
    for p in paths:
        try:
            parts.append(read_ply(root / p))
        except (OSError, ValueError, StopIteration, TypeError):   # missing or not written by write_ply: leave it out
            pass
    if not parts:
        return None
    points = np.concatenate(parts)
    path = f'frame-clouds/{frame["index"]:06d}.ply'
    write_ply(root / path, points['xyz'], points['rgb'], limit=limit)
    return path


def write(root, manifest, prefix='evidence/reconstruction'):
    """Write cloud-sequence.json next to the manifest; returns its project-relative path, or None for a single moment."""
    root = Path(root)
    frames = manifest.get('frames') or []
    objects = {}
    for item in manifest.get('objects') or []:
        for f in item.get('frames') or []:
            if f.get('path'):
                objects.setdefault(f.get('frame_index'), []).append(f['path'])
    limit = max(2000, min(40000, BUDGET // PLY.itemsize // max(1, min(len(frames), MAX_FRAMES))))
    rows = []
    for frame in frames:
        t = frame.get('time_seconds')
        if not isinstance(t, (int, float)) or t < 0 or (rows and t <= rows[-1]['clip_time_seconds']):
            continue
        cloud = frame_cloud(root, frame) or joined_cloud(root, frame, objects, limit)
        if cloud is None:
            continue
        row = {'index': frame['index'], 'clip_time_seconds': float(t), 'path': f'{prefix}/{cloud}'}
        if frame.get('calibration'):
            row['calibration'] = frame['calibration']
        rows.append(row)
    if len(rows) < 2:
        return None
    rows = spread(rows, MAX_FRAMES)
    (root / NAME).write_text(json.dumps({'schema': SCHEMA, 'time_origin_seconds': 0.0, 'frames': rows,
        'note': 'Each frame is that frame\'s own VGGT sample in the shared world (its high-confidence tier, or for '
                'older imports its background plus tracked objects); nothing between frames is reconstructed.'}))
    return f'{prefix}/{NAME}'
