"""Prepare registered original/track contact sheets for the first modelling turn."""
import json
import math
import os
from zlib import crc32
import subprocess
import uuid

import numpy as np
from PIL import Image, ImageDraw, ImageOps

from .frame_timeline import spread
from .source_frame_alignment import original_video, match_pixels

TILE = (306, 174)


def review_frames(frames, evidence_path):
    """Sample the whole clip and both sides of conspicuous visual changes."""
    changes = []
    previous = None
    for i, frame in enumerate(frames):
        with Image.open(evidence_path(frame['image'])) as image:
            thumb = np.asarray(image.convert('RGB').resize((32, 18), Image.Resampling.BOX), dtype=float)
        if previous is not None:
            delta = float(np.abs(thumb - previous).mean())
            if delta >= 25:
                changes.append((delta, i))
        previous = thumb
    boundaries = []
    for _, i in sorted(changes, reverse=True):
        if all(abs(i - j) > 1 for j in boundaries):
            boundaries.append(i)
        if len(boundaries) == 8:
            break
    sides = {i for b in boundaries for i in (b - 1, b)}
    selected = sorted(set(spread(range(len(frames)), 8)) | sides)
    return [frames[i] for i in selected], [frames[i]['source_frame_index'] for i in sorted(boundaries)]


def labelled_view(image, observations, frame, evidence_path):
    view = image.copy()
    labels = []
    for track, obs in observations:
        if (obs.get('source_frame_index', frame['source_frame_index']) != frame['source_frame_index']
                or not math.isclose(obs.get('source_pts_seconds', frame['source_pts_seconds']),
                                    frame['source_pts_seconds'], abs_tol=1e-5, rel_tol=0)):
            continue
        with Image.open(evidence_path(obs['mask'])) as mask:
            if mask.size != image.size:
                continue
            mask = mask.convert('L').point(lambda v: 95 if v else 0)
        bounds = mask.getbbox()
        if not bounds:
            continue
        n = crc32(track['id'].encode())
        colour = ((67*n+237) % 220+25, (107*n+78) % 220+25, (83*n+132) % 220+25)
        view.paste(colour, mask=mask)
        labels.append((track['id'], bounds, obs['mask'], track['label']))
    # Paint labels at the sheet's final resolution so IDs stay legible after resizing.
    fitted = ImageOps.contain(view, TILE)
    left, top = (TILE[0]-fitted.width)//2, (TILE[1]-fitted.height)//2
    tile = Image.new('RGB', TILE, '#171717')
    tile.paste(fitted, (left, top))
    draw = ImageDraw.Draw(tile)
    occupied = []
    for tid, (x0, y0, x1, y1), _, _ in labels:
        anchor = (left+int((x0+x1)/2*fitted.width/image.width), top+int(y0*fitted.height/image.height))
        width = int(draw.textlength(tid)) + 4
        x = max(0, min(TILE[0]-width, anchor[0]-width//2))
        y = max(0, min(TILE[1]-13, anchor[1]))
        for shift in (0, 13, -13, 26, -26):
            ny = max(0, min(TILE[1]-13, y+shift))
            if all(x+width<=a or b<=x or ny+13<=c or e<=ny for a,b,c,e in occupied):
                y = ny
                break
        occupied.append((x,x+width,y,y+13))
        draw.line([anchor, (x+width//2,y+6)], fill='white')
        draw.rectangle((x,y,x+width,y+12), fill='#202020')
        draw.text((x+2,y), tid, fill='white')
    return tile, [{'track': tid, 'label': label, 'mask': path} for tid, _, path, label in labels]


def prepare(ws, video_id, videos):
    base = ws.path('evidence/reconstruction')
    manifest_file = base / 'manifest.json'
    if not manifest_file.is_file():
        return {'status': 'no_bundle'}
    manifest = json.loads(manifest_file.read_text())
    candidate = next((v for v in videos if v.get('id') == video_id), None)
    if not candidate or not manifest.get('source_video_sha256'):
        return {'status': 'no_matching_video'}
    digest = manifest['source_video_sha256']
    video, (width, height), pts = original_video(ws, digest)
    if ws.path(candidate['path']) != video:
        # Multiple project entries can legitimately contain the exact same clip.
        from .frame_timeline import sha256
        selected_video = ws.path(candidate['path'])
        if not selected_video.is_relative_to(ws.path('evidence/videos')) or sha256(selected_video) != digest:
            return {'status': 'different_source_video'}

    def evidence_path(relative):
        path = (base / relative).resolve()
        if not path.is_relative_to(base) or not path.is_file():
            raise ValueError('Missing track evidence within the reconstruction')
        return path

    frames = sorted((f for f in manifest.get('frames', []) if type(f.get('source_frame_index')) is int
                     and 0 <= f['source_frame_index'] < len(pts) and f.get('image')
                     and math.isclose(f.get('source_pts_seconds', -math.inf), pts[f['source_frame_index']],
                                      abs_tol=1e-5, rel_tol=0)), key=lambda f: f['source_frame_index'])
    if not frames:
        return {'status': 'no_registered_times'}
    selected, boundaries = review_frames(frames, evidence_path)
    by_frame = {f['index']: [] for f in selected}
    for track in manifest.get('objects', []):
        for obs in track.get('frames', []):
            if obs.get('mask') and obs['frame_index'] in by_frame:
                by_frame[obs['frame_index']].append((track, obs))

    folder = ws.path('work/video-track-review/' + uuid.uuid4().hex)
    folder.mkdir(parents=True)
    expr = '+'.join(f"eq(n\\,{f['source_frame_index']})" for f in selected)
    cmd = [os.getenv('FFMPEG_BIN') or 'ffmpeg', '-nostdin', '-v', 'error', '-threads', '1',
           '-protocol_whitelist', 'file,pipe', '-i', str(video), '-map', '0:v:0', '-vf', 'select='+expr,
           '-frames:v', str(len(selected)), '-fps_mode', 'passthrough', '-threads', '1', '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-']
    rows, pages = [], []
    with subprocess.Popen(cmd, stdout=subprocess.PIPE) as proc:
        try:
            for number, frame in enumerate(selected):
                raw = proc.stdout.read(width * height * 3)
                if len(raw) != width * height * 3:
                    raise ValueError('Original video ended before the review frame')
                original = Image.frombytes('RGB', (width, height), raw)
                with Image.open(evidence_path(frame['image'])) as source:
                    processed = source.convert('RGB')
                alignment = match_pixels(original, processed, frame.get('calibration', {}))
                labels = []
                if alignment['status'] == 'matched':
                    processed, labels = labelled_view(processed, by_frame[frame['index']], frame, evidence_path)
                if number % 6 == 0:
                    sheet = Image.new('RGB', (4*TILE[0], 3*(TILE[1]+22)), '#171717')
                x = (number % 2) * 2*TILE[0]
                y = (number % 6 // 2) * (TILE[1]+22)
                caption = f"frame {frame['source_frame_index']}   PTS {frame['source_pts_seconds']:.3f}s   |   original / tracks   {alignment['status']}"
                ImageDraw.Draw(sheet).text((x+4, y+3), caption, fill='white')
                for col, image in enumerate((original, processed)):
                    sheet.paste(ImageOps.pad(image, TILE, color='#171717'), (x+col*TILE[0], y+22))
                rows.append({'source_frame_index':frame['source_frame_index'], 'source_pts_seconds':frame['source_pts_seconds'],
                             'bundle_index':frame['index'], 'image':frame['image'], 'registration':alignment['status'], 'tracks':labels})
                if number % 6 == 5 or number == len(selected)-1:
                    path = folder / f'sheet-{len(pages)+1}.jpg'
                    sheet.save(path, quality=91)
                    pages.append(str(path.relative_to(ws.root)))
            if proc.wait():
                raise ValueError('Failed to decode review frames')
        finally:
            proc.kill()
    report = folder / 'frames.json'
    report.write_text(json.dumps({'source_video_sha256':digest, 'candidate_cut_source_indices':boundaries,
                                  'pages':pages, 'frames':rows}, ensure_ascii=False))
    return {'status':'ready', 'pages':pages, 'report':str(report.relative_to(ws.root)),
            'frames':len(rows), 'matched':sum(r['registration']=='matched' for r in rows)}
