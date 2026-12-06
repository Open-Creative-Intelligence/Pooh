"""Select a few observed layout views and attach current overlay findings to delivery checks."""
import json
import subprocess

import numpy as np

from spatial_harness.reconstruction.frame_timeline import sha256, spread
from spatial_harness.scene.scene_layout import frames_for, measure_layout, section_points, source_index, transform
from spatial_harness.scene.scene_overlay import candidate_file, furniture, overlay


def select_evidence(manifest, count=3):
    tracks = [o for o in manifest.get('objects',[]) if furniture(o['label'])]
    observations = {row['frame_index'] for o in tracks for row in o['frames'] if row.get('mask')}
    views = [f for f in manifest.get('frames',[]) if f['index'] in observations]
    return tracks, [source_index(f) for f in spread(views or manifest.get('frames',[]),count)]


def automatic_layout(ws, manifest, indices):
    """For unattended evaluation, record whether the slab was observed on a track or estimated."""
    root = ws.path('evidence/reconstruction')
    frames = frames_for(manifest,indices,6)
    samples = {f['index'] for f in frames}
    tracks,_ = select_evidence(manifest)
    def support(t):
        return sum(e.get('point_count',0) for e in t['frames'] if e['frame_index'] in samples)
    for track in sorted(tracks,key=support,reverse=True):
        if support(track)<12:
            continue
        try:
            return measure_layout(ws,[track['id']],source_indices=indices),track['label']
        except ValueError:
            continue
    _,matrix,floor = section_points(root,manifest,frames,None,None)
    cameras = []
    for f in frames:
        c = np.asarray(f['calibration']['world_to_camera'])
        cameras.append(-c[:3,:3].T @ c[:3,3])
    height = np.median(transform(cameras,matrix)[:,2])
    thickness = max(3*floor['tolerance'],.08*height)
    h = .45*height
    return measure_layout(ws,height_range=[h-thickness,h+thickness],source_indices=indices), 'estimated furniture-height slab'


def current_review(ws):
    manifest_file = ws.path('evidence/reconstruction/manifest.json')
    scene = candidate_file(ws)
    if not manifest_file.is_file() or not scene.is_file():
        return [],None
    manifest = json.loads(manifest_file.read_text())
    if not manifest.get('frames'):
        return [],None
    digest,source = sha256(scene),sha256(manifest_file)
    reports = []
    for path in ws.path('work').glob('overlay-*/overlay.json'):
        try:
            doc = json.loads(path.read_text())
        except (OSError,ValueError):
            continue
        if doc.get('scene_sha256')==digest and doc.get('source_manifest_sha256')==source:
            reports.append(doc)
    # Keep the most recent check for each measured layout. A second object must not erase the first.
    recent = {}
    for doc in sorted(reports,key=lambda d:ws.path(d['report']).stat().st_mtime):
        recent[doc.get('layout_report')] = doc
    tracks,indices = select_evidence(manifest)
    if not recent:
        layouts = sorted(ws.path('work').glob('layout-*/layout.json'),key=lambda p:p.stat().st_mtime,reverse=True)
        measurement = next((p for p in layouts if json.loads(p.read_text()).get('source_manifest_sha256')==source),None)
        has_cloud = any(f.get('residual') and ws.path('evidence/reconstruction/'+f['residual']).is_file()
                        for f in manifest['frames'])
        if not measurement and not tracks and not has_cloud:
            return [],None
        try:
            if measurement:
                views = spread(json.loads(measurement.read_text())['source_indices'],3)
                doc = overlay(ws,views,str(measurement.relative_to(ws.root)))
            elif has_cloud:
                try:
                    layout,_ = automatic_layout(ws,manifest,indices)
                except ValueError:
                    if not tracks:
                        raise
                    layout = None
                doc = overlay(ws,indices,layout['report'] if layout else None,silhouettes_only=layout is None)
            else:
                doc = overlay(ws,indices,silhouettes_only=True)
            recent[doc.get('layout_report')] = doc
        except (OSError,ValueError,subprocess.SubprocessError) as exc:
            return [],dict(status='unverified',reason=str(exc))
    issues = {}
    for doc in recent.values():
        for issue in doc['issues']:
            key = (issue['type'],tuple(issue['objects']),issue.get('source_index'),issue.get('track_id'),issue.get('kind'))
            issues[key] = issue
    return list(issues.values()),dict(status='measured',reports=[d['report'] for d in recent.values()])
