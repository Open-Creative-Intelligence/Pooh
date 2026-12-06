"""Measure visible SAM tracks on the decoded original before a scene is authored."""
import json
import math
import uuid

import numpy as np
from PIL import Image

from spatial_harness.previs.body_facing import torso_facing
from spatial_harness.previs.previs_timeline import frame_depth_support, subject_depth_support
from spatial_harness.reconstruction.frame_timeline import MAX_TOTAL_FRAMES
from spatial_harness.reconstruction.source_frame_alignment import match_pixels, original_decoder, original_video


def mask_position(mask, alignment):
    """Centre of the visible mask in original pixels, with pixel centres at integer coordinates."""
    gh, gw = mask.shape
    if alignment['grid_size'] != [gw, gh]:
        raise ValueError('SAM mask and registered inference grid differ')
    yy, xx = np.nonzero(mask)
    if not len(xx):
        return None
    left, top, right, bottom = alignment['source_rect_xyxy']
    return [float(left+(xx.mean()+.5)*(right-left)/gw-.5),
            float(top+(yy.mean()+.5)*(bottom-top)/gh-.5)]


def screen_motion(previous, current, dt):
    if previous is None or current is None or dt <= 0:
        return None
    velocity = [(b-a)/dt for a,b in zip(previous, current)]
    return {'velocity_xy_px_s': velocity, 'speed_px_s': math.hypot(*velocity)}


def measure(ws, track_ids, start_index=0, stop_index=None, cut_indices=None):
    if not track_ids or len(set(track_ids)) != len(track_ids):
        raise ValueError('Supply distinct SAM 3 track IDs')
    base = ws.path('evidence/reconstruction')
    def source_file(relative):
        path = (base/relative).resolve()
        if not path.is_relative_to(base) or not path.is_file():
            raise ValueError('Referenced image outside the reconstruction or missing')
        return path
    manifest = json.loads(source_file('manifest.json').read_text())
    objects = {o['id']: o for o in manifest['objects']}
    if set(track_ids)-objects.keys():
        raise ValueError('Unknown SAM track, consult prepare_scene_evidence first')
    digest = manifest.get('source_video_sha256')
    video, (w,h), pts = original_video(ws, digest)
    stop = len(pts) if stop_index is None else stop_index
    if type(start_index) is not int or type(stop) is not int or not 0 <= start_index < stop <= len(pts):
        raise ValueError(f'Choose a non-empty original frame interval within [0, {len(pts)})')
    cuts = set(cut_indices or [])
    if any(type(i) is not int or not start_index <= i < stop for i in cuts):
        raise ValueError('Cut indices must be original frame indices in this window')
    observed = {f['source_frame_index']: f for f in manifest['frames'] if 'source_frame_index' in f}
    masks = {tid: {e['frame_index']: e for e in objects[tid]['frames'] if e.get('mask')} for tid in track_ids}
    windows = [[a, min(a + MAX_TOTAL_FRAMES, stop)] for a in range(start_index, stop, MAX_TOTAL_FRAMES)]
    previous = {}
    rows = []
    for a, b in windows:
        rows.extend(_measure_window(video, a, b, {c for c in cuts if a <= c < b}, (w, h), pts,
                                    observed, masks, source_file, previous))

    verified = {tid: {row['source_index']: row['tracks'][tid]['mask'] for row in rows
                      if row['tracks'][tid]['status'] == 'observed'} for tid in track_ids}
    # Decode in bounded windows, but retain the neighbours across a window boundary within the same shot.
    facing = torso_facing(ws, source_file, track_ids, observed, start_index, stop, cuts, verified)
    for row in rows:
        for tid, value in row['tracks'].items():
            if tid in facing['rows']:
                value['torso_facing'] = facing['rows'][tid].get(row['source_index'])
    folder = ws.path('work/motion-observations')
    folder.mkdir(parents=True, exist_ok=True)

    def report_path():
        return str((folder / f'routes-{uuid.uuid4().hex}.json').relative_to(ws.root))

    merged = report_path()
    paths = [merged] if len(windows) == 1 else [report_path() for _ in windows]
    common = {'source_sha256': digest, 'source_size': [w, h],
              'coordinates': 'Original image pixels, x right and y down. Velocity includes camera motion and changes in visible silhouette.'}
    summary = {**common, 'original_index_interval': [start_index, stop], 'cut_indices': sorted(cuts),
               'observed_frames': {tid: len(indices) for tid, indices in verified.items()},
               'report': merged, 'windows': windows, 'routes_reports': paths, 'torso_facing': facing['summary']}
    if len(windows) > 1:
        for (a, b), path in zip(windows, paths):
            segment = rows[a-start_index:b-start_index]
            counts = {tid: sum(row['tracks'][tid]['status'] == 'observed' for row in segment) for tid in track_ids}
            ws.path(path).write_text(json.dumps({**common, 'report': path, 'original_index_interval': [a, b],
                                                 'cut_indices': sorted(c for c in cuts if a <= c < b),
                                                 'observed_frames': counts, 'frames': segment}, allow_nan=False))
    ws.path(merged).write_text(json.dumps({**summary, 'frames': rows}, allow_nan=False))
    return summary


def _measure_window(video, start_index, stop, cuts, size, pts, observed, masks, source_file, previous):
    w, h = size
    track_ids = masks.keys()
    rows = []
    decoder = original_decoder(video, start_index, stop)
    try:
        for i in range(start_index, stop):
            data = decoder.stdout.read(w*h*3)
            if len(data) != w*h*3:
                raise ValueError('Original video ended before the requested frame')
            frame = observed.get(i)
            alignment = {'status': 'missing_source_frame'}
            if frame:
                timestamp = frame.get('source_pts_seconds')
                alignment = {'status': 'unverified_pts'}
                if isinstance(timestamp, (int, float)) and abs(timestamp-pts[i]) <= 1e-5:
                    with Image.open(source_file(frame['image'])) as image:
                        alignment = match_pixels(Image.frombytes('RGB', (w,h), data), image, frame['calibration'])
            values = {}
            tier = None
            matched = alignment['status'] == 'matched'
            if matched and any(frame['index'] in masks[t] for t in track_ids):
                tier = frame_depth_support(frame, source_file)
            for tid in track_ids:
                centre = None
                value = {'status': alignment['status'] if not matched else 'missing_mask'}
                entry = masks[tid].get(frame['index']) if matched else None
                if entry:
                    mask_pts = entry.get('source_pts_seconds', pts[i])
                    if (entry.get('source_frame_index', i) != i or not isinstance(mask_pts, (int,float))
                            or not math.isclose(mask_pts, pts[i], rel_tol=0, abs_tol=1e-5)):
                        value = {'status': 'unverified_mask_time'}
                        entry = None
                if entry:
                    path = entry['mask']
                    with Image.open(source_file(path)) as image:
                        mask = np.asarray(image) > 0
                    centre = mask_position(mask, alignment)
                    value = {'status': 'observed' if centre is not None else 'empty_mask',
                             'mask': path, 'frame_high_confidence': subject_depth_support(mask, tier)}
                    if centre is not None:
                        from spatial_harness.reconstruction.source_frame_alignment import original_box
                        yy, xx = np.nonzero(mask)
                        gh, gw = mask.shape
                        box = [xx.min()/gw, yy.min()/gh, (xx.max()+1)/gw, (yy.max()+1)/gh]
                        value['contact_mask'] = {'box': original_box({**alignment, 'source_size': size}, box), 'unclear': bool(yy.max() == gh-1)}
                dt = pts[i]-pts[i-1] if i and i not in cuts else 0
                values[tid] = {**value, 'centre_xy_px': centre, 'motion': screen_motion(previous.get(tid), centre, dt)}
                previous[tid] = centre
            rows.append({'source_index': i, 'pts': pts[i], 'registration': alignment, 'tracks': values})
        if decoder.stdout.read(1) or decoder.wait():
            raise ValueError('Original decoded frame count differs from the requested interval')
    finally:
        decoder.kill()
        decoder.stdout.close()
        decoder.wait()
    return rows
