"""Frame-exact film export: the page renders every frame, this encodes them.

A session takes JPEG frames by index (any frame may be resent), then makes the film and one clip per shot from the same
frames. Results are kept in the project under evidence/previs-exports; the frames are temporary.
"""
from __future__ import annotations
import asyncio, io, json, os, re, shutil, struct, subprocess, tempfile, time, uuid
from pathlib import Path
from PIL import Image
from starlette.responses import JSONResponse
from starlette.routing import Route
from spatial_harness.app.director import source_video
from spatial_harness.app.video_export import converter

SIZES = {(1920, 1080), (1080, 1920), (1280, 720), (720, 1280)}
RATES = {24, 25, 30}
MAX_FRAMES = 60 * 30
MAX_BATCH = 24_000_000
MAX_SESSIONS = 4
STALE = 3600


def split(raw):
    """A batch is a list of (4-byte big-endian length, JPEG)."""
    out, at = [], 0
    while at < len(raw):
        if at + 4 > len(raw):
            raise ValueError('画面数据不完整')
        size = struct.unpack('>I', raw[at:at + 4])[0]
        at += 4
        if not 4 <= size <= 6_000_000 or at + size > len(raw):
            raise ValueError('画面数据不完整')
        out.append(raw[at:at + size])
        at += size
    return out


def check_frame(raw, size):
    try:
        with Image.open(io.BytesIO(raw)) as image:
            good = image.format == 'JPEG' and image.size == size
    except Exception as exc:
        raise ValueError('画面数据无效') from exc
    if not good:
        raise ValueError('画面尺寸不一致')


def sound_seconds(path):
    """Seconds of sound in a video, 0 without any."""
    try:
        run = subprocess.run([converter(), '-hide_banner', '-nostdin', '-protocol_whitelist', 'file', '-i', str(path), '-map', '0:a:0', '-c', 'copy', '-f', 'null', '-'],
                             stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, timeout=60)
    except (OSError, subprocess.TimeoutExpired, ValueError):
        return 0.0
    at = re.findall(r'time=(\d+):(\d+):(\d+(?:\.\d+)?)', run.stderr.decode('utf-8', 'replace'))
    return 0.0 if run.returncode or not at else int(at[-1][0]) * 3600 + int(at[-1][1]) * 60 + float(at[-1][2])


def encode(folder, fps, start, count, target, sound=None):
    """sound: (video, seconds of sound in it, second of it at which frame 0 of the film starts)."""
    extra, tail = [], []
    if sound:
        video, seconds, origin = sound
        begin = origin + start / fps
        if begin < seconds - .01:  # past its end there is simply no sound
            extra = ['-ss', f'{begin:.6f}', '-i', str(video)]
            tail = ['-map', '0:v:0', '-map', '1:a:0', '-af', 'aresample=async=1:first_pts=0,apad', '-c:a', 'aac', '-b:a', '160k', '-t', f'{count / fps:.6f}']
    try:
        subprocess.run([converter(), '-hide_banner', '-loglevel', 'error', '-nostdin', '-y', '-protocol_whitelist', 'file',
                        '-framerate', str(fps), '-start_number', str(start), '-i', str(folder / '%05d.jpg'), *extra, '-frames:v', str(count),
                        '-vf', 'scale=in_color_matrix=bt601:in_range=pc:out_color_matrix=bt709:out_range=tv,format=yuv420p,'
                        'setparams=range=tv:colorspace=bt709:color_primaries=bt709:color_trc=bt709', '-c:v', 'libx264', '-threads', '4', '-preset', 'fast', '-crf', '17',
                        *tail, '-movflags', '+faststart', str(target)],
                       check=True, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, timeout=900)
    except (subprocess.CalledProcessError, subprocess.TimeoutExpired) as exc:
        target.unlink(missing_ok=True)
        raise ValueError('视频编码失败') from exc


def measured_video(path):
    """Read the encoded MP4 video track's sample count and media time, independent of the upload."""
    with Path(path).open('rb') as f:
        def children(start, end):
            boxes = {}
            while start + 8 <= end:
                f.seek(start)
                size, kind = struct.unpack('>I4s', f.read(8))
                header = 8
                if size == 1:
                    size, = struct.unpack('>Q', f.read(8))
                    header = 16
                if size == 0:
                    size = end - start
                if size < header or start + size > end:
                    raise ValueError('MP4 容器长度无效')
                boxes.setdefault(kind, []).append((start + header, start + size))
                start += size
            return boxes

        def one(bounds, name):
            return children(*bounds)[name][0]

        try:
            moov = one((0, f.seek(0, os.SEEK_END)), b'moov')
            for track in children(*moov)[b'trak']:
                media = one(track, b'mdia')
                f.seek(one(media, b'hdlr')[0] + 8)
                if f.read(4) != b'vide':
                    continue
                header = one(media, b'mdhd')[0]
                f.seek(header)
                version = f.read(1)[0]
                f.seek(header + (20 if version else 12))
                scale, duration = struct.unpack('>IQ' if version else '>II', f.read(12 if version else 8))
                table = one(one(media, b'minf'), b'stbl')
                f.seek(one(table, b'stsz')[0] + 8)
                frames, = struct.unpack('>I', f.read(4))
                return {'frames': frames, 'seconds': duration / scale}
        except (KeyError, IndexError, ZeroDivisionError, struct.error) as exc:
            raise ValueError('无法读取已编码的视频轨道') from exc
    raise ValueError('MP4 缺少视频轨道')


def parse_sound(value):
    if value is None:
        return None
    if not isinstance(value, dict) or set(value) != {'origin'} or type(value['origin']) not in (int, float) or not 0 <= value['origin'] <= 36000:
        raise ValueError('声音设置无效')
    return float(value['origin'])


def parse_shots(value, frames):
    if not isinstance(value, list) or len(value) > 200:
        raise ValueError('镜头表无效')
    for s in value:
        if (not isinstance(s, list) or len(s) != 2 or any(type(v) is not int for v in s) or not 0 <= s[0] < s[0] + s[1] <= frames):
            raise ValueError('镜头表无效')
    return value


def clip_library_files(root, active=()):
    """Index current previews and finished export files, without reading video data."""
    names = {'white-model': '白模预览', 'actors-comparison': '人物对比',
             'source-alignment': '原片对齐', 'cabin-overhead': '机舱俯视'}
    rows = []
    for folder, pattern in [('work', '*.mp4'), ('evidence/previs-exports', '*/*.mp4')]:
        for path in (root / folder).glob(pattern):
            if path.parent.name in active or not path.resolve().is_relative_to(root.resolve()) or not path.is_file():
                continue
            try:
                stat = path.stat()
            except FileNotFoundError:
                continue
            if not stat.st_size:
                continue
            if folder == 'work':
                name = names.get(path.stem, path.stem)
            else:
                name = '导演台导出' if path.stem == 'film' else path.stem.replace('shot-', '分镜 ')
                name += ' · ' + path.parent.name[:6]
                label = path.with_name('clip-name.txt')
                if path.stem == 'film' and label.is_file() and not label.is_symlink():
                    name = label.read_text()[:120] or name
            rows.append({'path': path.relative_to(root).as_posix(), 'name': name, 'time': stat.st_mtime})
    return sorted(rows, key=lambda row: (-row['time'], row['path']))


def film_routes(store, guard, body):
    sessions, heard = {}, {}

    def original(pid):
        """The project's original video and its seconds of sound; None and 0 without."""
        name = source_video(store.project(pid))
        path = store.ws(pid).path(name) if name else None
        if path is None or not path.is_file():
            return None, 0.0
        key = (str(path), path.stat().st_mtime_ns, path.stat().st_size)
        if key not in heard:
            if len(heard) > 200:
                heard.clear()
            heard[key] = sound_seconds(path)
        return path, heard[key]

    async def sound(request):
        await guard(request)
        _, seconds = await asyncio.to_thread(original, request.path_params['pid'])
        return JSONResponse({'sound': seconds > 0})

    def drop(sid):
        s = sessions.pop(sid, None)
        if s:
            shutil.rmtree(s['folder'], ignore_errors=True)

    def find(request):
        sid = request.path_params['sid']
        s = sessions.get(sid)
        if not s or s['project'] != request.path_params['pid']:
            raise ValueError('导出已中断，请重新开始')
        return sid, s

    async def clip_library(request):
        await guard(request)
        root = store.ws(request.path_params['pid']).root
        return JSONResponse(await asyncio.to_thread(clip_library_files, root, tuple(sessions)))

    async def inspect_films(request):
        await guard(request)
        pid = request.path_params['pid']
        store.project(pid)
        signature = request.query_params.get('play', '')
        if not re.fullmatch('[0-9a-f]{64}', signature):
            raise ValueError('剧本校验值无效')
        def read():
            records = []
            for path in store.ws(pid).path('evidence/previs-exports').glob('*/contract.json'):
                detail = json.loads(path.read_text())
                if detail.get('play') == signature:
                    try:
                        actual = measured_video(path.with_name('film.mp4'))
                    except (OSError, ValueError):
                        actual = {'frames': 0, 'seconds': 0}
                    records.append({'id': path.parent.name, 'fps': detail['fps'], **actual})
            return sorted(records, key=lambda v: v['id'])
        return JSONResponse({'films': await asyncio.to_thread(read)})

    async def begin(request):
        await guard(request)
        data = await body(request, 2000)
        project = store.project(request.path_params['pid'])
        signature = data.get('play')
        if signature is not None and (not isinstance(signature,str) or not re.fullmatch('[0-9a-f]{64}', signature)):
            raise ValueError('剧本校验值无效')
        name = data.get('clip_name', '')
        if not isinstance(name, str) or len(name) > 120:
            raise ValueError('镜头名称无效')
        values = [data.get(k) for k in ('width', 'height', 'fps', 'frames')]
        if any(type(v) is not int for v in values) or tuple(values[:2]) not in SIZES or values[2] not in RATES or not 1 <= values[3] <= MAX_FRAMES:
            raise ValueError('导出设置无效')
        for sid in [k for k, s in sessions.items() if not s['encoding'] and (s['project'] == project['id'] or time.time() - s['used'] > STALE)]:
            drop(sid)
        if len(sessions) >= MAX_SESSIONS:
            raise ValueError('正在导出其他影片，请稍后再试')
        root = Path(os.environ['SPATIAL_EXPORT_ROOT']) if os.getenv('SPATIAL_EXPORT_ROOT') else None
        if root:
            root.mkdir(parents=True, exist_ok=True)
        sid = uuid.uuid4().hex
        sessions[sid] = {'project': project['id'], 'size': tuple(values[:2]), 'fps': values[2], 'frames': values[3], 'used': time.time(),
                         'encoding': False, 'play': signature, 'clip_name': name, 'folder': Path(tempfile.mkdtemp(prefix='previs-film-', dir=root))}
        return JSONResponse({'id': sid}, 201)

    async def frames(request):
        await guard(request)
        sid, s = find(request)
        if s['encoding']:
            raise ValueError('正在编码')
        start = request.query_params.get('start', '')
        raw = bytearray()
        async for chunk in request.stream():
            raw.extend(chunk)
            if len(raw) > MAX_BATCH:
                raise ValueError('一次发送的画面过多')
        parts = split(bytes(raw))
        if not re.fullmatch(r'\d{1,5}', start) or not parts or int(start) + len(parts) > s['frames']:
            raise ValueError('画面编号无效')

        def write():
            for i, part in enumerate(parts):
                check_frame(part, s['size'])
                (s['folder'] / f'{int(start) + i:05d}.jpg').write_bytes(part)
        await asyncio.to_thread(write)
        s['used'] = time.time()
        return JSONResponse({'received': len(parts)})

    async def finish(request):
        await guard(request)
        sid, s = find(request)
        data = await body(request, 20_000)
        shots = parse_shots(data.get('shots', []), s['frames'])
        origin = parse_sound(data.get('sound'))
        if s['encoding']:
            raise ValueError('正在编码')
        missing = [i for i in range(s['frames']) if not (s['folder'] / f'{i:05d}.jpg').is_file()]
        if missing:
            raise ValueError(f'还缺 {len(missing)} 帧画面，请重新导出')
        track = None
        if origin is not None:
            video, seconds = await asyncio.to_thread(original, s['project'])
            track = (video, seconds, origin) if seconds else None
        s['encoding'] = True
        ws = store.ws(s['project'])
        base = f'evidence/previs-exports/{sid}'

        def work():
            out = ws.path(base)
            out.mkdir(parents=True, exist_ok=True)
            try:
                encode(s['folder'], s['fps'], 0, s['frames'], out / 'film.mp4', track)
                measured = measured_video(out / 'film.mp4')
                if measured['frames'] != s['frames'] or abs(measured['seconds'] - s['frames']/s['fps']) > .001:
                    raise ValueError(f"导出 MP4 与剧本不一致：实测 {measured['frames']} 帧 / {measured['seconds']:.3f} 秒，预期 {s['frames']} 帧 / {s['frames']/s['fps']:.3f} 秒")
                for i, (start, count) in enumerate(shots):
                    encode(s['folder'], s['fps'], start, count, out / f'shot-{i + 1:02d}.mp4', track)
                if s['clip_name']:
                    (out / 'clip-name.txt').write_text(s['clip_name'])
                if s['play']:
                    (out / 'contract.json').write_text(json.dumps({'play': s['play'], 'fps': s['fps']}))
                return measured
            except BaseException:
                shutil.rmtree(out, ignore_errors=True)
                raise
        try:
            measured = await asyncio.shield(asyncio.create_task(asyncio.to_thread(work)))
        finally:
            s['encoding'] = False
            drop(sid)
        return JSONResponse({'film': base + '/film.mp4', 'shots': [f'{base}/shot-{i + 1:02d}.mp4' for i in range(len(shots))],
                             **measured, 'sound': track is not None})

    async def cancel(request):
        await guard(request)
        sid, s = find(request)
        if not s['encoding']:
            drop(sid)
        return JSONResponse({'ok': True})

    return [Route('/api/projects/{pid}/clip-library', clip_library, methods=['GET']),
            Route('/api/projects/{pid}/film-health', inspect_films, methods=['GET']),
            Route('/api/projects/{pid}/film-sound', sound, methods=['GET']),
            Route('/api/projects/{pid}/film', begin, methods=['POST']),
            Route('/api/projects/{pid}/film/{sid}/frames', frames, methods=['POST']),
            Route('/api/projects/{pid}/film/{sid}/finish', finish, methods=['POST']),
            Route('/api/projects/{pid}/film/{sid}', cancel, methods=['DELETE'])]
