"""Chronological pictures for visual planning, including the start of each detected shot."""
import bisect
import re
import subprocess

from .frame_timeline import probe


def scene_filter(threshold=.30):
    return f"scale=160:-2,setpts=PTS-STARTPTS,select='gt(scene,{threshold:.6f})',showinfo"


def scene_times(stderr):
    return [float(t) for t in re.findall(r'Parsed_showinfo[^\n]*\bpts_time:\s*([\d.eE+-]+)', stderr)]


def indices(pts, cuts, minimum=8):
    selected = {0, len(pts) - 1}
    for seconds in cuts:
        target = pts[0] + seconds
        i = bisect.bisect_left(pts, target)
        selected.add(min((j for j in (i - 1, i) if 0 <= j < len(pts)), key=lambda j: abs(pts[j] - target)))
    while len(selected) < min(len(pts), minimum):
        pairs = [(a, b) for a, b in zip(sorted(selected), sorted(selected)[1:]) if b > a + 1]
        a, b = max(pairs, key=lambda pair: pts[pair[1]] - pts[pair[0]])
        middle = (pts[a] + pts[b]) / 2
        selected.add(min(range(a + 1, b), key=lambda i: abs(pts[i] - middle)))
    return sorted(selected)


def from_video(video, folder):
    pts = probe(video)
    base = ['ffmpeg', '-nostdin', '-hide_banner', '-nostats', '-threads', '1', '-filter_threads', '1',
            '-i', str(video), '-map', '0:v:0', '-an']
    detected = subprocess.run([*base, '-vf', scene_filter(),
                               '-f', 'null', '-'], capture_output=True, text=True, check=True)
    cuts = scene_times(detected.stderr)
    chosen = indices(pts, cuts)
    folder.mkdir()
    expression = '+'.join(f'eq(n\\,{i})' for i in chosen)
    subprocess.run([*base, '-v', 'error', '-vf', f"select={expression},scale='min(768,iw)':-2",
                    '-fps_mode', 'passthrough', '-threads', '1', '-start_number', '1', str(folder / '%06d.jpg')],
                   capture_output=True, check=True)
    images = sorted(folder.glob('*.jpg'))
    if len(images) != len(chosen):
        raise ValueError('selected frame count differs from decoded planning pictures')
    return [{'path': path, 'source_frame_index': i, 'time_seconds': pts[i] - pts[0]}
            for path, i in zip(images, chosen)]
