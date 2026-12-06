"""Detect gradual boundaries on small, presentation-ordered video frames."""
import asyncio
from array import array
import re

import numpy as np

WIDTH, HEIGHT = 40, 30
BLOCK = 192
FRAME_BYTES = WIDTH * HEIGHT * 3
FRAME_TIME = re.compile(rb'Parsed_showinfo.*?\bn:\s*\d+.*?\bpts_time:\s*([-+\d.eE]+)')


def _runs(values):
    edges = np.flatnonzero(np.diff(np.r_[False, values, False]))
    return zip(edges[::2], edges[1::2])


def fade_boundaries(luma, dark, fps):
    """Use the dark core and its two ramps, then choose the first visible rise."""
    black = (dark >= .90) & (luma <= 10)
    reach = max(10, round(.95 * fps))
    ramp_frames = max(3, round(.16 * fps))
    for start, end in _runs(black):
        if end - start < 2 or start < ramp_frames or len(luma) - end < ramp_frames:
            continue
        level = float(luma[start:end].min())
        core = np.flatnonzero(luma[start:end] <= level + .75)
        core_start, core_end = start + int(core[0]), start + int(core[-1]) + 1
        # A black-dominant image can still contain the emerging shot. Use
        # luma above the local black level, rather than the end of blackdetect.
        bright = np.flatnonzero(luma[core_end:min(end+2, len(luma))] >= level + .80)
        if not len(bright):
            continue
        boundary = core_end + int(bright[0])
        before = luma[max(0, core_start-reach):core_start+1]
        after = luma[boundary:min(len(luma), boundary+reach+1)]
        if len(before) <= ramp_frames or len(after) <= ramp_frames:
            continue
        # Fade ramps must have a sustained change on both sides. This excludes
        # hard cuts to black, flashes, and dark shots with static letterboxes.
        descent = np.diff(before)
        ascent = np.diff(np.r_[luma[boundary-1], after])
        if np.count_nonzero(descent < -.7) < ramp_frames or np.count_nonzero(ascent > .7) < ramp_frames:
            continue
        if max(before)-level < 27 or max(after)-level < 27:
            continue
        down_at = np.flatnonzero(before[:-1] >= level + .90*(max(before)-level))
        up_at = np.flatnonzero(after >= level + .90*(max(after)-level))
        if not len(down_at) or not len(up_at):
            continue
        out = core_start-len(before)+1+int(down_at[-1])
        incoming = boundary + int(up_at[0])
        down = np.diff(luma[out:core_start+1])
        up = np.diff(luma[boundary-1:incoming+1])
        if not len(down) or not len(up):
            continue
        if np.mean(down <= .5) < .85 or np.mean(up >= -.5) < .85:
            continue
        if max(-down) > .44*max(1., before.max()-level) or max(up) > .44*max(1., after.max()-level):
            continue
        yield dict(kind='fade_through_black', boundary=int(boundary), start=int(out), end=int(incoming),
                   black_start=int(core_start), black_end=int(boundary))


def dissolve_windows(frames, fps):
    """A cross dissolve approximately blends two images with a rising weight."""
    # Approximate a 0.32–0.80 second blend, about 8–20 frames at 25 fps.
    lo, hi = max(5, round(.32*fps)), min(64, max(6, round(.80*fps)))
    step = max(1, round(.08*fps))
    if hi < lo:
        return
    rows = frames.reshape(len(frames), -1)
    motion = np.sqrt(np.mean(np.diff(rows, axis=0)**2, axis=1))
    brightness = rows.mean(axis=1)
    for span in sorted(set(range(lo, hi+1, step)) | {hi}):
        if len(rows) <= span:
            continue
        change = np.sqrt(np.mean((rows[span:]-rows[:-span])**2, axis=1))
        peaks = np.lib.stride_tricks.sliding_window_view(motion, span).max(axis=1)
        possible = np.flatnonzero((change >= .16) & (peaks <= .27*change) &
                                  (brightness[:-span] > .065) & (brightness[span:] > .065))
        for left in possible:
            right = left + span
            run = rows[left:right+1] - rows[left]
            delta = run[-1]
            scale = float(np.dot(delta, delta))
            weight = np.einsum('ij,j->i', run, delta) / scale
            advance = np.diff(weight)
            if (min(advance) < -.04 or max(advance) > .27 or
                    np.count_nonzero(advance > .018) < .75*span):
                continue
            residual = np.sqrt(np.maximum(0., np.einsum('ij,ij->i', run, run)/scale - weight**2))
            if residual.max() > .185 or residual.mean() > .12:
                continue
            mid = int(np.abs(weight-.5).argmin())
            if not .30*span <= mid <= .70*span:
                continue
            yield dict(kind='cross_dissolve', start=int(left), end=int(right),
                       boundary=int(left+mid), score=float(change[left] - residual.mean()))


def combine(dissolves, fades, hard, fps):
    """Keep every hard cut and suppress gradual candidates near it or each other."""
    kept = list(fades)
    margin = 2 / fps
    for item in sorted(dissolves, key=lambda t: -t['score']):
        start, end = item['start'], item['end']
        if any(start-margin <= at <= end+margin for at in hard):
            continue
        if any(start <= existing['end']+margin and end >= existing['start']-margin for existing in kept):
            continue
        kept.append({k:v for k,v in item.items() if k!='score'})
    return sorted(kept, key=lambda t:t['boundary'])


async def _frames(ffmpeg, source):
    proc = await asyncio.create_subprocess_exec(
        *ffmpeg, '-loglevel', 'info', '-threads', '2', '-i', str(source), '-an', '-map', '0:v:0',
        '-vf', f'scale={WIDTH}:{HEIGHT}:flags=area,format=rgb24,setpts=PTS-STARTPTS,showinfo=checksum=0',
        '-fps_mode', 'passthrough', '-threads', '1', '-f', 'rawvideo', 'pipe:1',
        stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE)
    timestamps = asyncio.Queue()

    async def read_times():
        try:
            async for line in proc.stderr:
                match = FRAME_TIME.search(line)
                if match:
                    timestamps.put_nowait(float(match[1]))
        finally:
            timestamps.put_nowait(None)

    reader = asyncio.create_task(read_times())
    try:
        async with asyncio.timeout(1800):
            while True:
                try:
                    raw = await proc.stdout.readexactly(BLOCK*FRAME_BYTES)
                except asyncio.IncompleteReadError as exc:
                    raw = exc.partial
                if not raw:
                    break
                if len(raw) % FRAME_BYTES:
                    raise ValueError('Video transition preview has an incomplete frame')
                frames = np.frombuffer(raw, dtype=np.uint8).reshape(-1, HEIGHT, WIDTH, 3)
                times = []
                for _ in frames:
                    timestamp = await timestamps.get()
                    if timestamp is None:
                        raise ValueError('Video transition preview has missing timestamps')
                    times.append(timestamp)
                yield times, frames
            if await proc.wait():
                raise ValueError('Video decoder could not read transitions')
    finally:
        reader.cancel()
        if proc.returncode is None:
            try:
                proc.kill()
            except ProcessLookupError:
                pass
            await proc.wait()
        await asyncio.gather(reader, return_exceptions=True)


async def detect(ffmpeg, source, fps, hard):
    """Decode a small second view and bound the number of full pixel grids in memory."""
    timestamps, luma, dark = array('d'), array('f'), array('f')
    dissolves = []
    overlap = min(66, max(7, round(.8*fps)+2))

    def analyze(previous, current, following):
        # Ignore edges with logos, banners or letterboxing, while keeping
        # enough spatial information to distinguish a blend from a camera pan.
        n = len(previous)
        window = np.concatenate((previous, current, following), axis=0)
        window = window[:, 3:-4, 3:-3].astype(np.float32)/255
        dissolving = [dict(t, **{k:t[k]-n for k in ('start','end','boundary')})
                      for t in dissolve_windows(window, fps) if n <= t['boundary'] < n+len(current)]
        content = window[n:n+len(current)]
        return (dissolving, content.mean(axis=(1,2,3))*255,
                (content.max(axis=3) < .08).mean(axis=(1,2)))

    empty = np.empty((0, HEIGHT, WIDTH, 3), dtype=np.uint8)
    previous = current = empty
    offset = 0
    async for times, frames in _frames(ffmpeg, source):
        timestamps.extend(times)
        if len(current):
            found, light, dim = await asyncio.to_thread(analyze, previous, current, frames[:overlap])
            dissolves.extend(dict(t, **{k:t[k]+offset for k in ('start','end','boundary')}) for t in found)
            luma.extend(light)
            dark.extend(dim)
            offset += len(current)
        previous, current = current[-overlap:], frames
    if len(current):
        found, light, dim = await asyncio.to_thread(analyze, previous, current, empty)
        dissolves.extend(dict(t, **{k:t[k]+offset for k in ('start','end','boundary')}) for t in found)
        luma.extend(light)
        dark.extend(dim)
    fades = list(fade_boundaries(np.asarray(luma), np.asarray(dark), fps))

    def timed(item):
        return {k:timestamps[v] if k in ('start','end','boundary','black_start','black_end') else v
                for k,v in item.items()}

    return combine([timed(t) for t in dissolves], [timed(t) for t in fades], hard, fps)
