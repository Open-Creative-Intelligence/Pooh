"""Project-scoped local scene drafts and editable Blender candidates."""
from __future__ import annotations
import asyncio, json, math, os, re, shutil, time, uuid
from pathlib import Path
from starlette.responses import JSONResponse
from starlette.routing import Route


def atomic(path, data):
    path.parent.mkdir(parents=True,exist_ok=True)
    tmp=path.with_suffix('.'+uuid.uuid4().hex+'.tmp');tmp.write_text(json.dumps(data,ensure_ascii=False,allow_nan=False));tmp.replace(path)


def validate_document(data):
    if not isinstance(data,dict) or data.get('schema')!='pooh-studio-v1': raise ValueError('无效场景草稿')
    if len(json.dumps(data,allow_nan=False))>1_000_000: raise ValueError('场景草稿过大')
    def vector(value,size):
        return isinstance(value,list) and len(value)==size and all(type(v) in (int,float) and math.isfinite(v) and abs(v)<=1e6 for v in value)
    for key,limit in [('cameras',256),('primitives',500),('transforms',500)]:
        if not isinstance(data.get(key,[]),list) or len(data.get(key,[]))>limit: raise ValueError('场景对象过多')
        if any(not isinstance(x,dict) for x in data.get(key,[])):raise ValueError('场景对象无效')
    for c in data.get('cameras',[]):
        if not vector(c.get('position'),3) or not vector(c.get('quaternion'),4) or sum(x*x for x in c['quaternion'])<1e-8:raise ValueError('相机参数无效')
        if type(c.get('fov')) not in (int,float) or not 1<=c['fov']<=175 or type(c.get('time')) not in (int,float) or not 0<=c['time']<=3600:raise ValueError('相机参数无效')
    for c in data.get('primitives',[])+data.get('transforms',[]):
        if not vector(c.get('position'),3) or not vector(c.get('quaternion'),4) or not vector(c.get('scale'),3) or min(c['scale'])<=0:raise ValueError('物体变换无效')
        if not isinstance(c.get('id'),str) or len(c['id'])>256:raise ValueError('物体编号无效')
    for c in data.get('primitives',[]):
        if c.get('type') not in {'box','wall','floor','sphere','cylinder'}:raise ValueError('不支持的几何体')
    if 'lighting' in data:
        light=data['lighting']
        if not isinstance(light,dict) or not re.fullmatch('#[a-fA-F0-9]{6}',str(light.get('color',''))):raise ValueError('灯光无效')
        for k,lo,hi in [('ambient',0,3),('key',0,5),('angle',-180,180),('exposure',.1,3)]:
            if type(light.get(k)) not in (int,float) or not lo<=light[k]<=hi:raise ValueError('灯光参数无效')
    return data


def studio_routes(store, guard, body, *, allow_execution=False):
    locks={}
    def lock(pid): return locks.setdefault(pid,asyncio.Lock())
    def ws(request): return store.ws(request.path_params['pid'])
    def project(request): return store.project(request.path_params['pid'])
    def validate_version(request,data):
        p=project(request)
        if p['version']!=data.get('version'): raise ValueError('场景版本已变化，请刷新后编辑')
        return p


    async def document(request):
        await guard(request)
        p=project(request);path=ws(request).path('evidence/studio/'+p['version']+'.json')
        if request.method=='PUT':
            data=await body(request,1_100_000)
            async with lock(p['id']):
                validate_version(request,data);doc=validate_document(data['document']);atomic(path,doc)
            return JSONResponse({'saved':True,'version':p['version']})
        return JSONResponse(json.loads(path.read_text()) if path.exists() else {'schema':'pooh-studio-v1','cameras':[],'primitives':[],'transforms':[]})

    async def blank(request):
        await guard(request);data=await body(request,2048)
        p=store.create(str(data.get('title','未命名空间'))[:120]);return JSONResponse(p,201)

    async def upload_splat(request):
        await guard(request);p=project(request)
        if request.headers.get('x-scene-version')!=p['version']: raise ValueError('版本已变化')
        suffix=Path(request.headers.get('x-filename','scene.spz')).suffix.lower()
        if suffix not in {'.spz','.splat','.ply'}: raise ValueError('支持 SPZ、SPLAT 和 Gaussian PLY')
        raw=bytearray()
        async for c in request.stream():
            raw.extend(c)
            if len(raw)>256_000_000: raise ValueError('文件超过 256 MB')
        if not raw: raise ValueError('文件为空')
        from spatial_harness.integrations.splat_files import normalize_splat
        raw=await asyncio.to_thread(normalize_splat,bytes(raw),suffix)
        relative='evidence/splats/'+uuid.uuid4().hex+suffix;path=ws(request).path(relative);path.parent.mkdir(parents=True,exist_ok=True);path.write_bytes(raw)
        async with lock(p['id']):
            p=project(request);p.setdefault('splats',[]).append({'path':relative,'name':Path(request.headers.get('x-filename','scene')).name});store.save(p)
        return JSONResponse({'path':relative},201)

    async def capture(request):
        await guard(request);data=await body(request,12_000_000);validate_version(request,data)
        import base64, io
        from PIL import Image
        value=data.get('image','')
        if not value.startswith('data:image/png;base64,'): raise ValueError('需要 PNG 画面')
        try:
            raw=base64.b64decode(value.split(',',1)[1],validate=True)
            with Image.open(io.BytesIO(raw)) as im:
                if im.width>4096 or im.height>4096: raise ValueError('画面过大')
                im.verify()
        except Exception: raise ValueError('无效 PNG 画面') from None
        relative='evidence/studio/captures/'+uuid.uuid4().hex+'.png';path=ws(request).path(relative);path.parent.mkdir(parents=True,exist_ok=True);path.write_bytes(raw)
        return JSONResponse({'path':relative})


    async def bake(request):
        await guard(request)
        if not allow_execution: raise ValueError('此工作台未启用 Blender 执行')
        pid=request.path_params['pid'];p=project(request)
        if request.headers.get('x-scene-version')!=p['version']: raise ValueError('场景版本已改变')
        if store.busy(pid): raise ValueError('请等待当前场景任务结束')
        raw=bytearray()
        async for c in request.stream():
            raw.extend(c)
            if len(raw)>80_000_000: raise ValueError('场景超过 80 MB')
        if not raw.startswith(b'glTF'): raise ValueError('需要有效 GLB 场景')
        async with lock(pid):
            if project(request)['version']!=p['version'] or store.busy(pid): raise ValueError('场景已变化或有任务运行')
            jid=uuid.uuid4().hex;branch=ws(request).path(f'jobs/{jid}/branch');(branch/'work').mkdir(parents=True);(branch/'evidence').mkdir()
            shutil.copytree(ws(request).root/'work',branch/'work',dirs_exist_ok=True)
            (branch/'work/scene.glb').write_bytes(raw)
            job={'id':jid,'feedback_id':None,'base_version':p['version'],'status':'queued','created_at':time.time(),'backend':'local','engine':'studio','events':[],'message':'正在创建可编辑 Blender 候选','needs_manual_review':True,'geometry_validation':{'status':'unknown'}}
            jpath=branch.parent/'job.json';atomic(jpath,job)
            async def execute():
                process=None
                try:
                    job['status']='running';atomic(jpath,job)
                    executable=os.getenv('BLENDER_BIN') or shutil.which('blender')
                    if not executable: raise ValueError('Blender 尚未配置')
                    script=Path(__file__).parents[1]/'assets/studio_import.py'
                    process=await asyncio.create_subprocess_exec(executable,'-b','--factory-startup','--python',str(script),'--',str(branch/'work'),stdout=asyncio.subprocess.DEVNULL,stderr=asyncio.subprocess.DEVNULL)
                    await asyncio.wait_for(process.wait(),180)
                    if process.returncode or not (branch/'work/scene.blend').exists(): raise ValueError('Blender 导入失败，原场景未改变')
                    job.update(status='review',message='手动编辑候选已生成，请预览后接受；几何质量未验收',candidate=f'jobs/{jid}/branch/work/scene.glb')
                except asyncio.CancelledError:
                    job.update(status='cancelled',message='已取消，原场景保留');raise
                except Exception as exc: job.update(status='failed',message=str(exc) if isinstance(exc,ValueError) else '本地导出未完成')
                finally:
                    if process and process.returncode is None: process.kill();await process.wait()
                    job['finished_at']=time.time();atomic(jpath,job)
            store.tasks[(pid,jid)]=asyncio.create_task(execute())
            return JSONResponse(job,202)

    async def capabilities(request):
        await guard(request)
        return JSONResponse({'local_scene_tools': True, 'splat_viewer': True, 'provider_required': False})

    return [
        Route('/api/studio/capabilities', capabilities, methods=['GET']),
        Route('/api/studio/projects', blank, methods=['POST']),
        Route('/api/projects/{pid}/studio', document, methods=['GET', 'PUT']),
        Route('/api/projects/{pid}/studio/splats', upload_splat, methods=['POST']),
        Route('/api/projects/{pid}/studio/capture', capture, methods=['POST']),
        Route('/api/projects/{pid}/studio/bake', bake, methods=['POST']),
    ]
