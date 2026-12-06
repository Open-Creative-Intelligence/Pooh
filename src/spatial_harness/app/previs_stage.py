"""The director's play (actors, blocking, scale), stored once per project.

Unlike scene drafts it is not tied to a scene version: accepting a new white model keeps the play. `checked_version` says
which model it was last placed on, so the page can re-check the floor. `revision` stops two pages overwriting each other.
Same rules as web/previs-stage-core.js.
"""
from __future__ import annotations
import asyncio, json, math, re
from starlette.responses import JSONResponse
from starlette.routing import Route
from spatial_harness.app.studio import atomic

SCHEMA = 'pooh.previs.v7'  # older plays (v2–v6) are upgraded by the page when read
HANDS = ('wave', 'point', 'talk', 'phone', 'think', 'arms_crossed', 'hands_hips', 'clap', 'cheer', 'salute', 'hold', 'drink')
ACTS = ('stand', 'sit', 'sit_type', 'sit_ground', 'kneel', 'squat', 'lie', 'bow', 'wave', 'point', 'talk', 'phone', 'think', 'arms_crossed',
        'hands_hips', 'clap', 'cheer', 'salute', 'hold', 'push', 'drink', 'fight', 'look_around', 'dance')
BODIES = ('man', 'woman', 'child', 'elder', 'heavy', 'slim')
PATH = 'evidence/studio/previs-stage.json'


def empty():
    return {'schema': SCHEMA, 'scale': {'units': 1, 'calibrated': False}, 'hide_animated': False, 'checked_version': None,
            'portrait': False, 'length': None, 'actors': [], 'crowds': [], 'props': [], 'set': [], 'cameras': [], 'cuts': [], 'surfaces': []}


def number(value, low, high):
    return type(value) in (int, float) and math.isfinite(value) and low <= value <= high


def point(value):
    return isinstance(value, list) and len(value) == 3 and all(number(v, -1e6, 1e6) for v in value)


def fields(value, names, message):
    if not isinstance(value, dict) or set(value) != set(names):
        raise ValueError(message)


def representation_fields(value, names, message):
    if isinstance(value, dict) and 'representation' in value:
        if value['representation'] not in ('auto', 'one', 'two', 'full'):
            raise ValueError('人物表示档位无效')
        names = [*names, 'representation']
    fields(value, names, message)


def validate(doc):
    # surfaces (what a floor is made of, set by hand) was added later; a play without it has none
    fields({k: v for k, v in doc.items() if k not in ('surfaces', 'motion_take', 'image_frames', 'image_covers', 'source_time_origin')} if isinstance(doc, dict) else doc,
           ['schema', 'scale', 'hide_animated', 'checked_version', 'portrait', 'length', 'actors', 'crowds', 'props', 'set', 'cameras', 'cuts'], '预演格式不支持')
    location = 'source_time_origin' in doc
    if location and not number(doc['source_time_origin'],0,86400):
        raise ValueError('原片时间无效')
    camera_time = 86400 if location else 60
    take = doc.get('motion_take')
    if take is not None:
        if isinstance(take,dict) and 'editable' in take and type(take['editable']) is not bool:
            raise ValueError('动作版本无效')
        fields(take, ['id', 'version','duration']+(['editable'] if isinstance(take,dict) and 'editable' in take else []), '动作版本无效')
        if not all(isinstance(take[k],str) and re.fullmatch(r'[0-9a-f]{32}', take[k]) for k in ('id','version')) or not number(take['duration'], .08, 60):
            raise ValueError('动作版本无效')
    surfaces = doc.get('surfaces', [])
    if not isinstance(surfaces, list) or len(surfaces) > 300:
        raise ValueError('地面材质设置无效')
    for e in surfaces:
        fields(e, ['node', 'kind'], '地面材质设置无效')
        if not isinstance(e['node'], str) or not 1 <= len(e['node']) <= 160 or e['kind'] not in ('hard', 'water', 'sand', 'ice'):
            raise ValueError('地面材质设置无效')
    if len({e['node'] for e in surfaces}) != len(surfaces):
        raise ValueError('地面材质设置无效')
    if doc['schema'] != SCHEMA or type(doc['hide_animated']) is not bool:
        raise ValueError('预演格式不支持')
    if type(doc['portrait']) is not bool or doc['length'] is not None and not number(doc['length'], .1, camera_time):
        raise ValueError('预演格式不支持')
    version = doc['checked_version']
    if version is not None and not (isinstance(version, str) and len(version) <= 80):
        raise ValueError('预演格式不支持')
    fields(doc['scale'], ['units', 'calibrated'], '预演比例无效')
    if not number(doc['scale']['units'], 1e-6, 1e6) or type(doc['scale']['calibrated']) is not bool:
        raise ValueError('预演比例无效')
    actors = doc['actors']
    if not isinstance(actors, list) or len(actors) > 24:
        raise ValueError('演员过多')
    for a in actors:
        representation_fields(a, ['id', 'name', 'color', 'height', 'body', 'keys'], '演员设置无效')
        if (not isinstance(a['id'], str) or not re.fullmatch(r'[A-Za-z0-9_-]{1,64}', a['id'])
                or not isinstance(a['name'], str) or len(a['name']) > 40
                or not isinstance(a['color'], str) or not re.fullmatch('#[0-9a-fA-F]{6}', a['color'])
                or not number(a['height'], .5, 2.5) or a['body'] not in BODIES):
            raise ValueError('演员设置无效')
    ids = {a['id'] for a in actors}
    if len(ids) != len(actors):
        raise ValueError('演员编号重复')
    for a in actors:
        if not isinstance(a['keys'], list) or not 1 <= len(a['keys']) <= 200:
            raise ValueError('走位点无效')
        last = -1
        for k in a['keys']:
            fields(k, ['t', 'position', 'act', 'hands', 'look', 'yaw'], '走位点无效')
            if not number(k['t'], 0, 60) or k['t'] <= last:
                raise ValueError('走位时间无效')
            last = k['t']
            if (not isinstance(k['position'], list) or len(k['position']) != 3 or not all(number(v, -1e6, 1e6) for v in k['position'])
                    or k['act'] not in ACTS or k['hands'] is not None and k['hands'] not in HANDS):
                raise ValueError('走位点无效')
            if k['look'] is not None and (not isinstance(k['look'], str) or k['look'] == a['id'] or k['look'] not in ids | {'camera'}):
                raise ValueError('看向对象无效')
            if k['yaw'] is not None and not number(k['yaw'], -1e4, 1e4):
                raise ValueError('朝向无效')
    crowds = doc['crowds']
    if not isinstance(crowds, list) or len(crowds) > 20:
        raise ValueError('群众设置无效')
    for c in crowds:
        representation_fields(c, ['id', 'name', 'position', 'yaw', 'rows', 'cols', 'spacing', 'jitter', 'seed', 'act', 'body', 'color'], '群众设置无效')
        if (not isinstance(c['id'], str) or not re.fullmatch(r'[A-Za-z0-9_-]{1,64}', c['id'])
                or not isinstance(c['name'], str) or len(c['name']) > 40 or not point(c['position']) or not number(c['yaw'], -360, 360)
                or any(type(c[k]) is not int for k in ('rows', 'cols', 'seed')) or not 1 <= c['rows'] <= 20 or not 1 <= c['cols'] <= 20
                or not 0 <= c['seed'] <= 1e9 or not number(c['spacing'], .5, 5) or not number(c['jitter'], 0, 1)
                or c['act'] not in (*ACTS, 'mix') or c['body'] not in (*BODIES, 'mix')
                or c['color'] is not None and (not isinstance(c['color'], str) or not re.fullmatch('#[0-9a-fA-F]{6}', c['color']))):
            raise ValueError('群众设置无效')
    if len({c['id'] for c in crowds}) != len(crowds):
        raise ValueError('群众设置无效')
    if sum(c['rows'] * c['cols'] for c in crowds) > 400:
        raise ValueError('群众最多 400 人')
    props = doc['props']
    if not isinstance(props, list) or len(props) > 60:
        raise ValueError('道具设置无效')
    for p in props:
        fields(p, ['id', 'name', 'parts', 'keys', 'held'], '道具设置无效')
        if (not isinstance(p['id'], str) or not re.fullmatch(r'[A-Za-z0-9_-]{1,64}', p['id']) or p['id'] in ids
                or not isinstance(p['name'], str) or len(p['name']) > 40 or not isinstance(p['parts'], list) or not 1 <= len(p['parts']) <= 40
                or not isinstance(p['keys'], list) or not 1 <= len(p['keys']) <= 200):
            raise ValueError('道具设置无效')
        for q in p['parts']:
            fields(q, ['shape', 'size', 'at', 'rot', 'color'], '道具形体无效')
            if (q['shape'] not in ('box', 'sphere', 'cylinder', 'cone') or not point(q['size']) or not all(.002 <= v <= 60 for v in q['size'])
                    or not point(q['at']) or not all(abs(v) <= 60 for v in q['at']) or not point(q['rot']) or not all(abs(v) <= 360 for v in q['rot'])
                    or not isinstance(q['color'], str) or not re.fullmatch('#[0-9a-fA-F]{6}', q['color'])):
                raise ValueError('道具形体无效')
        last = -1
        for k in p['keys']:
            fields(k, ['t', 'position', 'yaw'], '道具走位无效')
            if not number(k['t'], 0, 60) or k['t'] <= last or not point(k['position']) or not number(k['yaw'], -1e4, 1e4):
                raise ValueError('道具走位无效')
            last = k['t']
        if p['held'] is not None:
            fields(p['held'], ['actor', 'hand'], '道具设置无效')
            if not isinstance(p['held']['actor'], str) or p['held']['actor'] not in ids or p['held']['hand'] not in ('left', 'right'):
                raise ValueError('道具设置无效')
    if len({p['id'] for p in props}) != len(props):
        raise ValueError('道具设置无效')
    edits = doc['set']
    if not isinstance(edits, list) or len(edits) > 80:
        raise ValueError('布景设置无效')
    for e in edits:
        representation_fields(e, ['id', 'name', 'nodes', 'pivot', 'move', 'yaw', 'hidden'], '布景设置无效')
        if (not isinstance(e['id'], str) or not 1 <= len(e['id']) <= 160 or not isinstance(e['name'], str) or len(e['name']) > 80
                or not isinstance(e['nodes'], list) or not 1 <= len(e['nodes']) <= 600
                or not all(isinstance(n, str) and 1 <= len(n) <= 160 for n in e['nodes'])
                or not point(e['pivot']) or not point(e['move']) or not number(e['yaw'], -360, 360) or type(e['hidden']) is not bool):
            raise ValueError('布景设置无效')
    if len({e['id'] for e in edits}) != len(edits):
        raise ValueError('布景设置无效')
    cameras = doc['cameras']
    if not isinstance(cameras, list) or len(cameras) > (124 if location else 24):
        raise ValueError('机位过多')
    frames = doc.get('image_frames', [])
    camera_ids = {c.get('id') for c in cameras if isinstance(c, dict)}
    if not isinstance(frames, list) or len(frames) > 200:
        raise ValueError('出图帧无效')
    for f in frames:
        fields(f, ['id', 'camera', 't', 'selected', 'version'], '出图帧无效')
        if (not isinstance(f['id'], str) or not re.fullmatch(r'[A-Za-z0-9_-]{1,64}', f['id'])
                or f['camera'] not in camera_ids or not number(f['t'], 0, camera_time) or type(f['selected']) is not bool
                or f['version'] is not None and (not isinstance(f['version'], str) or len(f['version']) > 80)):
            raise ValueError('出图帧无效')
    if len({f['id'] for f in frames}) != len(frames):
        raise ValueError('出图帧编号重复')
    covers = doc.get('image_covers', {})
    if not isinstance(covers, dict) or any(k not in camera_ids or not isinstance(v, str) or not re.fullmatch(r'evidence/view-images/[a-f0-9]{32}/result-[a-f0-9]{32}\.png', v) for k, v in covers.items()):
        raise ValueError('镜头封面无效')
    for c in cameras:
        fields(c, ['id', 'name', 'keys', 'follow'], '机位设置无效')
        if (not isinstance(c['id'], str) or not re.fullmatch(r'[A-Za-z0-9_-]{1,64}', c['id'])
                or not isinstance(c['name'], str) or len(c['name']) > 40 or not isinstance(c['keys'], list) or len(c['keys']) > 1801):
            raise ValueError('机位设置无效')
        last = -1
        for k in c['keys']:
            fields(k, ['id', 'name', 't', 'position', 'target', 'focal', 'ease', 'roll'], '关键帧无效')
            if (not number(k['t'], 0, camera_time) or k['t'] <= last or not point(k['position']) or not point(k['target'])
                    or not number(k['focal'], 8, 400) or k['ease'] not in ('smooth', 'linear') or not number(k['roll'], -180, 180)
                    or not isinstance(k['id'], str) or len(k['id']) > 64 or not isinstance(k['name'], str) or len(k['name']) > 40):
                raise ValueError('关键帧无效')
            last = k['t']
        f = c['follow']
        if f is None:
            continue
        thing, look = (f.get('thing'), f.get('look')) if isinstance(f, dict) else (None, None)  # both were added later
        fields({k: v for k, v in f.items() if k not in ('thing', 'look', 'gaze')} if isinstance(f, dict) else f,
               ['mode', 'actor', 'over', 'size', 'angle', 'lift', 'zoom', 'focal'], '跟拍设置无效')
        if thing is not None:
            fields(thing, ['id', 'name', 'nodes'], '跟拍设置无效')
            if (not isinstance(thing['id'], str) or not 1 <= len(thing['id']) <= 160 or not isinstance(thing['name'], str) or len(thing['name']) > 80
                    or not isinstance(thing['nodes'], list) or not 1 <= len(thing['nodes']) <= 600
                    or not all(isinstance(n, str) and 1 <= len(n) <= 160 for n in thing['nodes'])):
                raise ValueError('跟拍设置无效')
        if isinstance(f, dict) and 'gaze' in f:
            g = -1
            if f['mode'] != 'pov' or not isinstance(f['gaze'], list) or not 1 <= len(f['gaze']) <= 40:
                raise ValueError('视线设置无效')
            for e in f['gaze']:
                fields(e, ['t', 'look', 'thing', 'point'], '视线设置无效')
                if (not number(e['t'], 0, 60) or e['t'] <= g or e['point'] is not None and not point(e['point'])
                        or e['look'] is not None and (not isinstance(e['look'], str) or not re.fullmatch(r'[A-Za-z0-9_-]{1,64}', e['look']))):
                    raise ValueError('视线设置无效')
                g = e['t']
                x = e['thing']
                if x is not None:
                    fields(x, ['id', 'name', 'nodes'], '视线设置无效')
                    if (not isinstance(x['id'], str) or not 1 <= len(x['id']) <= 160 or not isinstance(x['name'], str) or len(x['name']) > 80
                            or not isinstance(x['nodes'], list) or not 1 <= len(x['nodes']) <= 600
                            or not all(isinstance(n, str) and 1 <= len(n) <= 160 for n in x['nodes'])):
                        raise ValueError('视线设置无效')
        if look is not None and (not isinstance(look, str) or look not in ids | {p['id'] for p in props}):
            raise ValueError('跟拍设置无效')
        if (f['mode'] not in ('aim', 'follow', 'pov') or (f['actor'] is not None if thing is not None else not isinstance(f['actor'], str) or f['actor'] not in ids)
                or f['over'] is not None and (not isinstance(f['over'], str) or f['over'] not in ids or f['over'] == f['actor'])
                or f['size'] not in ('wide', 'full', 'mid', 'close', 'over') or not number(f['angle'], -360, 360)
                or not number(f['lift'], -5, 20) or not number(f['zoom'], .2, 5) or not number(f['focal'], 8, 400)):
            raise ValueError('跟拍设置无效')
    known = {c['id'] for c in cameras}
    if len(known) != len(cameras):
        raise ValueError('机位编号重复')
    if not isinstance(doc['cuts'], list) or len(doc['cuts']) > 200:
        raise ValueError('镜头过多')
    last = -1
    for i, c in enumerate(doc['cuts']):
        fields(c, ['t', 'camera'], '镜头表无效')
        if not number(c['t'], 0, camera_time) or c['t'] <= last or i == 0 and c['t'] != 0 or not isinstance(c['camera'], str) or c['camera'] not in known:
            raise ValueError('镜头表无效')
        last = c['t']
    return doc


def previs_stage_routes(store, guard, body):
    locks = {}

    async def stage(request):
        await guard(request)
        pid = request.path_params['pid']
        project = store.project(pid)
        path = store.ws(pid).path(PATH)

        def current():
            return json.loads(path.read_text()) if path.exists() else {'revision': 0, 'document': empty()}
        if request.method == 'GET':
            return JSONResponse(current())
        data = await body(request, 1_500_000)
        if not isinstance(data, dict) or type(data.get('revision')) is not int:
            raise ValueError('预演格式不支持')
        document = validate(data.get('document'))
        async with locks.setdefault(project['id'], asyncio.Lock()):
            saved = current()
            if data['revision'] != saved['revision']:
                return JSONResponse({'error': '这场戏已在别处改过', 'conflict': True, 'revision': saved['revision']}, status_code=409)
            record = {'revision': saved['revision'] + 1, 'document': document}
            atomic(path, record)
        return JSONResponse({'saved': True, 'revision': record['revision']})

    return [Route('/api/projects/{pid}/previs-stage', stage, methods=['GET', 'PUT'])]
