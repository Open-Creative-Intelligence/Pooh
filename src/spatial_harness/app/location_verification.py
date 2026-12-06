"""Project-owned GPU verification records. The source breakdown changes only on an explicit review."""
import asyncio
import math
from pathlib import Path

import numpy as np
from starlette.responses import JSONResponse
from starlette.routing import Route

from spatial_harness.reconstruction.location_sampling import request_for
from . import previs_stage, video_scene_review
from .video_breakdown import atomic, empty_glb, read

FOLDER='evidence/location-verification'


def stage_for(result):
    doc=previs_stage.empty()
    shots=[s for s in result['shots'] if s['status']=='located']
    if not shots:
        return doc
    origin=shots[0]['start']
    doc['source_time_origin']=origin
    for shot in shots:
        keys=[]
        for i in shot['frames']:
            frame=result['frames'][i]
            c=frame['calibration']
            ext=np.asarray(c['world_to_camera'],dtype=float)
            r=ext[:3,:3]
            eye=-r.T@ext[:3,3]
            forward=r[2]
            right=np.cross(forward,[0,1,0])
            if np.linalg.norm(right)<1e-8:
                right=np.cross(forward,[0,0,1])
            right/=np.linalg.norm(right)
            up=np.cross(right,forward)
            roll=math.degrees(math.atan2(float(r[0]@up),float(r[0]@right)))
            keys.append(dict(id=f'frame-{i}',name=f"{frame['time_seconds']:.3f} s",t=round(frame['time_seconds']-origin,6),
                             position=eye.tolist(),target=(eye+forward*5).tolist(),roll=roll,ease='linear',
                             focal=float(np.clip(36*c['fy']/c['height']/(16/9),8,400))))
        camera=f"location-shot-{shot['id']}"
        doc['cameras'].append(dict(id=camera,name=f"原片镜头 {shot['id']}",keys=keys,follow=None))
        doc['cuts'].append(dict(t=round(shot['start']-origin,6),camera=camera))
    doc['length']=max(.1,round(shots[-1]['end']-origin,6))
    return previs_stage.validate(doc)


def routes(store,guard,body,gpu,apply_bundle):
    def context(request):
        pid,vid=request.path_params['pid'],request.path_params['vid']
        project=store.project(pid)
        video=next((v for v in project.get('videos',[]) if v['id']==vid),None)
        if not video:
            raise ValueError('项目里没有这段视频')
        ws=store.ws(pid)
        folder=ws.path(f'evidence/video-breakdown/{vid}')
        return project,video,ws.path(video['path']),folder

    def status(pid):
        folder=store.ws(pid).path(FOLDER)
        state=read(folder/'status.json')
        if state['state'] in ('running','queued'):
            task=store.tasks.get((pid,'location-verification'))
            if not task or task.done():
                state.update(state='interrupted',message='场地核验中断')
        return state

    async def process(pid,source,base,model,folder,doc,ids,compare):
        def worker():
            spec=request_for(doc,ids,folder,compare)
            atomic(base/'request.json',spec)
            with gpu.gpu:
                gpu._set(pid,state='running',message='场地 3D 核验')
                atomic(base/'status.json',dict(state='running',project_id=pid))
                # Keep hardware configuration outside the project and its served evidence.
                import tempfile,json
                with tempfile.TemporaryDirectory() as tmp:
                    path=Path(tmp)/'geometry.json'
                    path.write_text(json.dumps({k:v for k,v in gpu.config.items() if k in
                        ('checkpoints','video_frames','geometry_paths','vggt_research_use','da3_research_use')}))
                    gpu.run_command([gpu.config['python'],'-m','spatial_harness.reconstruction.location_worker',
                                     str(source),str(base),str(path),model])
        try:
            await asyncio.to_thread(worker)
            result=read(base/'result.json')
            stage=stage_for(result)
            ws=store.ws(pid)
            if stage['cameras']:
                archive=base/'geometry.zip'
                await asyncio.to_thread(apply_bundle,pid,archive.read_bytes(),'场地 3D 核验')
                stage_path=ws.path(previs_stage.PATH)
                if not stage_path.exists():
                    stage_path.parent.mkdir(parents=True,exist_ok=True)
                    atomic(stage_path,dict(revision=1,document=stage))
                archive.unlink()
            project=store.project(pid)
            project.pop('cloud_sequence',None)  # show the verified joint cloud, including all located viewpoints
            project['location_verification']['origin']=stage.get('source_time_origin',0)
            store.save(project)
            state=dict(state='done',project_id=pid,group=result['group'],gpu_seconds=result['gpu_seconds'],
                       shots=[{key:s[key] for key in ('id','status','reason','count')} for s in result['shots']],
                       candidate=result['candidate'])
        except Exception as exc:
            state=dict(state='failed',project_id=pid,message=str(exc)[:800])
        atomic(base/'status.json',state)
        gpu._set(pid,state=state['state'],message=state.get('message','场地 3D 核验完成'))

    async def verify(request):
        await guard(request)
        project,video,source,folder=context(request)
        index=folder/'location-runs.json'
        runs=read(index) if index.exists() else []
        if request.method=='GET':
            return JSONResponse([status(r['project_id']) for r in runs if (store.root/r['project_id']/'project.json').is_file()])
        data=await body(request,100000)
        doc=read(folder/'breakdown.json')
        ids=data.get('ids')
        if not isinstance(ids,list) or not ids or any(type(i) is not int or not 1<=i<=len(doc['shots']) for i in ids):
            raise ValueError('请选择有效镜头')
        ids=sorted(set(ids))
        info=gpu.snapshot() if gpu else {}
        model=data.get('geometry') or info.get('default_geometry')
        if not model or model not in {r['id'] for r in info.get('geometry_models',[]) if r.get('available')}:
            raise ValueError('所选 GPU 几何模型不可用')
        key=dict(ids=ids,compare=data.get('compare') is not False,geometry=model)
        for run in reversed(runs):
            if run['key']==key and (store.root/run['project_id']/'project.json').is_file():
                s=status(run['project_id'])
                if s['state'] in ('running','queued'):
                    return JSONResponse(s,202)
        child=store.create('场地 3D · '+video['name'])
        pid=child['id']
        ws=store.ws(pid)
        child['location_verification']=dict(project_id=project['id'],video_id=video['id'],path=FOLDER+'/result.json')
        child['synced_source_video']='evidence/location-source'+Path(video['path']).suffix
        ws.path('work/scene.glb').write_bytes(empty_glb())
        store.checkpoint(child,'准备场地核验',model_path='work/scene.glb')
        base=ws.path(FOLDER)
        base.mkdir()
        state=dict(project_id=pid,state='queued')
        atomic(base/'status.json',state)
        atomic(index,[*runs,dict(project_id=pid,key=key)])
        gpu._set(pid,state='queued',message='等待场地 GPU 核验')
        store.tasks[(pid,'location-verification')]=asyncio.create_task(process(pid,source,base,model,folder,doc,ids,key['compare']))
        return JSONResponse(state,202)

    async def confirm(request):
        await guard(request)
        project,video,_,folder=context(request)
        data=await body(request,4096)
        child=store.project(data.get('project_id',''))
        origin=child.get('location_verification',{})
        if (origin.get('project_id'),origin.get('video_id'))!=(project['id'],video['id']):
            raise ValueError('核验记录不属于这段视频')
        base=store.ws(child['id']).path(FOLDER)
        record=status(child['id'])
        candidate=record.get('candidate') or {}
        if not candidate.get('suggested') or record['state']!='done':
            raise ValueError('没有可确认的合并建议')
        doc=read(folder/'breakdown.json')
        a,b=candidate['group'],record['group']
        decisions=doc.setdefault('location_merge_decisions',{})
        decision=decisions.get(child['id'])
        if decision is None:
            if not all(doc['shots'][i-1]['group']==g for g,ids in ((a,candidate['probe_shots']),(b,candidate['target_shots'])) for i in ids):
                raise ValueError('场地归属已改变，请重新核验')
            for s in doc['shots']:
                if s['group']==a:
                    s.update(group=b,manual_group=True)
            video_scene_review.rebuild(doc)
            decision=dict(state='confirmed',source=a,target=b)
            decisions[child['id']]=decision
            atomic(folder/'breakdown.json',doc)
        atomic(base/'decision.json',decision)
        candidate['decision']='confirmed'
        atomic(base/'status.json',record)
        return JSONResponse(decision)

    base='/api/projects/{pid}/videos/{vid}/location-verification'
    return [Route(base,verify,methods=['GET','POST']),Route(base+'/confirm',confirm,methods=['POST'])]
