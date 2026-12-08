"""Director turns of the previs stage: request in, agent reply out, both kept per project under evidence/director.

The reply is data. The page turns it into a draft and the person accepts or discards it; nothing here changes the play.
"""
from __future__ import annotations
import asyncio, base64, binascii, io, json, re, time, uuid
from PIL import Image
from starlette.responses import JSONResponse
from starlette.routing import Route
from spatial_harness.app import project_notes
from spatial_harness.app.studio import atomic

ACTIVE = ('queued', 'running')


def text(value, limit, message, empty=False):
    if not isinstance(value, str) or len(value) > limit or not (empty or value.strip()):
        raise ValueError(message)
    return value


def jpeg(value, side):
    if not isinstance(value, str) or not value.startswith('data:image/jpeg;base64,') or len(value) > 5_000_000:
        raise ValueError('截图格式不正确')
    try:
        raw = base64.b64decode(value.split(',', 1)[1], validate=True)
        with Image.open(io.BytesIO(raw)) as im:
            if im.format != 'JPEG' or max(im.size) > side:
                raise ValueError
            im.verify()
    except (ValueError, OSError, binascii.Error):
        raise ValueError('截图格式不正确') from None
    return raw


def parse_request(data):
    if not isinstance(data, dict) or set(data) - {'instruction', 'shown', 'context', 'history', 'repair', 'review', 'image', 'source', 'model', 'effort', 'agent'}:
        raise ValueError('导演要求格式不正确')
    request = {'instruction': text(data.get('instruction'), 4000, '请输入不超过 4000 字的要求')}
    agent = data.get('agent', 'codex')
    if agent not in ('codex', 'minimax', 'deepseek-harness'):
        raise ValueError('请选择支持的导演 Agent 连接。')
    if 'agent' in data:
        request['agent'] = agent
    context = data.get('context')
    if not isinstance(context, dict) or len(json.dumps(context, allow_nan=False)) > 300_000:
        raise ValueError('场景信息过大或不正确')
    request['context'] = context
    history = data.get('history', [])
    if not isinstance(history, list) or len(history) > 6:
        raise ValueError('导演要求格式不正确')
    request['history'] = [{k: text(h.get(k) if isinstance(h, dict) else None, 6000, '导演要求格式不正确', True) for k in ('instruction', 'reply', 'outcome')} for h in history]
    repair = data.get('repair')
    if repair is not None:
        if not isinstance(repair, dict) or not isinstance(repair.get('problems'), list) or not 1 <= len(repair['problems']) <= 60:
            raise ValueError('导演要求格式不正确')
        request['repair'] = {'reply': text(repair.get('reply'), 100_000, '导演要求格式不正确'),
                             'problems': [text(p, 400, '导演要求格式不正确') for p in repair['problems']]}
    review = data.get('review')
    if review is not None:
        if not isinstance(review, dict) or set(review) != {'measures'} or not isinstance(review['measures'], list) or not 1 <= len(review['measures']) <= 12 \
                or len(json.dumps(review, allow_nan=False)) > 60_000 or data.get('image') is None:
            raise ValueError('看片信息不正确')
        request['review'] = {'measures': review['measures']}
    for key, pattern in (('model', r'[A-Za-z0-9._:/-]{1,200}'), ('effort', r'[a-z0-9_-]{1,32}')):
        value = data.get(key)
        if key == 'model' and agent != 'codex':
            pattern = r'[^\x00-\x1f]{1,1000}'
        if value is not None and not (isinstance(value, str) and re.fullmatch(pattern, value)):
            raise ValueError('模型设置不正确')
        request[key] = value
    raw = None
    if data.get('image') is not None:
        raw = jpeg(data['image'], 2600)
    return request, raw


def parse_source(data):
    """The original video as the page saw it: up to four sheets of frames and the facts about them. None when absent."""
    source = data.get('source')
    if source is None:
        return None, []
    message = '原视频画面不正确，请刷新页面再发'
    if not isinstance(source, dict) or set(source) != {'images', 'facts'} or not isinstance(source['images'], list) or not 1 <= len(source['images']) <= 4:
        raise ValueError(message)
    facts = source['facts']
    if (not isinstance(facts, dict) or not isinstance(facts.get('moments'), list) or not 4 <= len(facts['moments']) <= 60
            or not all(isinstance(m, dict) and isinstance(m.get('t'), (int, float)) for m in facts['moments']) or len(json.dumps(facts, allow_nan=False)) > 60_000):
        raise ValueError(message)
    try:
        return facts, [jpeg(v, 2700) for v in source['images']]
    except ValueError:
        raise ValueError(message) from None


def source_video(project):
    """The project's original video, as the page chooses it (scene-animation.js sourceVideoPath)."""
    videos = project.get('videos') or []
    return project.get('synced_source_video') or (videos[0].get('path') if len(videos) == 1 else None)


def director_routes(store, guard, body, *, bridge=None, allow_execution=False, connections=None):
    def root(pid):
        store.project(pid)
        return store.ws(pid).path('evidence/director')

    def read(path):
        return json.loads(path.read_text())

    def task_of(pid, jid):
        return store.tasks.get((pid, 'director-' + jid))

    def folder_of(request):
        jid = request.path_params['jid']
        if not re.fullmatch('[a-f0-9]{32}', jid):
            raise ValueError('无效任务编号')
        folder = root(request.path_params['pid']) / jid
        if not (folder / 'turn.json').is_file():
            raise FileNotFoundError('没有这条导演记录')
        return jid, folder

    def current(pid, folder):
        turn = read(folder / 'turn.json')
        task = task_of(pid, folder.name)
        if turn['status'] in ACTIVE and (task is None or task.done()):
            turn.update(status='interrupted', message='服务重启，这次没有完成。')
            atomic(folder / 'turn.json', turn)
        return turn

    async def turns(request):
        await guard(request)
        pid = request.path_params['pid']
        base = root(pid)
        if request.method == 'GET':
            folders = [p.parent for p in base.glob('*/turn.json')] if base.is_dir() else []
            items = sorted((current(pid, f) for f in folders), key=lambda t: t['created_at'])[-30:]
            return JSONResponse({'turns': items})
        sent = await body(request, 14_000_000)
        data, raw = parse_request(sent)
        data['source'], sheets = parse_source(sent)
        agent_bridge = (connections or {}).get(data.get('agent', 'codex'), bridge if data.get('agent', 'codex') == 'codex' else None)
        if not allow_execution or agent_bridge is None:
            return JSONResponse({'error': '当前工作台未启用 agent 执行。'}, 403)
        if agent_bridge.execution_lock.locked() or any(not t.done() for t in store.tasks.values()):
            return JSONResponse({'error': 'Codex 正在执行另一项任务，请等待结束后再试。'}, 409)
        video = source_video(store.project(pid))
        source_intent = data['context'].get('source_animation_intent')
        inspect_source = source_intent in ('info', 'preview') and 'review' not in data and 'repair' not in data
        if video and not sheets and not inspect_source:
            return JSONResponse({'error': '这个项目有原视频，agent 必须先看原视频。请刷新页面再发。'}, 400)
        from spatial_harness.agent import director_runtime
        from spatial_harness.agent.codex_connection import CodexConnectionError
        try:
            await agent_bridge.validate_model(data['model'])
            await agent_bridge.validate_effort(data['model'], data['effort'])
        except CodexConnectionError as exc:
            return JSONResponse({'error': str(exc)}, 400)
        if agent_bridge.execution_lock.locked() or any(not t.done() for t in store.tasks.values()):
            return JSONResponse({'error': 'Codex 正在执行另一项任务，请等待结束后再试。'}, 409)
        jid = uuid.uuid4().hex
        folder = base / jid
        folder.mkdir(parents=True)
        image = None
        if raw:
            image = folder / 'view.jpg'
            image.write_bytes(raw)
        pictures = []
        for i, sheet in enumerate(sheets):
            pictures.append(folder / f'source-{i + 1}.jpg')
            pictures[-1].write_bytes(sheet)
        notes_sha, section = project_notes.snapshot(store.ws(pid).root, folder)
        if section:
            data['project_notes'] = section
        atomic(folder / 'request.json', data)
        turn = {'id': jid, 'agent': data.get('agent', 'codex'), 'project_notes_sha256': notes_sha, 'created_at': time.time(), 'instruction': data['instruction'], 'marks': len(data['context'].get('marks') or []),
                'repair': 'repair' in data, 'review': 'review' in data, 'status': 'queued', 'message': '', 'reply': None, 'outcome': None}
        if inspect_source:
            turn['source_animation_intent'] = source_intent
        atomic(folder / 'turn.json', turn)

        def persist(**fields):
            turn.update(fields)
            atomic(folder / 'turn.json', turn)

        async def execute():
            try:
                out = await director_runtime.run(agent_bridge, folder, data, lambda status, message: persist(status=status, message=message),
                                                 image=image, sources=pictures, model=data['model'], effort=data['effort'])
                persist(status='done', message='', reply=out['reply'], model=out['model'], usage=out['usage'], finished_at=time.time())
            except asyncio.CancelledError:
                persist(status='cancelled', message='已停止。', finished_at=time.time())
                raise
            except (ValueError, CodexConnectionError) as exc:
                persist(status='failed', message=str(exc), finished_at=time.time())
            except Exception:
                persist(status='failed', message='导演 agent 出错，没有自动重试。', finished_at=time.time())
        store.tasks[(pid, 'director-' + jid)] = asyncio.create_task(execute())
        return JSONResponse(turn, 202)

    async def one(request):
        await guard(request)
        pid = request.path_params['pid']
        jid, folder = folder_of(request)
        if request.method == 'DELETE':
            task = task_of(pid, jid)
            if task and not task.done():
                task.cancel()
                await asyncio.wait({task}, timeout=8)
            turn = current(pid, folder)
            if turn['status'] in ACTIVE:  # cancelled before it started
                turn.update(status='cancelled', message='已停止。')
                atomic(folder / 'turn.json', turn)
            return JSONResponse(turn)
        if request.method == 'PATCH':
            data = await body(request, 2000)
            if data.get('outcome') not in ('accepted', 'discarded', 'invalid', 'answered'):
                raise ValueError('无效的结果')
            turn = current(pid, folder)
            if turn['status'] in ACTIVE:
                raise ValueError('任务还在进行')
            if data.get('motion_repair'):
                key=data['motion_repair']
                if not isinstance(key,str) or not re.fullmatch('[a-f0-9]{32}',key) or not store.ws(pid).path(f'evidence/motion/{key}/work/motion-check.json').is_file():
                    raise ValueError('动作候选无效')
                turn['motion_repair']=key
            turn['outcome'] = data['outcome']
            atomic(folder / 'turn.json', turn)
            return JSONResponse(turn)
        return JSONResponse(current(pid, folder))

    return [Route('/api/projects/{pid}/director', turns, methods=['GET', 'POST']),
            Route('/api/projects/{pid}/director/{jid}', one, methods=['GET', 'PATCH', 'DELETE'])]
