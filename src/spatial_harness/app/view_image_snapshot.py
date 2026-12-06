"""Prepare the local review packet without starting a Codex turn."""
import asyncio
import hashlib
import json
import re
import shutil
import time
import zipfile

import numpy as np
from PIL import Image

from spatial_harness import view_image_scene as geometry
from spatial_harness.agent import view_image_plan as plans
from . import view_image_sources as sources
from . import view_image_controls as controls
from . import view_image_layout as layout
from . import view_image_expression as expressions


def file_hash(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream,'sha256').hexdigest()


def write(path,obj):
    path.write_text(json.dumps(obj,ensure_ascii=False,indent=2,allow_nan=False))


def package(folder):
    tmp=folder/'handoff.tmp'
    with zipfile.ZipFile(tmp,'w',zipfile.ZIP_DEFLATED) as archive:
        for path in sorted(folder.iterdir()):
            if path.is_file() and path.suffix not in {'.zip','.tmp'}:
                archive.write(path,path.name)
    tmp.replace(folder/'handoff.zip')


def source_override(ws,project,item,out,png):
    if isinstance(item,str):
        item={'reference_id':item}
    if not isinstance(item,dict):
        raise ValueError('参考图片无效')
    if isinstance(item.get('reference_id'),str):
        ref=next((r for r in project.get('references',[]) if r['id']==item['reference_id']),None)
        if not ref:
            raise ValueError('请选择当前项目的原图')
        return sources.photo(ref)
    if 'video_id' in item:
        video=next((v for v in project.get('videos',[]) if v['id']==item['video_id']),None)
        t=item.get('time_seconds')
        if not video or type(t) not in (float,int) or not 0<=t<86400 or (video.get('duration') and t>video['duration']):
            raise ValueError('原片时间无效')
        return sources.video_at(video,t)
    if 'sample_index' in item:
        ref=next((r for r in sources.picker_catalogue(ws,project)['images'] if r.get('sample_index')==item['sample_index']),None)
        if not ref:
            raise ValueError('参考图片不存在')
        return ref
    if 'upload' in item:
        raw,_=png(item['upload'])
        out.write_bytes(raw)
        return dict(name=str(item.get('name','Upload'))[:180])
    jid=item.get('task_id','')
    if not isinstance(jid,str) or not re.fullmatch('[a-f0-9]{32}',jid):
        raise ValueError('参考图片无效')
    folder=ws.path('evidence/view-images/'+jid)
    task=sources.read(folder/'task.json')
    result='result_index' in item
    refs=task.get('results' if result else 'references',[])
    i=item.get('result_index' if result else 'index')
    if type(i) is not int or not 0<=i<len(refs):
        raise ValueError('参考图片不存在')
    ref=refs[i]
    if item.get('look_key'):
        card=next((c for c in ref.get('established_look',{}).get('cards',[]) if c['key']==item['look_key']),None) if result and not ref.get('deleted') else None
        if not card:raise ValueError('外观卡不存在')
        path=(folder/card['path']).resolve()
        if path.parent!=folder.resolve():raise ValueError('外观卡路径无效')
        shutil.copyfile(path,out)
        return dict(name=card['label'],purpose='design-card',person=card['label'],look_key=card['key'])
    if result and ref.get('deleted'):raise ValueError('该版本已删除')
    path=ws.path(ref['path']) if result else folder/ref['path']
    if not path.resolve().is_relative_to(folder.resolve()):
        raise ValueError('参考图片路径无效')
    if hashlib.sha256(path.read_bytes()).hexdigest()!=ref['sha256']:
        raise ValueError('参考图片已变化')
    shutil.copyfile(path,out)
    return dict({k:v for k,v in ref.items() if k not in ('sha256','path')},name=ref.get('name') or f'Generation {jid[:8]} / {i+1}')


def scoped_design_cards(pending, visible):
    """Only manual cards with an explicit, visible named target survive selection."""
    result=[]
    for ref in pending:
        if ref['purpose']=='established-look' or (ref['purpose']=='design-card' and (not ref.get('manual') or ref.get('look_key'))):
            continue
        if ref['purpose']=='design-card':
            if not ref.get('person'):
                raise ValueError('请选择对应人物或物体')
            obj=next((o for o in visible if o['asset_label']==ref['person']),None)
            if not obj:continue
            ref=dict(ref,object_id=obj['id'])
        result.append(ref)
    return result


async def prepare(ws,project,data,folder,c,png):
    from .studio import validate_document
    guides=data.get('guides',{})
    if not isinstance(guides,dict):
        raise ValueError('缺少渲染图')
    paired='ids' in guides
    for key in ['render','normal','depth']+(['ids','before-ids','before'] if paired else []):
        raw,size=png(guides.get(key))
        if size!=(c['width'],c['height']):
            raise ValueError('引导图与相机尺寸不一致')
        (folder/(key+'.png')).write_bytes(raw)
    depth=data.get('depth_encoding',{})
    if (not isinstance(depth,dict) or depth.get('kind')!='log_camera_z_u8'
            or any(type(depth.get(key)) not in (float,int) for key in ('z_min','z_max'))
            or not 0<depth['z_min']<=depth['z_max']<1e12):
        raise ValueError('深度编码无效')
    base=data.get('base_version',project['version'])
    choices=sources.versions(ws,project)
    if base not in choices:
        raise ValueError('基准场景版本不存在')
    write(folder/'draft.json',validate_document(data.get('draft')))
    write(folder/'camera.json',c)
    catalogs=await asyncio.to_thread(sources.catalogue,ws,project,choices[base])
    cameras,bundle,manifest,video=catalogs
    scene_scale=float(data.get('scene_scale',1))
    if not np.isfinite(scene_scale) or scene_scale<=0:
        raise ValueError('无效场景尺度')
    current_model=project['model']
    candidate=data.get('candidate_id')
    if candidate:
        if not isinstance(candidate,str) or not re.fullmatch('[a-f0-9]{32}',candidate):
            raise ValueError('候选版本不存在')
        job=sources.read(ws.path(f'jobs/{candidate}/job.json'))
        if job.get('status')!='review' or job.get('base_version')!=project['version'] or not job.get('candidate'):
            raise ValueError('候选版本已变化，请重新取景')
        current_model=job['candidate']
    matched=geometry.match_camera(c,cameras,scene_scale)
    strength=data.get('layout_strength','strict')
    if strength not in layout.STRENGTHS:raise ValueError('构图约束强度无效')
    mode=data.get('mode','auto')
    keyframe=mode=='keyframe'
    if keyframe:mode='new_view'
    if mode=='auto':
        mode=matched['auto_mode']
    if mode not in ('edit_original','new_view') or (mode=='edit_original' and not paired):
        raise ValueError('改原图需要相同机位的改动前后渲染')
    rows=before={}
    ids=np.zeros((c['height'],c['width']),np.int32)
    old_ids=ids
    if paired:
        ids,old_ids=[geometry.read_ids(folder/k) for k in ('ids.png','before-ids.png')]
        rows=geometry.index_records(data.get('objects',[]),ids)
        before=geometry.index_records(data.get('before_objects',[]),old_ids)
        write(folder/'objects.json',dict(before=list(before.values()),current=list(rows.values())))
    scene=await asyncio.to_thread(geometry.visible_scene,c,rows,ids,matched['delta'],manifest.get('light_direction'))
    # Promote only explicit evidence categories; an arbitrary track is not a person.
    categories={o['id']:o for o in manifest.get('objects',[])}
    animal_words=('animal','cat','dog','panda','bear','horse','bird','tiger','lion','猫','狗','熊','虎','狮','马','鸟')
    for obj in scene['visible']:
        evidence=categories.get(obj.get('track'),{})
        label=str(evidence.get('category') or evidence.get('label','')).lower()
        if any(word in label for word in animal_words):
            obj.update(animal=True,person=False)
            row=rows.get(obj['id'],{});front=row.get('front')
            toward=np.asarray(c['position'])-row.get('center',np.asarray(c['position']))
            angle=geometry.degrees(np.dot(front,toward)/max(1e-9,np.linalg.norm(front)*np.linalg.norm(toward))) if front else None
            obj.update(facing='unknown' if angle is None else 'facing camera' if angle<55 else 'back to camera' if angle>125 else 'side-on',action=row.get('action') or 'unknown',gaze=row.get('gaze') or 'unknown')
    scene['scene_scale']=scene_scale
    control_info=await controls.prepare(ws,folder,c,scene,rows,ids,depth,cameras,data.get('source_projections',[]),png,bundle,manifest)
    enabled=data.get('controls',['render','colour-ids','depth','skeleton'] if keyframe else list(controls.DEFAULTS))
    if not isinstance(enabled,list) or len(set(enabled))!=len(enabled) or any(k not in controls.KINDS for k in enabled):
        raise ValueError('控制图选择无效')
    target_edit_base='' if keyframe else data.get('target_edit_base')
    if target_edit_base not in (None,'','render','source-colour'):
        raise ValueError('编辑底图选择无效')
    if target_edit_base:
        if mode!='new_view' or not paired:
            raise ValueError('目标机位编辑需要新视角控制图')
        if target_edit_base not in enabled:
            enabled.append(target_edit_base)
    if mode=='edit_original' or target_edit_base or any(isinstance(r,dict) and r.get('purpose')=='base' for r in data.get('references',[]) or []):strength='strict'
    if strength=='loose':enabled=['colour-ids','depth','skeleton']
    enabled=[k for k in controls.KINDS if k in enabled]
    control_info['layout']=layout.simplify(folder,c,scene,rows,ids,strength,depth)
    # Legacy snapshots without object IDs cannot claim a cast map exists.
    if not paired:
        enabled=[k for k in enabled if k not in ('colour-ids','skeleton')]
    auto,fallback=await asyncio.to_thread(sources.choose,ws,project,bundle,manifest,video,matched,scene,mode,
        settings=control_info['settings'],consistency=data.get('consistency',True),camera=c)
    if video and not auto:
        times=data.get('source_times',[])
        if not isinstance(times,list) or len(times)>3 or not all(type(t) in (int,float) and 0<=t<86400 for t in times):
            raise ValueError('原片时间无效')
        auto=[dict(sources.video_at(video,t),purpose='base' if mode=='edit_original' and i==0 else 'appearance',
                   reason='sharpness and temporal coverage') for i,t in enumerate(times)]
    expression_refs,missing_expressions=await asyncio.to_thread(expressions.choose,ws,bundle,manifest,scene,c['time_seconds'])
    if not keyframe:auto.extend(expression_refs)
    if keyframe:missing_expressions=[]
    control_info['missing_expression_references']=missing_expressions
    if keyframe:
        auto=[dict(r,purpose='style') for r in auto if r['purpose'] in ('base','setting','appearance','style','lighting')][:1]
    selected=data.get('references')
    if selected is not None and (not isinstance(selected,list) or not 0<=len(selected)<=32):
        raise ValueError('参考图数量无效')
    if selected is None:
        for path in ws.path('evidence/view-image-bindings').glob('*.json'):
            binding=sources.read(path)
            if binding.get('scene_sha256')!=file_hash(ws.path(current_model)):continue
            ref=next((r for r in project.get('references',[]) if r['id']==binding.get('reference_id')),None)
            if ref:
                auto=[r for r in auto if r.get('reference_id')!=ref['id']]
                auto.append(dict(sources.photo(ref),**{k:v for k,v in binding.items() if k!='reference_id'}))
    pending=[]
    for i,item in enumerate(auto if selected is None else selected,1):
        out=folder/f'reference-{i}.png'
        if selected is not None:
            src=source_override(ws,project,item,out,png)
            role=item.get('purpose') if isinstance(item,dict) else None
            purpose=role or ('base' if i==1 and mode=='edit_original' else 'appearance')
            if purpose not in ('base','identity','expression','setting','prop','style','lighting','appearance','consistency','design-card','established-look'):
                raise ValueError('参考图片用途无效')
            manual=item.get('manual',True) if isinstance(item,dict) else True
            src=dict(src,purpose=purpose,reason='user selection' if manual else src.get('reason','automatic selection'),manual=bool(manual))
            if isinstance(item,dict):
                for key in ('person','note','object_id'):
                    if key in item:
                        src[key]=str(item[key])[:500 if key=='note' else 160]
                if item.get('crop_fraction') is not None:
                    src['crop_fraction']=sources.crop(item['crop_fraction'])
                    if out.exists():
                        with Image.open(out) as im:
                            x,y,r,b=src['crop_fraction']
                            im.crop((int(x*im.width),int(y*im.height),__import__('math').ceil(r*im.width),__import__('math').ceil(b*im.height))).save(out)
        else:
            src=item
        pending.append(dict(src,path=out.name))
    from . import view_image_look as looks
    established=looks.prepare(ws,folder,c,scene,ids,depth,file_hash(ws.path(current_model)),
        enabled=data.get('consistency',True),excluded=data.get('excluded_looks',[]),temporary=data.get('temporary_look'))
    # Recompute authoritative look evidence rather than reusing old reference copies.
    pending=scoped_design_cards(pending,scene['visible'])
    manual_designs={r['person'] for r in pending if r['purpose']=='design-card'}
    established=[r for r in established if r.get('person') not in manual_designs]
    pending+=established
    if keyframe:
        pending=[dict(r,purpose='style') if r['purpose'] in ('base','setting','appearance','lighting') else r for r in pending]
    manual_identities={str(r.get('object_id') or r.get('person')) for r in pending if r.get('manual') and r['purpose']=='identity'}
    pending=[r for r in pending if r.get('manual') or r['purpose']!='identity' or str(r.get('object_id') or r.get('person')) not in manual_identities]
    if mode=='edit_original':
        bases=[r for r in pending if r['purpose']=='base']
        if len(bases)!=1:
            raise ValueError('改原图需要一张编辑底图')
        pending=bases+[r for r in pending if r['purpose']!='base']
    input_controls=enabled+(['alignment-mask'] if target_edit_base else [])
    refs,input_controls,dropped=layout.allocate(pending,input_controls,mode,keyframe=keyframe)
    enabled=[k for k in enabled if k in input_controls]
    dropped+=missing_expressions
    for ref in refs:
        out=folder/ref['path']
        if not out.exists():
            await sources.materialize(ws,ref,out)
        ref['sha256']=hashlib.sha256(out.read_bytes()).hexdigest()
    if not refs:
        raise ValueError('请选择或上传原图')
    annotation_ids=None
    background_path=folder/(refs[0]['path'] if mode=='edit_original' else 'render.png')
    annotation_basis='original' if mode=='edit_original' else 'target render (no registered source view)'
    if mode=='new_view' and paired and matched['setting'] and data.get('annotation_source')==matched['setting']:
        for name in ('before-source-ids','source-ids'):
            raw,size=png(guides.get(name))
            if size!=(c['width'],c['height']):
                raise ValueError('原片标注画幅不匹配')
            (folder/(name+'.png')).write_bytes(raw)
        annotation_ids=tuple(geometry.read_ids(folder/(name+'.png')) for name in ('before-source-ids','source-ids'))
        background_path=folder/'annotation-source.png'
        await sources.materialize(ws,matched['setting'],background_path)
        annotation_basis='source camera'
    with Image.open(background_path) as background:
        changes=await asyncio.to_thread(geometry.change_masks,folder,background,before,rows,old_ids,ids,c,annotation_ids)
    units=data.get('units_per_metre')
    if type(units) in (int,float) and 1e-6<units<1e6:
        for change in changes:
            if 'distance' in change:
                change['distance_m']=round(change['distance']/units,3)
    images=plans.ordered(mode,refs,input_controls)
    if strength!='strict':
        for item in images:
            if item['role'] in ('render','colour-ids','depth'):item['path']=item['role']+'-layout.png'
            if item['role']=='render':item['purpose']='Simplified white-model render — overall camera and placement only; head and hand shapes are placeholders.'
    for i,item in enumerate(images,1):
        item['sha256']=hashlib.sha256((folder/item['path']).read_bytes()).hexdigest()
        ref=next((r for r in refs if r['path']==item['path']),{})
        for obj in scene['visible']:
            if ref.get('purpose') in ('identity','prop') and (str(ref.get('object_id'))==str(obj['id']) or ref.get('person')==obj['asset_label']):
                obj['identity_image']=i
    from . import view_image_sheets
    logical_images=images
    images=view_image_sheets.pack(folder,logical_images)
    locations=view_image_sheets.locations(images)
    for obj in scene['visible']:
        for ref in refs:
            if ref.get('purpose') in ('identity','prop','expression') and (str(ref.get('object_id'))==str(obj['id']) or ref.get('person')==obj['asset_label']):
                prefix='expression' if ref['purpose']=='expression' else 'identity'
                obj[prefix+'_image'],obj[prefix+'_panel']=locations[ref['path']]
    write(folder/'scene-info.json',scene)
    scene_en=plans.scene_text(scene)
    (folder/'scene-info.txt').write_text(scene_en)
    plan=dict(workflow='keyframe' if keyframe else 'image',layout_strength=strength,layout_meaning=layout.MEANINGS[strength],mode=mode,images=images,logical_images=logical_images,attachment_limit=5,target_edit_base=target_edit_base,camera={**scene['camera'],'width':c['width'],'height':c['height']},cast=scene['visible'],dropped=dropped,controls=enabled,control_info=control_info,changes=[plans.change_text(x) for x in changes],scene_info=scene_en,
              initial_direction=str(data.get('prompt') or '')[:2000],
              selection_basis=('Limited evidence for automatic selection' if fallback else
                               'Closest registered source camera' if mode=='edit_original' else 'SAM 3 and SAM 3D Body'),
              source_camera=matched['delta'],base_version=base,scene_version=project['version'])
    rel='evidence/view-images/'+folder.name
    return dict(schema='pooh-view-image-v2',id=folder.name,project_id=project['id'],created_at=time.time(),
                status='ready_for_review',generation_automatic=False,layout_strength=strength,mode=mode,comparison=matched,
                references=refs,controls=enabled,control_info=control_info,dropped=dropped,objects=scene['visible'],fallback=fallback,changes=changes,changes_zh=[plans.change_text(x,True) for x in changes],
                base_version=base,version=project['version'],candidate_id=candidate,
                scene={'path':current_model,'sha256':file_hash(ws.path(current_model))},
                before_scene={'path':choices[base],'sha256':file_hash(ws.path(choices[base]))},camera=c,depth_encoding=depth,
                scene_info_zh=plans.scene_text(scene,True),plan=plan,guide=rel+'/render.png',
                annotation_basis=annotation_basis,annotated=rel+'/annotated.png',package=rel+'/handoff.zip',results=[])

