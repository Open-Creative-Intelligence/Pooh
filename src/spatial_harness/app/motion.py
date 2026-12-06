"""Validate a director's beat sheet and bake an immutable take in a private candidate workspace."""
import asyncio
import hashlib
import json
import math
import re
import shutil
import time
import uuid
from spatial_harness.agent.edit_context import scene_digest
from spatial_harness.core import Workspace

from starlette.responses import JSONResponse
from starlette.routing import Route

from spatial_harness.app.studio import atomic
from spatial_harness.blender.blender_provision import find_blender
from spatial_harness.blender.blender_runtime import blender_command
from spatial_harness.paths import skill_root

TEMPLATES = ('stand', 'walk', 'run', 'jump', 'vault', 'climb', 'sit', 'rise', 'fall', 'get_up',
             'turn', 'wave', 'point', 'push', 'take', 'poses')
LIMBS = ('hand_L', 'hand_R', 'foot_L', 'foot_R')
TAKE = re.compile(r'[0-9a-f]{32}')


def number(x, lo, hi):
    return type(x) in (float, int) and math.isfinite(x) and lo <= x <= hi


def vector(x, limit=1e5):
    return isinstance(x, list) and len(x) == 3 and all(number(v, -limit, limit) for v in x)


def name(x):
    return isinstance(x, str) and 0 < len(x) <= 200


def location(x):
    return vector(x) or x == {'here': True} or x == {'ground': True} or (isinstance(x, dict) and set(x) <= {'node', 'point'} and name(x.get('node'))
                         and ('point' not in x or vector(x['point'])))


def check_camera(c):
    if c is not None and (not isinstance(c,dict) or not vector(c.get('position')) or not vector(c.get('target')) or not number(c.get('fov',45), 3, 155) or not number(c.get('aspect',1.6), .2, 5)):
        raise ValueError('镜头参数无效')


class NeedsCorrection(ValueError):
    pass


def validate(plan):
    if not isinstance(plan, dict) or not name(plan.get('actor')) or not isinstance(plan.get('beats'), list) or not 1 <= len(plan['beats']) <= 40:
        raise ValueError('缺少选中的人物或动作节拍')
    if plan.get('representation','auto') not in ('auto','one','two','full'):
        raise ValueError('人物表示档位无效')
    view = plan.get('camera', {})
    if not isinstance(view, dict) or not vector(view.get('position')) or not vector(view.get('target')) or not number(view.get('fov'), 5, 150):
        raise ValueError('缺少拍摄机位')
    initial=plan.get('initial')
    if initial is not None and (not isinstance(initial,dict) or not vector(initial.get('position')) or not number(initial.get('yaw'),-360,360) or not number(initial.get('height'),.0001,1e4)):
        raise ValueError('人物初始姿态无效')
    last = 0
    for b in plan['beats']:
        if (not isinstance(b, dict) or not name(b.get('action')) or not number(b.get('start'), last, 60)
                or not number(b.get('end'), b['start'] + .08, 60) or not number(b.get('speed'), 0, 20)
                or not location(b.get('target')) or not all(b.get(k) == 'travel' or number(b.get(k), -360, 360) for k in ('body', 'head'))):
            raise ValueError('动作时间、目标、朝向或速度无效')
        if b.get('arrival', 'at') not in ('at', 'near', 'through'):
            raise ValueError('抵达方式应为 at、near 或 through')
        check_camera(b.get('camera'))
        last = b['end']
        if not isinstance(b.get('contacts'), list) or len(b['contacts']) > 12:
            raise ValueError('需要列出手脚接触点')
        for c in b['contacts']:
            if not isinstance(c, dict) or c.get('limb') not in LIMBS or not location(c.get('at')) or not number(c.get('from'), 0, 1) or not number(c.get('to'), c['from'], 1):
                raise ValueError('接触点需要手脚、目标和拍内时间')
        poses = b.get('poses', [])
        if not isinstance(poses, list) or len(poses) > 24:
            raise ValueError('关键姿势无效')
        prev = -1
        for p in poses:
            if (not isinstance(p, dict) or not number(p.get('at'), 0, 1) or p['at'] <= prev or
                    not number(p.get('hip'), .05, 1.8) or not number(p.get('lean'), -170, 170)
                    or not all(vector(p.get(k), 2) for k in LIMBS)):
                raise ValueError('关键姿势缺少重心、倾斜或四肢位置')
            prev = p['at']
        if poses:
            if len(poses) < 2 or poses[0]['at'] != 0 or poses[-1]['at'] != 1:
                raise NeedsCorrection('关键姿势需要覆盖整拍的开始和结束')
            b['template'] = 'poses'
        elif b.get('template') not in TEMPLATES or b.get('template') == 'poses':
            raise NeedsCorrection('关键姿势不足，需要在 Blender 中继续纠正')
    check_camera(plan.get('camera'))
    return plan


def motion_key(scripts, version, parent, plan):
    # The Blender worker reads scripts from disk on each bake, even on a long-lived server.
    fingerprint = hashlib.sha256()
    for file in sorted([*scripts.glob('previs_motion*.py'), scripts/'previs_person.py']):
        fingerprint.update(file.read_bytes())
    dimensions = scripts.parent / 'references/modeling/person-dimensions.json'
    if dimensions.is_file():
        fingerprint.update(dimensions.read_bytes())
    identity = [fingerprint.hexdigest(), version, parent, plan]
    return hashlib.sha256(json.dumps(identity, sort_keys=True, allow_nan=False).encode()).hexdigest()[:32]


def motion_routes(store, guard, body, *, allow_execution):
    active = {}

    async def bake(request):
        await guard(request)
        if not allow_execution:
            return JSONResponse({'error': '当前工作台未启用 Blender 执行'}, 403)
        data = await body(request, 240_000)
        pid = request.path_params['pid']
        project, ws = store.project(pid), store.ws(pid)
        if project['version'] != data.get('version'):
            return JSONResponse({'error': '场景版本已改变，请重新选人'}, 409)
        plan = data.get('plan')
        reason = None
        try:
            validate(plan)
        except NeedsCorrection as exc:
            reason = str(exc)
        parent = data.get('parent')
        source = project.get('model')
        if parent is not None:
            if not isinstance(parent, str) or not TAKE.fullmatch(parent):
                raise ValueError('动作版本无效')
            base = ws.path(f'evidence/motion/{parent}/work')
            previous = json.loads((base/'motion-check.json').read_text())
            if previous.get('version') != project['version'] or not previous.get('passed'):
                raise ValueError('原动作属于另一个模型版本')
            source = f'evidence/motion/{parent}/work/scene.glb'
        if not source or not ws.path(source).is_file():
            raise ValueError('没有可用白模')
        executable = find_blender()
        if not executable:
            raise ValueError('未找到 Blender')
        scripts = skill_root() / 'scripts'
        key = motion_key(scripts, project['version'], parent, plan)
        folder = ws.path(f'evidence/motion/{key}/work')
        if pid in active:
            return JSONResponse({'error': '这个项目正在生成动作'}, 409)
        active[pid] = key
        try:
            folder.mkdir(parents=True, exist_ok=True)
            report_file = folder/'motion-check.json'
            if not (report_file.exists() and (folder/'scene.glb').exists() and json.loads(report_file.read_text()).get('passed')):
                atomic(folder/'plan.json', plan)
                script = scripts/'previs_motion.py'
                if reason:
                    atomic(report_file, {'passed':False,'issues':[reason],'views':[]})
                else:
                    await execute(script, folder, executable, ws.path(source))
                if not report_file.is_file():
                    raise ValueError('没有生成动作报告')
            report = json.loads(report_file.read_text())
            report['source'] = source
            report['version'] = project['version']
            atomic(report_file, report)
            if store.project(pid)['version'] != project['version']:
                return JSONResponse({'error': '生成期间场景已改变'}, 409)
            return JSONResponse({'id': key, 'passed': report['passed'], 'issues': report['issues'],
                                 'editable': (folder/'editable.glb').is_file(),
                                 'report': f'evidence/motion/{key}/work/motion-check.json'})
        finally:
            active.pop(pid, None)

    async def execute(script, folder, executable, source):
        process = None
        try:
            with (folder/'blender.log').open('w') as log:
                process = await asyncio.create_subprocess_exec(
                    *blender_command(executable), '--factory-startup', '--disable-autoexec',
                    '-t', '2', '--python-exit-code', '1', '-P', str(script), '--', str(source),
                    str(folder/'plan.json'), str(folder), stdout=log, stderr=log)
                await asyncio.wait_for(process.wait(), 180)
            if process.returncode:
                lines=(folder/'blender.log').read_text(errors='replace').splitlines()
                cause=next((x for x in reversed(lines) if 'Error:' in x),'Blender 生成失败')
                atomic(folder/'motion-check.json', {'passed':False,'issues':[cause[:350]],'views':[]})
        except asyncio.TimeoutError:
            atomic(folder/'motion-check.json', {'passed':False,'issues':['Blender 动作超时'],'views':[]})
        finally:
            if process and process.returncode is None:
                process.kill()
                await process.wait()

    async def correction(request):
        await guard(request)
        if not allow_execution:
            return JSONResponse({'error':'当前工作台未启用执行'},403)
        pid,key=request.path_params['pid'],request.path_params['key']
        if not TAKE.fullmatch(key):raise ValueError('动作编号无效')
        ws=store.ws(pid);project=store.project(pid);folder=ws.path(f'evidence/motion/{key}/work')
        report=json.loads((folder/'motion-check.json').read_text())
        if report['version']!=project['version'] or report['passed']:raise ValueError('只能继续当前版本未通过的动作')
        payload=await body(request,6000)
        instruction=payload.get('instruction')
        if not isinstance(instruction,str) or not 0<len(instruction)<=4000:raise ValueError('动作说明无效')
        plan=json.loads((folder/'plan.json').read_text())
        jid=uuid.uuid4().hex
        branch=Workspace(ws.path(f'jobs/{jid}/branch'))
        shutil.copytree(ws.path('evidence'),branch.path('evidence'),dirs_exist_ok=True,ignore=shutil.ignore_patterns('motion','director'))
        shutil.copytree(folder,branch.path('work'),dirs_exist_ok=True)
        if not branch.path('work/scene.glb').is_file():shutil.copyfile(ws.path(report['source']),branch.path('work/scene.glb'))
        record={'id':jid,'version':project['version'],'instruction':instruction,'layer':'model',
                'mark':{'objects':[{'name':plan['actor'],'blender_name':plan['actor']}]},'references':project.get('references',[])}
        atomic(branch.path('evidence/feedback.json'),record)
        ctx='Use pooh-world, references/motion/director-beats.md. Correct the selected actor in work/plan.json. Read work/motion-check.json and both views. Start from work/scene.blend or import work/scene.glb. Preserve the set. '+instruction
        job={'id':jid,'feedback_id':jid,'status':'review','engine':'codex','backend':'codex','orchestrator':'codex',
             'model':None,'codex_effort':None,'base_version':project['version'],'base_scene_digest':scene_digest(ws),
             'resume_context':ctx,'created_at':time.time(),'events':[],'message':'动作等待继续纠正','motion_repair_only':True,
             'run_request':{'feedback_id':jid,'engine':'codex','backend':'codex','orchestrator':'codex'}}
        atomic(ws.path(f'jobs/{jid}/job.json'),job)
        return JSONResponse({'id':jid},201)

    return [Route('/api/projects/{pid}/motion', bake, methods=['POST']),
            Route('/api/projects/{pid}/motion/{key}/correction',correction,methods=['POST'])]
