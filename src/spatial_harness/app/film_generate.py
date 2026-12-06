"""From the white-model film to a finished one, with a video model the operator runs.

Pooh ships no model and downloads none. The operator names backends in a JSON file (POOH_VIDEO_BACKENDS); without it nothing
here is offered. Pooh cuts the exported film into guides the model accepts, writes job.json, runs the operator's command with
the job folder as its only argument, then trims, joins and adds the original sound. See docs/video-generation.md.
"""
from __future__ import annotations
import asyncio, json, os, re, shutil, signal, subprocess, time, uuid
from pathlib import Path
from starlette.responses import JSONResponse
from starlette.routing import Route
from spatial_harness.agent.codex_connection import CodexConnectionError
from spatial_harness.app.director import jpeg, source_video
from spatial_harness.app.film_export import converter, sound_seconds
from spatial_harness.app.studio import atomic

ACTIVE = ('queued', 'running')
FPS = 24
MAX_REFERENCES = 6
KEYS = {'id', 'name', 'command', 'width', 'height', 'min_frames', 'max_frames', 'step', 'offset', 'notice', 'timeout_seconds', 'prompt', 'first_frame'}


def backends(path=None):
    """The operator's backends, checked. Never anything that came over HTTP."""
    path = path or os.getenv('POOH_VIDEO_BACKENDS')
    if not path:
        return {}
    out = {}
    data = json.loads(Path(path).read_text())
    if not isinstance(data, list) or len(data) > 10:
        raise ValueError('POOH_VIDEO_BACKENDS must be a list of backends')
    for b in data:
        if not isinstance(b, dict) or set(b) - KEYS or not re.fullmatch(r'[a-z0-9-]{1,40}', str(b.get('id', ''))) or b['id'] in out:
            raise ValueError('A video backend has an unknown field or a bad id')
        if not isinstance(b.get('command'), list) or not b['command'] or not all(isinstance(c, str) and c for c in b['command']):
            raise ValueError('command must be a list of words')
        numbers = {'width': (128, 4096), 'height': (128, 4096), 'min_frames': (1, 2000), 'max_frames': (1, 2000), 'step': (1, 500), 'offset': (0, 500), 'timeout_seconds': (10, 172800)}
        b = {'name': b['id'], 'min_frames': 1, 'step': 1, 'offset': 0, 'notice': '', 'timeout_seconds': 14400, 'prompt': 'facts', 'first_frame': False, **b}
        for key, (low, high) in numbers.items():
            if type(b.get(key)) is not int or not low <= b[key] <= high:
                raise ValueError(f'{key} must be a whole number from {low} to {high}')
        if b['prompt'] not in ('facts', 'six-part') or type(b['first_frame']) is not bool:
            raise ValueError('prompt must be facts or six-part, first_frame true or false')
        if b['width'] % 2 or b['height'] % 2 or aligned(b['min_frames'], b) > b['max_frames']:
            raise ValueError('No clip length fits min_frames, max_frames, step and offset')
        out[b['id']] = b
    return out


def aligned(frames, backend):
    """The next clip length the model takes: offset + a multiple of step."""
    frames = max(frames, backend['min_frames'])
    return backend['offset'] + -(-max(0, frames - backend['offset']) // backend['step']) * backend['step']


def plan(total, starts, backend):
    """Clips [(first, frames, padded length)] covering the film. A clip holds as many whole shots as fit, so the look stays the
    same across their cuts; only a shot too long for one clip is cut inside."""
    top = backend['max_frames']
    while aligned(top, backend) > backend['max_frames']:
        top -= 1
    edges = [s for s in sorted(set(starts)) if 0 < s < total] + [total]
    out, first = [], 0
    while first < total:
        fit = [e for e in edges if first < e <= first + top]
        end = max(fit) if fit else first + top
        out.append((first, end - first, aligned(end - first, backend)))
        first = end
    return out


def fitted(width, height, box):
    """The picture inside the model's frame: (width, height), even, not larger than box."""
    scale = min(box[0] / width, box[1] / height)
    return tuple(max(2, min(b, int(round(v * scale / 2)) * 2)) for v, b in zip((width, height), box))


def run(args, message, timeout=900):
    try:
        return subprocess.run([converter(), '-hide_banner', '-loglevel', 'error', '-nostdin', '-y', '-protocol_whitelist', 'file', *map(str, args)],
                              check=True, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, timeout=timeout)
    except (subprocess.CalledProcessError, subprocess.TimeoutExpired) as exc:
        raise ValueError(message) from exc


def info(path):
    """(width, height, frames) of a video, read from what it really decodes to."""
    if not path.is_file():
        raise ValueError('视频后端没有交出结果')
    try:
        r = subprocess.run([converter(), '-hide_banner', '-nostdin', '-protocol_whitelist', 'file', '-i', str(path), '-map', '0:v:0', '-f', 'null', '-'], stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, timeout=600)
    except subprocess.TimeoutExpired as exc:
        raise ValueError('生成的视频读不出来') from exc
    text = r.stderr.decode('utf-8', 'replace')
    size, count = re.search(r'Video:.*?\b(\d{2,5})x(\d{2,5})\b', text), re.findall(r'frame=\s*(\d+)', text)
    if r.returncode or not size or not count:
        raise ValueError('生成的视频读不出来')
    return int(size[1]), int(size[2]), int(count[-1])


def framed(size, box):
    """Fit a picture into the model's frame; the thin bars repeat its edge instead of being black."""
    iw, ih = fitted(*size, box)
    left, top = (box[0] - iw) // 2, (box[1] - ih) // 2
    right, bottom = box[0] - iw - left, box[1] - ih - top
    return (f'scale={iw}:{ih},pad={box[0]}:{box[1]}:{left}:{top},setsar=1'
            + (f',fillborders=left={left}:right={right}:top={top}:bottom={bottom}:mode=smear' if left or right or top or bottom else ''))


def guide(film, first, frames, padded, size, box, target):
    run(['-i', film, '-vf', f'trim=start_frame={first}:end_frame={first + frames},setpts=PTS-STARTPTS,{framed(size, box)},'
         f'tpad=stop_mode=clone:stop={padded - frames}', '-r', FPS, '-frames:v', padded, '-an', '-c:v', 'libx264', '-threads', '4',
         '-crf', '16', '-pix_fmt', 'yuv420p', target], '准备引导视频失败')


def sheet(clip, frames, target):
    """Twelve moments of a clip on one picture."""
    run(['-i', clip, '-vf', f"select='not(mod(n\\,{max(1, frames // 12)}))',scale=480:-2,tile=4x3", '-frames:v', 1, '-fps_mode', 'vfr', '-q:v', 3, target], '准备引导视频失败')


def assemble(clips, size, box, sound, target):
    """clips: [(file, frames to keep)]; size: the white film's picture; sound: (video, seconds, origin) or None."""
    iw, ih = fitted(*size, box)
    args, chain, total = [], [], sum(n for _, n in clips)
    for i, (path, n) in enumerate(clips):
        args += ['-i', path]
        chain.append(f'[{i}:v:0]trim=end_frame={n},setpts=PTS-STARTPTS,scale={box[0]}:{box[1]},crop={iw}:{ih},setsar=1,fps={FPS},format=yuv420p[v{i}]')
    chain.append(''.join(f'[v{i}]' for i in range(len(clips))) + f'concat=n={len(clips)}:v=1:a=0[v]')
    tail = ['-map', '[v]']
    if sound and sound[2] < sound[1] - .01:
        args += ['-ss', f'{sound[2]:.6f}', '-i', sound[0]]
        chain.append(f'[{len(clips)}:a:0]aresample=async=1:first_pts=0,apad[a]')
        tail += ['-map', '[a]', '-c:a', 'aac', '-b:a', '160k', '-t', f'{total / FPS:.6f}']
    run([*args, '-filter_complex', ';'.join(chain), *tail, '-frames:v', total, '-c:v', 'libx264', '-threads', '4', '-preset', 'medium', '-crf', '17', '-movflags', '+faststart', target], '拼接成片失败')


def text(value, limit, message):
    if not isinstance(value, str) or len(value) > limit:
        raise ValueError(message)
    return value.strip()


def parse(data, known):
    if not isinstance(data, dict) or set(data) - {'backend', 'export', 'starts', 'shots', 'scene', 'look', 'references', 'seed', 'confirmed', 'origin', 'sound', 'first', 'model', 'effort'}:
        raise ValueError('生成设置无效')
    backend = known.get(data.get('backend'))
    if not backend:
        raise ValueError('没有这个视频后端')
    if backend['notice'] and data.get('confirmed') is not True:
        raise ValueError('请先确认你有权使用这个模型')
    if not re.fullmatch('[a-f0-9]{32}', str(data.get('export', ''))):
        raise ValueError('生成设置无效')
    starts, shots, seed, origin = data.get('starts'), data.get('shots'), data.get('seed', 0), data.get('origin', 0)
    if not isinstance(starts, list) or not 1 <= len(starts) <= 200 or any(type(s) is not int or not 0 <= s < 1800 for s in starts) or starts[0] != 0 or starts != sorted(set(starts)):
        raise ValueError('生成设置无效')
    if not isinstance(shots, list) or len(shots) != len(starts) or type(seed) is not int or not 0 <= seed < 2 ** 31 \
            or type(origin) not in (int, float) or not 0 <= origin <= 36000 or type(data.get('sound', True)) is not bool:
        raise ValueError('生成设置无效')
    first = data.get('first')
    if first is not None and not (backend['first_frame'] and (first == 'original' or isinstance(first, str) and first.startswith('data:'))):
        raise ValueError('首帧无效')
    for key, pattern in (('model', r'[A-Za-z0-9._:/-]{1,200}'), ('effort', r'[a-z0-9_-]{1,32}')):
        if data.get(key) is not None and not (isinstance(data[key], str) and re.fullmatch(pattern, data[key])):
            raise ValueError('模型设置不正确')
    refs = data.get('references', [])
    if not isinstance(refs, list) or len(refs) > MAX_REFERENCES:
        raise ValueError('参考图无效')
    return backend, {'export': data['export'], 'starts': starts, 'shots': [text(s, 2000, '生成设置无效') for s in shots], 'scene': text(data.get('scene', ''), 6000, '生成设置无效'),
                     'look': text(data.get('look', ''), 2000, '生成设置无效'), 'seed': seed, 'origin': float(origin), 'sound': data.get('sound', True), 'first': 'original' if first == 'original' else 'upload' if first else None,
                     'model': data.get('model'), 'effort': data.get('effort')}, [jpeg(r, 2048) for r in refs]


def generate_routes(store, guard, body, *, bridge=None, allow_execution=False):
    running = {}

    def base(pid):
        store.project(pid)
        return store.ws(pid).path('evidence/generate')

    def known():
        try:
            return backends() if allow_execution else {}
        except (OSError, ValueError):
            return {}

    def current(pid, folder):
        job = json.loads((folder / 'status.json').read_text())
        if job['status'] in ACTIVE and ((pid, folder.name) not in running or running[pid, folder.name].done()):
            job.update(status='interrupted', message='服务重启，这次没有完成。')
            atomic(folder / 'status.json', job)
        progress = folder / 'progress.json'
        if job['status'] in ACTIVE and progress.is_file():
            try:
                p = json.loads(progress.read_text())
                job['progress'] = max(0.0, min(1.0, float(p.get('value', 0))))
                job['stage'] = str(p.get('stage', ''))[:120]
            except (ValueError, TypeError, AttributeError):
                pass
        return job

    async def work(pid, folder, backend, request, save):
        project, ws = store.project(pid), store.ws(pid)
        film = ws.path(f"evidence/previs-exports/{request['export']}") / 'film.mp4'
        width, height, frames = await asyncio.to_thread(info, film)
        box = (backend['width'], backend['height']) if (width >= height) == (backend['width'] >= backend['height']) else (backend['height'], backend['width'])
        clips = plan(frames, request['starts'], backend)
        save(status='running', message='正在准备引导视频…', clips=len(clips))
        entries = []
        for i, (first, count, padded) in enumerate(clips):
            await asyncio.to_thread(guide, film, first, count, padded, (width, height), box, folder / f'guide-{i + 1:02d}.mp4')
            shots = [{'start': max(0, s - first) / FPS, 'text': t} for s, e, t in zip(request['starts'], request['starts'][1:] + [frames], request['shots']) if s < first + count and e > first]
            entries.append({'guide': f'guide-{i + 1:02d}.mp4', 'output': f'clip-{i + 1:02d}.mp4', 'frames': padded, 'keep_frames': count, 'shots': shots})
        if request['first']:
            picture = folder / 'first-input.jpg'
            if request['first'] == 'original':
                name = source_video(project)
                if not name or not ws.path(name).is_file():
                    raise ValueError('这个项目没有原视频')
                await asyncio.to_thread(run, ['-ss', f"{request['origin']:.6f}", '-i', ws.path(name), '-frames:v', 1, '-q:v', 2, picture], '取首帧失败')
            cover = f'scale={width}:{height}:force_original_aspect_ratio=increase,crop={width}:{height}'
            await asyncio.to_thread(run, ['-i', picture, '-vf', f'{cover},{framed((width, height), box)}', '-frames:v', 1, folder / 'first-01.png'], '取首帧失败')
            entries[0]['first'] = 'first-01.png'
        if backend['prompt'] == 'six-part':
            await write_prompts(folder, entries, request, save)
        refs = sorted(p.name for p in folder.glob('reference-*.jpg'))
        atomic(folder / 'job.json', {'schema': 'pooh.video-job.v1', 'fps': FPS, 'width': box[0], 'height': box[1], 'seed': request['seed'], 'scene': request['scene'],
                                     'look': request['look'], 'references': refs, 'clips': entries})
        save(message='视频模型正在生成…', stage='')
        # The model's own environment only: no keys of this service go along.
        env = {k: v for k, v in os.environ.items() if not re.search(r'KEY|TOKEN|SECRET|PASSWORD|CREDENTIAL', k, re.I)}
        with (folder / 'backend.log').open('wb') as log:
            proc = await asyncio.create_subprocess_exec(*backend['command'], str(folder), stdin=asyncio.subprocess.DEVNULL, stdout=log, stderr=log, cwd=folder, env=env, start_new_session=True)
            try:
                code = await asyncio.wait_for(proc.wait(), backend['timeout_seconds'])
            except asyncio.TimeoutError:
                raise ValueError('视频后端超时，已停止') from None
            finally:
                if proc.returncode is None:
                    for sig, wait in ((signal.SIGTERM, 10), (signal.SIGKILL, 5)):
                        try:
                            os.killpg(proc.pid, sig)
                            await asyncio.wait_for(asyncio.shield(proc.wait()), wait)
                            break
                        except ProcessLookupError:
                            break
                        except asyncio.TimeoutError:
                            continue
        if code:
            raise ValueError('视频后端报错，详见 backend.log')
        save(message='正在拼接成片…')
        done = []
        for e in entries:
            path = folder / e['output']
            if path.is_symlink():
                raise ValueError('视频后端没有交出结果')
            if (await asyncio.to_thread(info, path))[2] < e['keep_frames']:
                raise ValueError('生成的视频比引导视频短，没有拼接')
            done.append((path, e['keep_frames']))
        sound, name = None, source_video(project)
        if request['sound'] and name and ws.path(name).is_file():
            seconds = await asyncio.to_thread(sound_seconds, ws.path(name))
            sound = (ws.path(name), seconds, request['origin']) if seconds else None
        await asyncio.to_thread(assemble, done, (width, height), box, sound, folder / 'film.mp4')
        save(status='done', message='', film=f'evidence/generate/{folder.name}/film.mp4', sound=sound is not None, finished_at=time.time())

    async def write_prompts(folder, entries, request, save):
        from spatial_harness.agent import director_runtime, film_prompt
        if bridge is None:
            raise ValueError('写提示词需要连接 Codex')
        stills = sorted(folder.glob('reference-*.jpg'))
        for i, e in enumerate(entries):
            save(message='Codex 正在写画面说明…', stage=f'{i + 1} / {len(entries)}')
            picture = folder / f'sheet-{i + 1:02d}.jpg'
            await asyncio.to_thread(sheet, folder / e['guide'], e['frames'], picture)
            cuts = [s['start'] for s in e['shots'][1:]]
            facts = {'seconds': e['frames'] / FPS, 'cuts': [film_prompt.stamp(t) for t in cuts], 'shots': [s['text'] for s in e['shots']], 'what_happens_in_the_original_video': request['scene'],
                     'look': request['look'], 'first_frame': 'first' in e}
            if e['frames'] > e['keep_frames']:
                facts['held_still_from'] = f"the last {(e['frames'] - e['keep_frames']) / FPS:.2f} seconds repeat the last picture"
            text, problems = film_prompt.request_text(facts), None
            for _ in range(2):  # one answer and, when it does not fit the rules, one correction
                out = await director_runtime.run(bridge, folder, {}, lambda status, message: None, image=picture,
                                                 sources=[*stills, *([folder / e['first']] if 'first' in e else [])], model=request['model'], effort=request['effort'],
                                                 instructions=film_prompt.INSTRUCTIONS, text=text)
                fields, problems = film_prompt.read(out['reply'], cuts)
                if not problems:
                    break
                text = film_prompt.request_text(facts) + '\n\nYour previous reply was:\n' + out['reply'][:20000] + '\nCorrect this and send one complete JSON reply:\n- ' + '\n- '.join(problems)
            if problems:
                raise ValueError('画面说明没有写合格，没有生成：' + problems[0])
            e['prompt'] = fields

    async def jobs(request):
        await guard(request)
        pid = request.path_params['pid']
        root = base(pid)
        if request.method == 'GET':
            items = [current(pid, p.parent) for p in root.glob('*/status.json')] if root.is_dir() else []
            return JSONResponse({'backends': [{k: b[k] for k in ('id', 'name', 'notice', 'prompt', 'first_frame')} for b in known().values()], 'jobs': sorted(items, key=lambda j: j['created_at'])[-20:]})
        if not allow_execution:
            return JSONResponse({'error': '当前工作台未启用生成。'}, 403)
        sent = await body(request, 18_000_000)
        backend, wanted, refs = parse(sent, known())
        first = jpeg(sent['first'], 4096) if wanted['first'] == 'upload' else None
        if backend['prompt'] == 'six-part' and (bridge is None or bridge.execution_lock.locked() or any(not t.done() for t in store.tasks.values())):
            return JSONResponse({'error': 'Codex 正在执行另一项任务，请等待结束后再试。' if bridge else '写提示词需要连接 Codex'}, 409)
        film = store.ws(pid).path(f"evidence/previs-exports/{wanted['export']}") / 'film.mp4'
        if not film.is_file():
            raise ValueError('先导出白模影片')
        if any(not t.done() for t in running.values()):
            return JSONResponse({'error': '正在生成另一条影片，请等它结束。'}, 409)
        jid = uuid.uuid4().hex
        folder = root / jid
        folder.mkdir(parents=True)
        for i, raw in enumerate(refs):
            (folder / f'reference-{i + 1}.jpg').write_bytes(raw)
        if first:
            (folder / 'first-input.jpg').write_bytes(first)
        job = {'id': jid, 'created_at': time.time(), 'backend': backend['id'], 'name': backend['name'], 'status': 'queued', 'message': '正在排队…', 'film': None}
        atomic(folder / 'request.json', wanted)
        atomic(folder / 'status.json', job)

        def save(**fields):
            job.update(fields)
            atomic(folder / 'status.json', job)

        async def execute():
            try:
                await work(pid, folder, backend, wanted, save)
            except asyncio.CancelledError:
                save(status='cancelled', message='已停止。', finished_at=time.time())
                raise
            except (ValueError, CodexConnectionError) as exc:
                save(status='failed', message=str(exc), finished_at=time.time())
            except Exception:
                save(status='failed', message='生成出错，没有自动重试。', finished_at=time.time())
        for key in [k for k, t in running.items() if t.done()]:
            del running[key]
        running[pid, jid] = asyncio.create_task(execute())
        return JSONResponse(job, 202)

    async def one(request):
        await guard(request)
        pid, jid = request.path_params['pid'], request.path_params['jid']
        if not re.fullmatch('[a-f0-9]{32}', jid):
            raise ValueError('无效任务编号')
        folder = base(pid) / jid
        if not (folder / 'status.json').is_file():
            raise FileNotFoundError('没有这条生成记录')
        if request.method == 'DELETE':
            task = running.get((pid, jid))
            if task and not task.done():
                task.cancel()
                await asyncio.wait({task}, timeout=20)
        return JSONResponse(current(pid, folder))

    return [Route('/api/projects/{pid}/generate', jobs, methods=['GET', 'POST']),
            Route('/api/projects/{pid}/generate/{jid}', one, methods=['GET', 'DELETE'])]
