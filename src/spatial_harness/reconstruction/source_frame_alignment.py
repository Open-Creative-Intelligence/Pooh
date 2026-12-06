"""Register the inference grid to the original video for a single cited observation."""
import io
import json
import os
import subprocess

import numpy as np
from PIL import Image

from .frame_timeline import sha256


def original_video_path(ws, digest):
    folder = ws.path('evidence/videos')
    video = next((p for p in sorted(folder.glob('*')) if p.is_file() and p.resolve().is_relative_to(folder)
                  and p.suffix.lower() in {'.mp4','.webm','.mov','.mkv'} and sha256(p) == digest), None)
    if video is None:
        raise ValueError('The original video matching this reconstruction is unavailable')
    return video


def original_video(ws, digest):
    video = original_video_path(ws, digest)
    probe = subprocess.run([os.getenv('FFPROBE_BIN') or 'ffprobe', '-v', 'error', '-protocol_whitelist', 'file,pipe',
                            '-select_streams', 'v:0', '-show_frames', '-show_entries',
                            'stream=width,height:frame=best_effort_timestamp_time', '-of', 'json', str(video)],
                           capture_output=True, timeout=90)
    if probe.returncode:
        raise ValueError('Could not read original video presentation times')
    data = json.loads(probe.stdout)
    pts = [float(f['best_effort_timestamp_time']) for f in data['frames']]
    stream = data['streams'][0]
    return video, (stream['width'], stream['height']), pts


def original_decoder(video, start, stop):
    return subprocess.Popen([os.getenv('FFMPEG_BIN') or 'ffmpeg', '-v', 'error', '-nostdin', '-threads', '1',
                             '-protocol_whitelist', 'file,pipe', '-i', str(video), '-map', '0:v:0',
                             '-vf', f'select=between(n\\,{start}\\,{stop-1})', '-threads', '1',
                             '-fps_mode', 'passthrough', '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-'],
                            stdout=subprocess.PIPE)


def match_pixels(original, processed, calibration):
    """Test the full frame and VGGT-Ω's supported-aspect centre crop against actual RGB."""
    original = original.convert('RGB')
    processed = processed.convert('RGB')
    w, h = original.size
    gw, gh = processed.size
    if (calibration.get('width'), calibration.get('height')) != (gw, gh):
        return {'status': 'unavailable', 'reason': 'Calibration and inference image sizes differ'}
    cw, ch = min(w, 2*h), min(h, 2*w)
    left, top = (w-cw)//2, (h-ch)//2
    candidates = [(0, 0, w, h)]
    if (cw, ch) != (w, h):
        candidates.append((left, top, left+cw, top+ch))
    observed = np.asarray(processed, dtype=np.float32)
    fits = []
    for rect in candidates:
        model = original.crop(rect).resize((gw, gh), Image.Resampling.BICUBIC)
        error = float(np.abs(np.asarray(model, dtype=np.float32)-observed).mean())
        fits.append((error, rect))
    fits.sort()
    error, rect = fits[0]
    result = {'status': 'unresolved', 'source_size': [w, h], 'grid_size': [gw, gh],
              'rgb_mae_255': round(error, 3)}
    # Lossy JPEG and decoder differences are expected. Weakly textured frames and near ties
    # cannot identify a transform from image content alone.
    if (np.mean(observed.std(axis=(0, 1))) < 5 or error > 8 or
            (len(fits) > 1 and fits[1][0]-error < 1)):
        return result
    x0, y0, x1, y1 = rect
    sx, sy = (x1-x0)/gw, (y1-y0)/gh
    result.update(status='matched', source_rect_xyxy=list(rect),
                  method='full_resize' if rect == candidates[0] else 'center_crop_resize')
    if all(k in calibration for k in ('fx', 'fy', 'cx', 'cy')):
        result['source_intrinsics'] = {
            'fx': sx*calibration['fx'], 'fy': sy*calibration['fy'],
            'cx': x0+sx*(calibration['cx']+.5)-.5, 'cy': y0+sy*(calibration['cy']+.5)-.5}
    return result


def original_box(alignment, box):
    """Map normalized inference pixel edges to normalized original image edges."""
    w, h = alignment['source_size']
    l, t, r, b = alignment['source_rect_xyxy']
    return [(l+box[0]*(r-l))/w, (t+box[1]*(b-t))/h,
            (l+box[2]*(r-l))/w, (t+box[3]*(b-t))/h]


def for_frame(ws, manifest, frame):
    index = frame.get('source_frame_index')
    digest = manifest.get('source_video_sha256')
    if type(index) is not int or index < 0 or not digest:
        return {'status': 'unavailable', 'reason': 'No original video hash or decoded frame index'}
    try:
        folder = ws.path('evidence/videos')
        video = next((p for p in sorted(folder.glob('*')) if p.suffix.lower() in ('.mp4', '.webm')
                      and p.is_file() and p.resolve().is_relative_to(folder) and sha256(p) == digest), None)
        if video is None:
            return {'status': 'unavailable', 'reason': 'No source video with the bundle hash'}
        run = subprocess.run([
            os.getenv('FFMPEG_BIN') or 'ffmpeg', '-nostdin', '-v', 'error', '-protocol_whitelist', 'file,pipe',
            '-i', str(video), '-vf', f'select=eq(n\\,{index})', '-frames:v', '1',
            '-threads', '1', '-f', 'image2pipe', '-vcodec', 'png', '-'],
            capture_output=True, timeout=25, check=True)
        base = ws.path('evidence/reconstruction')
        path = ws.path('evidence/reconstruction/' + frame['image'])
        if not path.is_relative_to(base):
            return {'status': 'unavailable', 'reason': 'Frame image outside the bundle'}
        with Image.open(io.BytesIO(run.stdout)) as source, Image.open(path) as image:
            result = match_pixels(source, image, frame.get('calibration', {}))
        result.update(source_video_sha256=digest, source_frame_index=index,
                      source_pts_seconds=frame.get('source_pts_seconds'))
        return result
    except (OSError, ValueError, KeyError, subprocess.SubprocessError):
        return {'status': 'unavailable', 'reason': 'Original or processed frame could not be compared'}
