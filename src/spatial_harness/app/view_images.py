"""Camera-conditioned image snapshots and explicit native Codex generation jobs."""
import asyncio
import base64
import hashlib
import io
import json
import math
import re
import shutil
import time
import uuid
from . import view_image_snapshot as snapshot
from . import view_image_look as looks
from . import view_image_edit as edits
from .view_image_sources import versions
from spatial_harness.agent import view_image_plan as plans
from spatial_harness.scene.view_image_scene import check_image

from PIL import Image
from starlette.responses import JSONResponse, Response
from starlette.routing import Route


def png(value):
    if not isinstance(value, str) or not value.startswith('data:image/png;base64,'):
        raise ValueError('需要 PNG 图片')
    try:
        raw = base64.b64decode(value.split(',', 1)[1], validate=True)
        with Image.open(io.BytesIO(raw)) as im:
            if im.format != 'PNG' or not 16 <= im.width <= 2048 or not 16 <= im.height <= 2048:
                raise ValueError()
            size = im.size
            im.verify()
        return raw, size
    except Exception:
        raise ValueError('图片无效或尺寸超限') from None


def camera_packet(c):
    if not isinstance(c, dict):
        raise ValueError('缺少相机')
    def vector(key, length):
        v = c.get(key)
        if not isinstance(v, list) or len(v) != length or not all(type(x) in (float, int) and math.isfinite(x) and abs(x) < 1e8 for x in v):
            raise ValueError('相机矩阵无效')
        return v
    p, q, projection = vector('position', 3), vector('quaternion', 4), vector('projection_matrix', 16)
    if abs(sum(x*x for x in q)-1) > .01 or not any(projection):
        raise ValueError('相机旋转或投影无效')
    # Three.js matrices are column-major. Verify invertibility, including off-axis intrinsics.
    import numpy as np
    if abs(float(np.linalg.det(np.array(projection).reshape(4, 4).T))) < 1e-12:
        raise ValueError('投影矩阵不可逆')
    width, height = c.get('width'), c.get('height')
    if any(type(v) is not int or not 16 <= v <= 2048 for v in (width, height)):
        raise ValueError('相机画幅无效')
    t = c.get('time_seconds')
    if type(t) not in (int, float) or not math.isfinite(t) or not 0 <= t <= 86400:
        raise ValueError('时间无效')
    return {'position': p, 'quaternion': q, 'projection_matrix': projection,
            'width': width, 'height': height, 'time_seconds': t,
            'matrix_layout': 'column-major', 'coordinates': 'glTF Y-up; camera local -Z forward, +Y up'}


def write_json(path, value):
    tmp = path.with_suffix('.' + uuid.uuid4().hex + '.tmp')
    tmp.write_text(json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False))
    tmp.replace(path)


def view_image_routes(store, guard, body, *, bridge=None, allow_execution=False):
    look_check_cache={}

    def locate(request):
        jid = request.path_params['jid']
        if not re.fullmatch('[a-f0-9]{32}', jid):
            raise ValueError('任务编号无效')
        folder = store.ws(request.path_params['pid']).path('evidence/view-images/' + jid)
        if not (folder/'task.json').is_file():
            raise ValueError('任务不存在')
        return folder

    async def jobs(request):
        await guard(request)
        pid = request.path_params['pid']; project = store.project(pid); ws = store.ws(pid)
        root = ws.path('evidence/view-images')
        if request.method == 'GET':
            jobs = [json.loads(p.read_text()) for p in root.glob('*/task.json')]
            for task in jobs:
                key = (pid, 'view-image-' + task['id'])
                if task['status'] in ('running', 'queued') and (key not in store.tasks or store.tasks[key].done()):
                    task.update(status='interrupted', message='服务中断，未自动重试；可手动重新生成。')
                    write_json(root/task['id']/'task.json', task)
            queued=sorted((t for t in jobs if t['status']=='queued'),key=lambda t:t.get('queued_at',t['created_at']))
            for position,t in enumerate(queued,1):t['queue_position']=position
            # Re-evaluate retained results without rewriting their historical records.
            for task in jobs:
                evidence=task if any(r.get('purpose')=='design-card' for r in task.get('references',[])) else next((t for t in reversed(sorted(jobs,key=lambda t:t.get('created_at',0))) if t.get('camera')==task.get('camera') and t.get('scene',{}).get('sha256')==task.get('scene',{}).get('sha256') and any(r.get('purpose')=='design-card' for r in t.get('references',[]))),None)
                if not evidence:continue
                for result in task.get('results',[]):
                    if result.get('deleted'):continue
                    key=(pid,result.get('sha256'),evidence['id'],evidence.get('plan_sha256'))
                    if key not in look_check_cache:
                        look_check_cache[key]=await asyncio.to_thread(looks.check,root/evidence['id'],evidence,ws.path(result['path']))
                        if len(look_check_cache)>256:look_check_cache.pop(next(iter(look_check_cache)))
                    result['look_checks']=look_check_cache[key]
            looks.mark_outdated(jobs)
            return JSONResponse({'jobs': sorted(jobs, key=lambda j:j['created_at'], reverse=True),
                'versions': versions(ws,project) if project.get('model') else {},
                'generation': {'automatic_available': allow_execution and bridge is not None,
                'provider':'codex_native_image_generation', 'handoff_available':True}})
        data = await body(request, 48_000_000)
        if project['version'] != data.get('version') or not project.get('model'):
            raise ValueError('场景版本已变化，请重新取景')
        folder = root/uuid.uuid4().hex
        c = camera_packet(data.get('camera'))
        folder.mkdir(parents=True)
        try:
            task = await snapshot.prepare(ws,project,data,folder,c,png)
            if store.project(pid)['version'] != project['version']:
                raise ValueError('场景版本已变化，请重新取景')
            write_json(folder/'task.json',task)
            await asyncio.to_thread(snapshot.package,folder)
        except BaseException:
            shutil.rmtree(folder)
            raise
        return JSONResponse(task,201)

    async def reference_binding(request):
        """Save a project reference's named target without changing the scene or results."""
        await guard(request)
        pid=request.path_params['pid']; project=store.project(pid); ws=store.ws(pid)
        data=await body(request,5000)
        rid=data.get('reference_id')
        if not any(r['id']==rid for r in project.get('references',[])):
            raise ValueError('请选择当前项目的原图')
        folder=ws.path('evidence/view-image-bindings');folder.mkdir(parents=True,exist_ok=True)
        path=folder/(rid+'.json')
        if data.get('purpose')!='design-card':
            path.unlink(missing_ok=True)
            return JSONResponse({'binding':None})
        jid=data.get('task_id','')
        if not isinstance(jid,str) or not re.fullmatch('[a-f0-9]{32}',jid):
            raise ValueError('请先读取当前场景的物体')
        from .view_image_sources import read
        task=read(ws.path('evidence/view-images/'+jid+'/task.json'))
        if task.get('scene',{}).get('sha256')!=snapshot.file_hash(ws.path(project['model'])):
            raise ValueError('场景版本已变化，请重新取景')
        obj=next((o for o in task.get('objects',[]) if o['asset_label']==data.get('person')),None)
        if not obj:raise ValueError('请选择对应人物或物体')
        binding=dict(reference_id=rid,purpose='design-card',person=obj['asset_label'],object_id=obj['id'],
            manual=True,note=str(data.get('note') or '')[:500],scene_sha256=task['scene']['sha256'])
        write_json(path,binding)
        return JSONResponse({'binding':binding})

    async def source_camera(request):
        """Project the review marks onto a real source photograph for a novel camera."""
        await guard(request)
        pid=request.path_params['pid']
        project=store.project(pid)
        ws=store.ws(pid)
        data=await body(request,5000)
        base=data.get('base_version',project['version'])
        choices=versions(ws,project)
        if base not in choices:
            raise ValueError('基准场景版本不存在')
        from .view_image_sources import catalogue, sampled
        from spatial_harness.scene.view_image_scene import match_camera
        cameras,*_=await asyncio.to_thread(catalogue,ws,project,choices[base])
        matched=match_camera(camera_packet(data.get('camera')),cameras,float(data['scene_scale']))
        s=next((s for s in cameras if s['source']==matched['setting']),None)
        return JSONResponse({**({k:s[k] for k in ('pose','width','height','fx','fy','cx','cy','source') if k in s} if s else {}),
            'cameras':[dict(camera_index=i,**cameras[i]) for i in sampled(list(range(len(cameras))),24)]})

    async def reference_catalogue(request):
        await guard(request)
        from .view_image_sources import picker_catalogue
        pid=request.path_params['pid']
        ws=store.ws(pid)
        catalog=await asyncio.to_thread(picker_catalogue,ws,store.project(pid))
        from spatial_harness.reconstruction.video_frames import command
        import os
        for video in catalog['videos']:
            raw=await command([os.environ.get('FFPROBE_BIN','ffprobe'),'-v','error','-protocol_whitelist','file,pipe',
                '-select_streams','v:0','-show_entries','stream=avg_frame_rate:format=duration','-of','json',str(ws.path(video['path']))])
            meta=json.loads(raw)
            num,den=meta['streams'][0]['avg_frame_rate'].split('/')
            video['fps']=float(num)/max(1,float(den))
            video['duration']=float(meta['format']['duration'])
        return JSONResponse(catalog)

    async def reference_preview(request):
        await guard(request)
        import tempfile
        from pathlib import Path
        from .view_image_sources import materialize
        pid=request.path_params['pid'];ws=store.ws(pid)
        data=await body(request,5000)
        with tempfile.TemporaryDirectory(prefix='pooh-reference-') as tmp:
            out=Path(tmp)/'preview.png'
            source=snapshot.source_override(ws,store.project(pid),data,out,png)
            if not out.exists():
                await materialize(ws,source,out)
            return Response(out.read_bytes(),media_type='image/png',headers={'Cache-Control':'no-store'})

    async def adopt_result(request):
        await guard(request)
        folder=locate(request);data=await body(request,1000)
        task=json.loads((folder/'task.json').read_text())
        index=data.get('index')
        if type(index) is not int or not 0<=index<len(task['results']) or type(data.get('accepted')) is not bool:
            raise ValueError('生成图片选择无效')
        if task['status'] in ('running','queued'):
            return JSONResponse({'error':'请等待生成结束'},409)
        if task['results'][index].get('deleted'):raise ValueError('该版本已删除')
        if data['accepted']:
            if (folder/'ids.png').is_file() and (folder/'depth.png').is_file():
                looks.establish(folder,task,index)
            else:
                task['results'][index]['look_unavailable']='Historical result has no aligned object/depth evidence'
        if data['accepted']:
            family=task.get('edit',{}).get('root_task',task['id'])
            for other in folder.parent.glob('*/task.json'):
                if other.parent==folder:continue
                sibling=json.loads(other.read_text())
                if (sibling.get('edit',{}).get('root_task') or sibling['id'])==family:
                    changed=False
                    for r in sibling.get('results',[]):
                        if r.get('accepted'):r['accepted']=False;changed=True
                    if changed:write_json(other,sibling)
        if data['accepted']:
            for i,r in enumerate(task['results']):
                if i!=index:r['accepted']=False
        task['results'][index]['accepted']=data['accepted']
        write_json(folder/'task.json',task)
        return JSONResponse(task)

    async def edit_sources(request):
        await guard(request);folder=locate(request);target=json.loads((folder/'task.json').read_text())
        visible={o['asset_label']:o['id'] for o in target.get('objects',[])};refs=[];seen=set()
        tasks=[json.loads(p.read_text()) for p in folder.parent.glob('*/task.json')]
        for task in sorted(tasks,key=lambda t:t.get('created_at',0),reverse=True):
            if task.get('scene',{}).get('sha256')!=target.get('scene',{}).get('sha256'):continue
            for index,result in enumerate(task.get('results',[])):
                if result.get('deleted'):continue
                for card in result.get('established_look',{}).get('cards',[]):
                    if not (result.get('accepted') or card.get('manual')) or card['label'] not in visible or card['label'] in seen:continue
                    seen.add(card['label']);refs.append(dict(purpose='design-card',person=card['label'],object_id=visible[card['label']],name=card['label'],path=card['path'],external=True,
                        source={'task_id':task['id'],'result_index':index,'look_key':card['key']},file=f"evidence/view-images/{task['id']}/{card['path']}"))
        if not any(r.get('purpose')=='established-look' for r in target.get('references',[])):
            evidence=next((t for t in sorted(tasks,key=lambda t:t.get('created_at',0),reverse=True) if t.get('camera')==target.get('camera') and t.get('scene',{}).get('sha256')==target.get('scene',{}).get('sha256') and any(r.get('purpose')=='established-look' for r in t.get('references',[]))),None)
            if evidence:
                i,ref=next((i,r) for i,r in enumerate(evidence['references']) if r.get('purpose')=='established-look')
                refs.append(dict(ref,external=True,source={'task_id':evidence['id'],'index':i},file=f"evidence/view-images/{evidence['id']}/{ref['path']}"))
        return JSONResponse({'references':refs})

    async def quick_edit(request):
        await guard(request)
        source=locate(request);data=await body(request,48_000_000)
        request_id=data.get('request_id')
        if not isinstance(request_id,str) or not re.fullmatch('[a-zA-Z0-9-]{16,80}',request_id):raise ValueError('缺少修改请求编号')
        pid=request.path_params['pid'];ws=store.ws(pid)
        jid=hashlib.sha256((source.name+request_id).encode()).hexdigest()[:32];folder=source.parent/jid
        if folder.exists():
            if not (folder/'task.json').exists():return JSONResponse({'error':'修改正在准备'},409)
            task=json.loads((folder/'task.json').read_text())
            return JSONResponse(task)
        folder.mkdir()
        try:
            if data.get('variant'):
                task=edits.clone_variant(source,folder)
                if not task.get('edit'):
                    parent=json.loads((source/'task.json').read_text())
                    task['edit']=dict(root_task=parent['id'],parent_task=parent['id'],parent_result=data.get('index',0),fast=False,variant=True)
            else:
                task=edits.prepare(ws,source,folder,data,png,store.project(pid))
                task=await edits.finish(ws,folder,task)
            write_json(folder/'task.json',task)
            await asyncio.to_thread(snapshot.package,folder)
        except BaseException:
            shutil.rmtree(folder);raise
        if task['status']=='reviewed' and data.get('submit',True):
            return await generate(request,folder_override=folder,sent_override={'plan_sha256':task['plan_sha256']})
        return JSONResponse(task,201)

    async def delete_version(request):
        await guard(request);folder=locate(request);data=await body(request,1000)
        task=json.loads((folder/'task.json').read_text());index=data.get('index')
        if type(index) is not int or not 0<=index<len(task.get('results',[])):raise ValueError('版本不存在')
        if task['results'][index].get('accepted'):raise ValueError('已采用的版本不能删除')
        task['results'][index]['deleted']=True
        write_json(folder/'task.json',task)
        return JSONResponse(task)

    async def establish_look(request):
        await guard(request)
        folder=locate(request);data=await body(request,8000)
        task=json.loads((folder/'task.json').read_text());index=data.get('index')
        if type(index) is not int or not 0<=index<len(task.get('results',[])):
            raise ValueError('生成图片选择无效')
        if task['status'] in ('running','queued'):
            return JSONResponse({'error':'请等待生成结束'},409)
        looks.establish(folder,task,index,temporary=True,crop=data.get('crop_fraction'),label=data.get('label'))
        write_json(folder/'task.json',task)
        return JSONResponse(task)

    edit_queue=asyncio.Lock()
    edit_keys=set()
    reviewing = set()

    async def review(request):
        await guard(request)
        folder=locate(request)
        data=await body(request,8000)
        task=json.loads((folder/'task.json').read_text())
        if task.get('status') not in ('ready_for_review','reviewed') or folder in reviewing:
            return JSONResponse({'error':'方案已锁定或正在核对'},409)
        if not allow_execution or bridge is None:
            return JSONResponse({'error':'当前工作台未启用生成执行。'},403)
        note=data.get('direction','')
        if not isinstance(note,str) or len(note)>2000:
            raise ValueError('描述过长')
        plan=task['plan']
        prior=plan.get('review')
        if prior and not note.strip():
            return JSONResponse(task)
        reviewing.add(folder)
        try:
            from spatial_harness.agent.codex_connection import CodexConnectionError
            try:
                review_start=time.time()
                reply,usage=await plans.review(bridge,folder,plan,note)
                task['review_seconds']=time.time()-review_start
            except CodexConnectionError as exc:
                return JSONResponse({'error':str(exc)},409)
            plan.update(review=reply,directions=[*plan.get('directions',[]),note] if note else plan.get('directions',[]))
            plan['prompt']=plans.instruction(plan)
            sha=plans.digest(plan)
            task.update(plan=plan,status='reviewed',plan_sha256=sha,review_usage=usage)
            (folder/'plan.json').write_bytes(plans.canonical(plan))
            (folder/'prompt.txt').write_text(plans.instruction(plan))
            write_json(folder/'task.json',task)
            snapshot.package(folder)
            return JSONResponse(task)
        finally:
            reviewing.discard(folder)

    async def result(request):
        await guard(request); folder = locate(request); data = await body(request, 16_000_000)
        task = json.loads((folder/'task.json').read_text())
        if task['status'] in ('queued','running') or folder in reviewing:
            raise ValueError('请先取消正在运行的出图任务，再导入图片')
        raw, size = png(data.get('image'))
        provider = data.get('provider','')
        if not isinstance(provider,str) or not 1<=len(provider)<=100:
            raise ValueError('请记录实际图片工具来源')
        path = folder/('result-'+uuid.uuid4().hex+'.png'); path.write_bytes(raw)
        task = json.loads((folder/'task.json').read_text())
        task['results'].append({'path':str(path.relative_to(store.ws(request.path_params['pid']).root)),
            'sha256':hashlib.sha256(raw).hexdigest(),'provider':provider,'width':size[0],'height':size[1],
            'created_at':time.time(),'quality_status':'unverified','provenance':'user_or_agent_imported'})
        if task.get('mode'):
            task['results'][-1]['checks']=check_image(folder,task,path)
            task['results'][-1]['look_checks']=looks.check(folder,task,path)
        task['status']='candidate_available'; write_json(folder/'task.json',task)
        return JSONResponse(task,201)

    def persist(folder, **fields):
        task = json.loads((folder/'task.json').read_text())
        task.update(fields, updated_at=time.time())
        write_json(folder/'task.json', task)
        return task

    async def generate(request, folder_override=None, sent_override=None):
        await guard(request)
        folder = folder_override or locate(request); pid=request.path_params['pid']; jid=folder.name
        key = (pid, 'view-image-' + jid)
        if not allow_execution or bridge is None:
            return JSONResponse({'error':'当前工作台未启用生成执行。'},403)
        sent=sent_override if sent_override is not None else await body(request,1000)
        task = json.loads((folder/'task.json').read_text())
        sha=sent.get('plan_sha256')
        if (folder in reviewing or not sha or sha!=task.get('plan_sha256') or
                sha!=plans.digest(task.get('plan'))):
            return JSONResponse({'error':'请先核对并确认当前方案'},409)
        if key in store.tasks and not store.tasks[key].done():
            return JSONResponse(task,202)
        if task['status']=='candidate_available':
            return JSONResponse(task)
        if task['status']!='reviewed':
            return JSONResponse({'error':'此方案已提交，请重新准备'},409)
        if not task.get('edit') and (bridge.execution_lock.locked() or any(not t.done() for t in store.tasks.values())):
            return JSONResponse({'error':'Codex 正在执行另一项任务，请等待结束后再生成。'},409)
        from spatial_harness.agent.codex_connection import CodexConnectionError
        from spatial_harness.agent.view_image_runtime import generation_inputs, run
        generation_inputs(folder, dict(task,confirmed_plan_sha256=sha))
        try:
            if not task.get('edit') and not (await bridge.status())['connected']:
                return JSONResponse({'error':'请在“账号与 ChatGPT”中连接后再生成图片。'},409)
            caps = {'imageGeneration':True} if task.get('edit') else await bridge._rpc('modelProvider/capabilities/read', {})
            if caps.get('imageGeneration') is not True:
                return JSONResponse({'error':'当前 Codex 连接没有图片生成能力，请更新 Codex 或检查账号。'},409)
        except CodexConnectionError as exc:
            return JSONResponse({'error':str(exc)},503)
        # Recheck after await: two simultaneous browser requests must not start two turns.
        if key in store.tasks and not store.tasks[key].done():
            return JSONResponse(json.loads((folder/'task.json').read_text()),202)
        if not task.get('edit') and (bridge.execution_lock.locked() or any(not t.done() for t in store.tasks.values())):
            return JSONResponse({'error':'已有任务开始，请等待结束后再生成。'},409)
        latest=json.loads((folder/'task.json').read_text())
        if folder in reviewing or latest.get('plan_sha256')!=sha or latest['status']!='reviewed':
            return JSONResponse({'error':'方案已更新或已提交，请重新核对'},409)
        task=persist(folder,queued_at=time.time(),confirmed_plan_sha256=sha,status='queued',message='已提交，正在连接 Codex 图片工具…',generation_automatic=True,error=None)
        async def execute_body():
            def progress(status,message,**fields):persist(folder,status=status,message=message,**fields)
            try:
                await asyncio.to_thread(snapshot.package,folder)
                if task.get('edit'):
                    while bridge.execution_lock.locked() or any(not t.done() for k,t in store.tasks.items() if k!=key and k not in edit_keys):await asyncio.sleep(.5)
                started=time.time();persist(folder,generation_started_at=started)
                output=await run(bridge,folder,task,progress)
                path=folder/('result-'+uuid.uuid4().hex+'.png');path.write_bytes(output['raw'])
                current=json.loads((folder/'task.json').read_text())
                current['results'].append({'path':str(path.relative_to(store.ws(pid).root)),
                    'sha256':hashlib.sha256(output['raw']).hexdigest(),'provider':'Codex native image generation',
                    'width':output['size'][0],'height':output['size'][1],'created_at':time.time(),
                    'quality_status':'unverified','provenance':'codex_app_server_image_generation',
                    'thread_id':output['thread_id'],'turn_id':output['turn_id'],
                    'timing':{'queue_seconds':started-task.get('queued_at',started),'generation_seconds':time.time()-started,'review_seconds':task.get('review_seconds',0),'kind':'quick' if task.get('edit',{}).get('fast') else 'full'}})
                current['results'][-1]['checks']=check_image(folder,task,path)
                current['results'][-1]['look_checks']=looks.check(folder,task,path)
                if task.get('edit') and (folder/'edit-mask.png').exists():
                    current['results'][-1]['edit_checks']=edits.outside_difference(folder,path)
                write_json(folder/'generation-usage.json', output['usage'])
                if isinstance(output.get('revised_prompt'),str):
                    (folder/'executed-prompt.txt').write_text(output['revised_prompt'])
                persist(folder,results=current['results'],status='candidate_available',message='图片已生成，请核对检查结果。',
                    usage=output['usage'],model=output['model'],finished_at=time.time())
            except asyncio.CancelledError:
                persist(folder,status='cancelled',message='已停止等待，并请求取消图片生成。',finished_at=time.time())
                raise
            except (ValueError,CodexConnectionError) as exc:
                persist(folder,status='failed',message=str(exc),error=str(exc),finished_at=time.time())
            except Exception:
                persist(folder,status='failed',message='出图或保存失败，请检查连接和存储空间；没有自动重试。',finished_at=time.time())
        async def execute():
            if task.get('edit'):
                async with edit_queue:await execute_body()
            else:await execute_body()
        if task.get('edit'):edit_keys.add(key)
        store.tasks[key]=asyncio.create_task(execute())
        return JSONResponse(task,202)

    async def comparison(request):
        """Freeze a paired control with identical image bytes and human-reviewed direction."""
        await guard(request)
        folder=locate(request)
        data=await body(request,1000)
        task=json.loads((folder/'task.json').read_text())
        if (task.get('mode')!='new_view' or task.get('comparison_of') or task['status']!='candidate_available'
                or not task.get('confirmed_plan_sha256') or data.get('plan_sha256')!=task['confirmed_plan_sha256']):
            raise ValueError('需要已确认的新视角结果才能做对照')
        jid=uuid.uuid4().hex
        dest=folder.with_name(jid)
        dest.mkdir()
        try:
            for path in folder.iterdir():
                if path.name in ('task.json','handoff.zip','generation-usage.json','executed-prompt.txt') or path.name.startswith('result-'):
                    continue
                shutil.copy2(path,dest/path.name)
            if data.get('method')=='legacy':
                from . import view_image_baseline as baseline
                from . import view_image_sources as sources
                ws=store.ws(request.path_params['pid']);project=store.project(request.path_params['pid'])
                cameras,bundle,manifest,video=sources.catalogue(ws,project,task['before_scene']['path'])
                scene=sources.read(folder/'scene-info.json')
                refs,_=baseline.choose(ws,project,bundle,manifest,video,task['comparison'],scene,'new_view')
                frozen=[]
                for i,ref in enumerate(refs,1):
                    path=dest/f'baseline-reference-{i}.png'
                    await sources.materialize(ws,ref,path)
                    frozen.append(dict(ref,path=path.name,sha256=hashlib.sha256(path.read_bytes()).hexdigest()))
                task['references']=frozen
                images=plans.ordered('new_view',frozen)
                for image in images:
                    image['sha256']=hashlib.sha256((dest/image['path']).read_bytes()).hexdigest()
                task['plan'].update(images=images,logical_images=images,scene_info=baseline.scene_text(scene),comparison_method='legacy-v2',controls=['render'],cast=[])
                task['plan'].pop('review',None)
                task['plan']['initial_direction']='\n'.join(task['plan'].get('directions',[]))
                task.update(controls=['render'],comparison_method='legacy-v2')
            else:
                task['plan'].update(scene_info='')
            task['plan'].update(comparison_of=task['confirmed_plan_sha256'])
            task['plan']['prompt']=plans.instruction(task['plan'])
            task.update(id=jid,comparison_of=folder.name,status='ready_for_review' if data.get('method')=='legacy' else 'reviewed',created_at=time.time(),
                        results=[],generation_automatic=False,plan_sha256=plans.digest(task['plan']))
            for k in ('confirmed_plan_sha256','finished_at','usage','message','error','updated_at','thread_id','turn_id','model'):
                task.pop(k,None)
            for k in ('package','guide','annotated'):
                task[k]=task[k].replace(folder.name,jid)
            (dest/'plan.json').write_bytes(plans.canonical(task['plan']))
            (dest/'prompt.txt').write_text(plans.instruction(task['plan']))
            write_json(dest/'task.json',task)
            snapshot.package(dest)
        except Exception:
            shutil.rmtree(dest)
            raise
        return JSONResponse(task,201)

    async def cancel(request):
        await guard(request); folder=locate(request)
        key=(request.path_params['pid'],'view-image-'+request.path_params['jid'])
        running=store.tasks.get(key)
        if running and not running.done():
            running.cancel();await asyncio.gather(running,return_exceptions=True)
            # Cancellation before the coroutine's first instruction also needs a terminal state.
            current=json.loads((folder/'task.json').read_text())
            if current['status'] in ('queued','running'):
                persist(folder,status='cancelled',message='已取消出图。')
        return JSONResponse(json.loads((folder/'task.json').read_text()))

    return [Route('/api/projects/{pid}/view-images',jobs,methods=['GET','POST']),
            Route('/api/projects/{pid}/view-images/source-camera',source_camera,methods=['POST']),
            Route('/api/projects/{pid}/view-images/reference-binding',reference_binding,methods=['POST']),
            Route('/api/projects/{pid}/view-images/sources',reference_catalogue,methods=['GET']),
            Route('/api/projects/{pid}/view-images/reference-preview',reference_preview,methods=['POST']),
            Route('/api/projects/{pid}/view-images/{jid}/edit-sources',edit_sources,methods=['GET']),
            Route('/api/projects/{pid}/view-images/{jid}/quick-edit',quick_edit,methods=['POST']),
            Route('/api/projects/{pid}/view-images/{jid}/delete-version',delete_version,methods=['POST']),
            Route('/api/projects/{pid}/view-images/{jid}/look',establish_look,methods=['POST']),
            Route('/api/projects/{pid}/view-images/{jid}/adopt',adopt_result,methods=['POST']),
            Route('/api/projects/{pid}/view-images/{jid}/plan',review,methods=['POST']),
            Route('/api/projects/{pid}/view-images/{jid}/generate',generate,methods=['POST']),
            Route('/api/projects/{pid}/view-images/{jid}/comparison',comparison,methods=['POST']),
            Route('/api/projects/{pid}/view-images/{jid}/cancel',cancel,methods=['POST']),
            Route('/api/projects/{pid}/view-images/{jid}/results',result,methods=['POST'])]
