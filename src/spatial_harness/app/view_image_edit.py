"""Frozen-input local edits and version lineage; no snapshot or model review here."""
import base64
import copy
import hashlib
import io
import json
import re
import shutil
import time
from pathlib import Path
import numpy as np
from PIL import Image, ImageDraw
from spatial_harness.agent import view_image_plan as plans


def decode_mask(value,size):
    if not isinstance(value,str) or not value.startswith('data:image/png;base64,') or len(value)>24_000_000:
        raise ValueError('修改遮罩无效')
    try:
        raw=base64.b64decode(value.split(',',1)[1],validate=True)
        with Image.open(io.BytesIO(raw)) as im:
            if im.format!='PNG' or im.size!=size:raise ValueError('遮罩必须与当前结果像素对齐')
            mask=im.convert('L').point(lambda x:255 if x>127 else 0)
        if not mask.getbbox():raise ValueError('请先圈选修改区域')
        return mask
    except (OSError,ValueError) as exc:raise ValueError('修改遮罩无效或与结果尺寸不一致') from exc


def eligible(regions,locked,note):
    return locked and 1<=len(regions)<=3 and len(note)+sum(len(r.get('instruction','')) for r in regions)<=200


def instruction(plan):
    edit=plan['quick_edit']
    first=('Edit image 1 (the current frame). Change only inside the white areas of image 2 (mask); keep every pixel outside them unchanged in content, colour, lighting and framing.' if edit['locked'] else
           'Adjust the whole frame as instructed while keeping camera, composition, people and objects.')
    lines=[first,'Changes:']
    lines += [f"{i}. {r['label']}: {r['instruction']}" for i,r in enumerate(edit['regions'],1)]
    if edit.get('direction'):lines.append(edit['direction'])
    lines.append('Use image 3+ only for their stated roles:')
    for number,item in enumerate(plan['images'][2:],3):
        lines.append(f"{number}. {item['purpose']}")
        for panel in item.get('panels',[]):lines.append(f"Panel {panel['panel']}: {panel['purpose']}")
    lines.append('Blend edges naturally with the surrounding image. Add nothing outside the masked areas. No text, outlines or numbers.')
    if plan.get('review',{}).get('en'):lines += ['Reviewed direction:',plan['review']['en']]
    return '\n'.join(lines)


def select_references(parent,regions,tag,locked,excluded=()):
    ids={str(i) for r in regions for i in ([r['object_id']] if r.get('object_id') is not None else r.get('object_ids',[]))}
    labels={label for r in regions for label in [r.get('label'),*r.get('labels',[])]}
    picked=[]
    for i,ref in enumerate(parent.get('references',[])):
        role=ref.get('purpose');subject=str(ref.get('object_id')) in ids or ref.get('person') in labels
        include=role=='style' or (subject and role in ('identity','design-card')) or (subject and role=='expression' and tag=='expression') or (role=='established-look' and tag=='restore') or ((not locked or tag=='lighting') and role in ('setting','lighting'))
        if include and (role=='style' or i not in excluded):picked.append((i,ref))
    return picked


def verified_copy(source,dest,sha=None):
    if not source.is_file():raise ValueError('原版本输入缺失')
    actual=hashlib.sha256(source.read_bytes()).hexdigest()
    if sha and actual!=sha:raise ValueError('原版本输入已变化，请重新核对')
    shutil.copyfile(source,dest);return actual


def prepare(ws,source,folder,data,png,project):
    from .view_image_snapshot import source_override
    from .view_image_sources import materialize
    parent=json.loads((source/'task.json').read_text());index=data.get('index')
    if type(index) is not int or not 0<=index<len(parent.get('results',[])):raise ValueError('修改版本不存在')
    result=parent['results'][index]
    if result.get('deleted'):raise ValueError('该版本已删除')
    base=ws.path(result['path'])
    if base.parent.resolve()!=source.resolve():raise ValueError('结果不属于当前任务')
    with Image.open(base) as im:
        size=im.size
        if max(size)>4096:raise ValueError('结果过大，无法快速修改')
    # Retain all original frozen evidence for audit and subsequent edits, without rerendering.
    input_files={item['path']:item.get('sha256') for item in parent.get('plan',{}).get('logical_images',[])+parent.get('plan',{}).get('images',[])}
    input_files.update({r['path']:r.get('sha256') for r in parent.get('references',[])})
    for name in ('ids.png','depth.png','render.png','source-colour.png','colour-ids.png','skeleton.png','scene-info.json','established-look.png'):
        if (source/name).is_file():input_files.setdefault(name,None)
    hashes={}
    for name,sha in input_files.items():
        path=(source/name).resolve()
        if path.parent!=source.resolve():raise ValueError('输入路径无效')
        hashes[name]=verified_copy(path,folder/name,sha)
    verified_copy(base,folder/'edit-base.png',result['sha256'])
    locked=data.get('locked',True)
    if type(locked) is not bool:raise ValueError('局部修改开关无效')
    note=data.get('direction','')
    if not isinstance(note,str) or len(note)>4000:raise ValueError('修改说明过长')
    regions=data.get('regions',[])
    if not isinstance(regions,list) or len(regions)>8:raise ValueError('修改区域数量无效')
    if locked and not regions:raise ValueError('请先圈选修改区域')
    combined=np.zeros((size[1],size[0]),np.uint8);clean=[]
    objects={str(o['id']):o['asset_label'] for o in parent.get('objects',[])}
    object_pixels=None
    if (source/'ids.png').exists():
        from spatial_harness.scene.view_image_scene import read_ids
        object_pixels=np.asarray(Image.fromarray(read_ids(source/'ids.png')).resize(size,Image.Resampling.NEAREST))
    annotation=Image.open(base).convert('RGB');draw=ImageDraw.Draw(annotation)
    for i,r in enumerate(regions,1):
        text=r.get('instruction',note);oid=r.get('object_id');label=objects.get(str(oid),str(r.get('label') or f'Area {i}')[:160])
        if not isinstance(text,str) or not text.strip() or len(text)>2000:raise ValueError('请填写每处修改说明')
        if oid is not None and str(oid) not in objects:raise ValueError('物体不属于当前取景')
        mask=decode_mask(r.get('mask'),size);mask.save(folder/f'edit-region-{i}.png');combined=np.maximum(combined,np.asarray(mask))
        box=mask.getbbox();draw.rectangle(box,outline='red',width=max(2,size[0]//400));draw.text((box[0]+4,box[1]+4),str(i),fill='red')
        selected_ids=[]
        if object_pixels is not None:
            values,counts=np.unique(object_pixels[np.asarray(mask)>0],return_counts=True)
            selected_ids=[int(v) for v,n in zip(values,counts) if str(v) in objects and n>=16]
        clean.append(dict(label=label,object_id=oid,object_ids=selected_ids,labels=[objects[str(v)] for v in selected_ids],instruction=text,path=f'edit-region-{i}.png'))
    if not locked and not regions:combined[:]=255
    Image.fromarray(combined).save(folder/'edit-mask.png');annotation.save(folder/'edit-annotation.png')
    excluded=data.get('excluded_references',[])
    if not isinstance(excluded,list) or not all(type(x) is int for x in excluded):raise ValueError('参考图选择无效')
    selected=select_references(parent,clean,data.get('tag',''),locked,excluded)
    # Manual references to this frozen task, or new picker sources, use the existing resolver.
    manual=data.get('references',[])
    if not isinstance(manual,list) or len(manual)>12:raise ValueError('参考图数量无效')
    refs=[dict(r,edit_regions=[i for i,region in enumerate(clean,1) if any(v is not None and str(v)==str(r.get('object_id')) for v in [region.get('object_id'),*region.get('object_ids',[])]) or r.get('person') in [region['label'],*region.get('labels',[])]]) for _,r in selected]
    for i,item in enumerate(manual):
        if not isinstance(item,dict):raise ValueError('参考图无效')
        purpose=item.get('purpose','appearance')
        if purpose not in plans.PURPOSE:raise ValueError('参考用途无效')
        number=item.get('region',1)
        if type(number) is not int or not 1<=number<=max(1,len(clean)):raise ValueError('参考区域编号无效')
        path=folder/f'edit-manual-{i}.png';ref=source_override(ws,project,item,path,png)
        if item.get('crop_fraction') is not None:
            from .view_image_sources import crop
            ref['crop_fraction']=crop(item['crop_fraction'])
            if path.exists():
                with Image.open(path) as im:
                    x,y,r,b=ref['crop_fraction'];im.crop((int(x*im.width),int(y*im.height),int(r*im.width),int(b*im.height))).save(path)
        # Source resolver may require asynchronous materialization; returned to caller below.
        refs.append(dict(ref,path=path.name,purpose=purpose,manual=True,note=str(item.get('note',''))[:500],person=str(item.get('person',''))[:160],edit_regions=[number]))
    if (not locked or data.get('tag')=='lighting') and not data.get('exclude_source_colour'):
        if (folder/'source-colour.png').exists():refs.append(dict(path='source-colour.png',purpose='source-colour'))
    task=copy.deepcopy(parent);task.update(id=folder.name,created_at=time.time(),status='ready_for_review',results=[],generation_automatic=False,mode='edit_result',guide=f'evidence/view-images/{folder.name}/render.png',package=f'evidence/view-images/{folder.name}/handoff.zip')
    for key in ('thread_id','turn_id','confirmed_plan_sha256','plan_sha256','review_usage','error','usage','finished_at','updated_at'):task.pop(key,None)
    task['edit']=dict(root_task=parent.get('edit',{}).get('root_task',parent['id']),parent_task=parent['id'],parent_result=index,parent_sha256=result['sha256'],locked=locked,regions=clean,direction=note,tag=data.get('tag',''),source_hashes=hashes,fast=eligible(clean,locked,note) and len({i for r in clean for i in r.get('object_ids',[])})<=3 and not data.get('full_review'),base_size=list(size))
    task['edit_references']=refs
    return task


async def finish(ws,folder,task):
    from .view_image_sources import materialize
    from . import view_image_sheets
    refs=task['edit_references']
    for ref in refs:
        p=folder/ref['path']
        if not p.exists():await materialize(ws,ref,p)
        ref['sha256']=hashlib.sha256(p.read_bytes()).hexdigest()
    base=[dict(path='edit-base.png',role='base',purpose='Current generated frame — edit base.'),dict(path='edit-mask.png',role='edit-mask',purpose='Edit mask — white regions only; black stays unchanged.')]
    if len(task['edit']['regions'])>1:base.append(dict(path='edit-annotation.png',role='annotation',purpose='Numbered areas for the change list; never reproduce marks.'))
    images=plans.ordered('new_view',refs,[])
    for image,ref in zip(images,refs):
        if ref.get('edit_regions'):image['purpose']+=' · edit region '+','.join(map(str,ref['edit_regions']))
    # Keep base and mask as attachments 1 and 2. Pack references into at most two sheets.
    packed=[]
    if images:
        for group in [images[:6],images[6:]]:
            if not group:continue
            if len(group)==1:packed+=group;continue
            from PIL import ImageOps,ImageFont
            canvas=Image.new('RGB',(640*min(3,len(group)),420*((len(group)+2)//3)),'#222')
            d=ImageDraw.Draw(canvas);panels=[]
            for i,item in enumerate(group):
                with Image.open(folder/item['path']) as im:thumb=ImageOps.contain(im.convert('RGB'),(620,360))
                x=i%3*640;y=i//3*420;canvas.paste(thumb,(x+(640-thumb.width)//2,y+50));d.text((x+12,y+12),chr(65+i)+' '+item['role'],fill='white');panels.append(dict(item,panel=chr(65+i)))
            name=f'edit-refs-{len(packed)}.png';canvas.save(folder/name);packed.append(dict(path=name,role='appearance-sheet',purpose='References for the selected edit regions only.',panels=panels))
    attachments=base+packed
    if len(attachments)>5:raise ValueError('修改附件超过 5 张')
    logical=base+images
    for item in logical+attachments:item['sha256']=hashlib.sha256((folder/item['path']).read_bytes()).hexdigest()
    known={r['path'] for r in task.get('references',[])}
    task['references']+= [r for r in refs if r['path'] not in known]
    task['plan']=dict(mode='edit_result',quick_edit=task['edit'],images=attachments,logical_images=logical,scene_version=task['version'])
    task['plan']['prompt']=instruction(task['plan'])
    if task['edit']['fast']:
        task['status']='reviewed';task['plan']['review_method']='local_edit_template';task['plan_sha256']=plans.digest(task['plan']);(folder/'plan.json').write_bytes(plans.canonical(task['plan']))
    (folder/'prompt.txt').write_text(task['plan']['prompt'])
    return task


def clone_variant(source,folder):
    task=json.loads((source/'task.json').read_text());plan=task.get('plan',{})
    if not task.get('plan_sha256') or plans.digest(plan)!=task['plan_sha256']:raise ValueError('原方案未核对或已变化')
    for p in source.iterdir():
        if p.is_file() and p.suffix not in ('.zip','.tmp') and not p.name.startswith('result-') and p.name not in ('task.json','generation-usage.json','executed-prompt.txt'):shutil.copyfile(p,folder/p.name)
    task=copy.deepcopy(task);parent=task['id'];task.update(id=folder.name,created_at=time.time(),status='reviewed',results=[],generation_automatic=False,variant_of=parent,guide=f'evidence/view-images/{folder.name}/render.png',package=f'evidence/view-images/{folder.name}/handoff.zip')
    for k in ('thread_id','turn_id','confirmed_plan_sha256','error','usage','finished_at','updated_at'):task.pop(k,None)
    return task


def outside_difference(folder,path):
    with Image.open(folder/'edit-base.png') as im:base=np.asarray(im.convert('RGB'),float)
    with Image.open(folder/'edit-mask.png') as im:mask=np.asarray(im.convert('L'))>127
    with Image.open(path) as im:after=np.asarray(im.convert('RGB').resize((base.shape[1],base.shape[0])),float)
    return dict(outside_mean_absolute_difference=float(np.abs(after-base)[~mask].mean()) if (~mask).any() else None,range='0..255',comparison='generated result resized to edit-base pixels; no outside compositing')
