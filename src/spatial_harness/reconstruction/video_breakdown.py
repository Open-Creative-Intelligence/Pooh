"""CPU-only shot detection, provisional grouping and precise clip extraction."""
import asyncio
import json
import math
import os
from fractions import Fraction

import numpy as np
from PIL import Image

from spatial_harness.reconstruction.video_frames import command
from .planning_views import scene_filter, scene_times
from . import video_transitions, video_scene_grouping as grouping


DEFAULTS = dict(seconds=90, shots=12, locations=1, threshold=.20)
BATCH_SIZE = 24
DETECTOR_VERSION = 3


def settings(raw):
    if not isinstance(raw, dict):
        raise ValueError('Invalid video inspection settings')
    values = DEFAULTS | {key: raw[key] for key in DEFAULTS.keys() & raw.keys()}
    for key, (low, high) in dict(seconds=(1, 86400), shots=(1, 4000),
                                 locations=(1, 4000), threshold=(.05, .95)).items():
        value = values[key]
        if type(value) not in (int, float) or not low <= value <= high or (
                key in ('shots', 'locations') and type(value) is not int):
            raise ValueError('Invalid video inspection settings')
    return values


def ffmpeg():
    return [os.getenv('FFMPEG_BIN', 'ffmpeg'), '-nostdin', '-hide_banner', '-nostats',
            '-filter_threads', '1', '-protocol_whitelist', 'file,pipe']


async def metadata(path):
    raw = await command([os.getenv('FFPROBE_BIN', 'ffprobe'), '-v', 'error',
                         '-protocol_whitelist', 'file,pipe', '-show_entries',
                         'format=duration:stream=avg_frame_rate,codec_type,start_time,duration',
                         '-of', 'json', str(path)])
    data = json.loads(raw)
    try:
        video = next(s for s in data['streams'] if s['codec_type'] == 'video')
        value = video.get('duration')
        duration = float(value if value not in (None, 'N/A') else data['format']['duration'])
        fps = float(Fraction(video['avg_frame_rate']))
        if not all(math.isfinite(v) and v > 0 for v in (duration, fps)):
            raise ValueError()
    except (KeyError, ValueError, StopIteration, ZeroDivisionError):
        raise ValueError('无法读取视频时长或帧率') from None
    return duration, fps


def feature(path):
    with Image.open(path) as im:
        rgb = np.array(im.convert('RGB').resize((32, 24), Image.Resampling.BILINEAR), dtype=np.float32) / 255
    light = rgb.mean(axis=2)
    structure = (light - light.mean()) / max(float(light.std()), .08)
    chroma = rgb / np.maximum(.12, rgb.sum(axis=2, keepdims=True))
    hist = np.array([np.histogram(chroma[:, :, i], bins=8, range=(0, 1))[0]
                     for i in range(3)]) / light.size
    warmth = float((rgb[:, :, 0] - rgb[:, :, 2]).mean())
    return hist, structure, float(light.mean()), warmth


def classify(shots, features):
    group = 0
    previous = None
    for shot, current in zip(shots, features):
        jump = False
        if previous is not None:
            color = np.abs(previous[0] - current[0]).sum() / 6
            structure = previous[1] - current[1]
            difference = float(np.abs(structure).mean())
            same = (color < .24 and difference < .84) or (difference < .23 and color < .40)
            if shot.get('transition'):
                # A gradual transition supports a possible location/time change,
                # but strong visual continuity can still keep both shots together.
                same = same and (color < .18 or difference < .33)
            if not same:
                group += 1
            else:
                jump = abs(previous[2] - current[2]) > .15 or abs(previous[3] - current[3]) > .18
        if previous is not None and shot.get('transition'):
            jump = True
            shot['transition_hint'] = 'possible_scene_or_time_change'
        shot.update(group=f'l{group + 1}', local_group=f'l{group + 1}',
                    jump='possible' if jump else '', local_jump='possible' if jump else '')
        previous = current
    return group + 1


async def thumbnail(path, target, at):
    await command([*ffmpeg(), '-v', 'error', '-ss', f'{at:.6f}',
                   '-threads', '1', '-i', str(path), '-map', '0:v:0', '-frames:v', '1',
                   '-vf', 'scale=320:320:force_original_aspect_ratio=decrease', '-threads', '1',
                   '-q:v', '5', '-y', str(target)])


async def motion_sheet(path, folder, shot, fps):
    """One attachment per shot with up to three chronological samples."""
    middle = folder / shot['thumb']
    if (shot['end'] - shot['start']) * fps < 6:
        return middle
    sheet = folder / f"motion-{shot['id']:06d}.jpg"
    if sheet.exists():
        return sheet
    import tempfile
    length = shot['end'] - shot['start']
    with tempfile.TemporaryDirectory(dir=folder) as tmp:
        from pathlib import Path
        early, late = Path(tmp) / 'early.jpg', Path(tmp) / 'late.jpg'
        for file, phase in ((early, .15), (late, .82)):
            await thumbnail(path, file, shot['start'] + phase * length)
        if not early.exists() or not late.exists():
            return middle
        with Image.open(middle) as image:
            w, h = image.size
            contact = Image.new('RGB', (w*3+8, h))
            contact.paste(image, (w+4, 0))
        for file, x in ((early, 0), (late, 2*w+8)):
            with Image.open(file) as image:
                contact.paste(image.resize((w, h)), (x, 0))
        packed = Path(tmp) / 'contact.jpg'
        contact.save(packed, quality=85)
        packed.replace(sheet)
    return sheet


def shot_boundaries(hard_cuts, transitions, duration, fps):
    """Retain every hard cut, attaching a nearby gradual interval when needed."""
    starts = {0.: {'hard_cut': False}}
    last = 0.
    for at in hard_cuts:
        if at - last > .5 / fps and duration - at > .5 / fps:
            starts[at] = {'hard_cut': True}
            last = at
    hard = list(starts)[1:]
    from bisect import bisect_left
    for transition in transitions:
        at = transition['boundary']
        if not .5/fps < at < duration-.5/fps:
            continue
        index = bisect_left(hard, at)
        nearby = hard[max(0, index-1):index+1]
        if nearby:
            nearest = min(nearby, key=lambda target: abs(target-at))
            if abs(nearest-at) <= 2/fps:
                at = nearest
        starts.setdefault(at, {'hard_cut': False})['transition'] = transition
    return sorted(starts.items())


async def inspect(path, folder, config):
    duration, fps = await metadata(path)
    raw = await command([*ffmpeg(), '-threads', '2', '-i', str(path), '-map', '0:v:0',
                         '-an', '-vf', scene_filter(config['threshold']), '-f', 'null', '-'],
                        timeout=1800, output='stderr')
    hard = scene_times(raw)
    transitions = await video_transitions.detect(ffmpeg(), path, fps, hard)
    cuts = shot_boundaries(hard, transitions, duration, fps)
    stops = [at for at, _ in cuts[1:]] + [duration]
    folder.mkdir(parents=True, exist_ok=True)
    shots = []
    model = await asyncio.to_thread(grouping.provider)
    for index, ((start, boundary), end) in enumerate(zip(cuts, stops), 1):
        # Seek to the middle using the preceding codec keyframe, so a long
        # continuous shot does not require decoding its entire span again.
        thumb = folder / f'{index:06d}.jpg'
        await thumbnail(path, thumb, (start + end) / 2)
        if not thumb.exists():
            await thumbnail(path, thumb, start)
        references=[thumb.name]
        frame_count=(end-start)*fps
        extra=((.16,'early'),(.80,'late')) if frame_count>=6 else ((.16,'early'),) if frame_count>=2 else ()
        for phase,key in extra:
            sample=folder/f'{index:06d}-{key}.jpg'
            await thumbnail(path,sample,start+phase*(end-start))
            if sample.exists():
                references.append(sample.name)
        shots.append(dict(id=index,start=start,end=end,thumb=thumb.name,samples=references,**boundary))
    def grouped(embed):
        features=[grouping.shot_feature([folder/name for name in s['samples']],embed) for s in shots]
        return grouping.assign(shots,features)
    if model:
        try:
            scenes,locations=await asyncio.to_thread(grouped,model)
        except Exception as error:
            if type(error).__module__.split('.')[0] != 'cv2':
                raise
            model=None
    if not model:
        scenes,locations=await asyncio.to_thread(grouped,None)
    return dict(detector_version=DETECTOR_VERSION, duration=duration, fps=fps, shots=shots, scenes=scenes,
                feature_backend='squeezenet1.1-cpu' if model else 'colour-fallback',locations=locations,
                recommended=duration > config['seconds'] or len(shots) > config['shots']
                or locations > config['locations'])


def ranges(doc, ids=None, start=None, end=None, cross_time=False):
    if ids is None:
        if any(type(v) not in (int, float) for v in (start, end)) or not (
                0 <= start < end <= doc['duration'] + 1e-6):
            raise ValueError('请选择有效的视频范围')
        end = min(end, doc['duration'])
        return [[start, end]], [s['id'] for s in doc['shots'] if s['start'] < end and s['end'] > start]
    if not isinstance(ids, list) or not ids or any(type(i) is not int for i in ids):
        raise ValueError('请选择镜头')
    selected = set(ids)
    if min(selected) < 1 or max(selected) > len(doc['shots']):
        raise ValueError('请选择有效的镜头')
    clips, kept = [], []
    for shot in doc['shots']:
        if shot['id'] not in selected:
            if kept and not cross_time and shot['jump'] in ('possible', 'confirmed'):
                break
            continue
        if kept and not cross_time and shot['jump'] in ('possible', 'confirmed'):
            break
        if clips and clips[-1][1] == shot['start']:
            clips[-1][1] = shot['end']
        else:
            clips.append([shot['start'], shot['end']])
        kept.append(shot['id'])
    return clips, kept


async def extract(source, target, clips, fps):
    import tempfile
    with tempfile.TemporaryDirectory(dir=target.parent) as tmp:
        from pathlib import Path
        folder = Path(tmp)
        parts = []
        for i, (start, end) in enumerate(clips):
            path = folder / f'{i:06d}.mp4'
            args = [*ffmpeg(), '-v', 'error', '-ss', f'{start:.6f}', '-i', str(source),
                    '-t', f'{end-start:.6f}', '-map', '0:v:0', '-map', '0:a:0?']
            # Copy only when both ends land on codec keyframes. Otherwise an
            # input seek with stream copy can silently include the previous shot.
            copied = False
            if len(clips) == 1:
                raw = await command([os.getenv('FFPROBE_BIN', 'ffprobe'), '-v', 'error',
                                     '-protocol_whitelist', 'file,pipe', '-select_streams', 'v:0',
                                     '-skip_frame', 'nokey', '-show_entries',
                                     'frame=best_effort_timestamp_time', '-of', 'json', str(source)],
                                    timeout=300)
                keys = [float(f['best_effort_timestamp_time']) for f in json.loads(raw).get('frames', [])
                        if 'best_effort_timestamp_time' in f]
                duration, _ = await metadata(source)
                if keys:
                    origin = keys[0]
                    keys = [k - origin for k in keys]
                    close = lambda t: any(abs(t - k) < .1 / fps for k in keys)
                    if close(start) and (close(end) or abs(end - duration) < .1 / fps):
                        try:
                            await command([*args, '-c', 'copy', '-avoid_negative_ts', 'make_zero', '-y', str(path)], timeout=300)
                            actual, _ = await metadata(path)
                            copied = abs(actual - (end-start)) <= 1.5 / fps
                        except ValueError:
                            pass
            if not copied:
                await command([*args, '-c:v', 'libx264', '-preset', 'veryfast', '-threads', '2',
                               '-pix_fmt', 'yuv420p', '-vf', 'pad=ceil(iw/2)*2:ceil(ih/2)*2',
                               '-c:a', 'aac', '-movflags', '+faststart', '-y', str(path)], timeout=1800)
            parts.append(path)
        if len(parts) == 1:
            parts[0].replace(target)
        else:
            listing = folder / 'clips.txt'
            listing.write_text(''.join(f"file '{p.name}'\n" for p in parts))
            await command([*ffmpeg(), '-v', 'error', '-f', 'concat', '-safe', '1', '-i', str(listing),
                           '-c', 'copy', '-movflags', '+faststart', '-y', str(target)], timeout=300)
