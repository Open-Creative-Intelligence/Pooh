"""Version-scoped appearance evidence, depth-tested reprojection and colour checks.

ID masks are geometry evidence, not a segmentation of the generated result.
Consequently colour discrepancies are warnings; shape/part count remain unknown.
"""
import hashlib
import json
import math
import re
import time
import shutil
import numpy as np
from PIL import Image, ImageFilter
from spatial_harness.scene.view_image_scene import basis, read_ids
from .view_image_controls import decode_depth, world_points


def read(path):
    return json.loads(path.read_text()) if path.is_file() else {}


def cards(folder, task, result, crop=None, label=None):
    """Retain aligned masks and crops without modifying the generated image."""
    ids=read_ids(folder/'ids.png')
    with Image.open(folder/str(result['path']).split('/')[-1]) as im:
        rgb=im.convert('RGB').resize((ids.shape[1],ids.shape[0]),Image.Resampling.LANCZOS)
    rows=[]
    for obj in task.get('objects',[]):
        if label is not None and obj['asset_label']!=label:continue
        mask=ids==obj['id']
        if crop is not None:
            x,y,r,b=crop;region=np.zeros(ids.shape,bool)
            region[int(y*ids.shape[0]):math.ceil(b*ids.shape[0]),int(x*ids.shape[1]):math.ceil(r*ids.shape[1])]=True
            mask &= region
        yy,xx=np.where(mask)
        if len(xx)<16:continue
        box=[int(xx.min()),int(yy.min()),int(xx.max())+1,int(yy.max())+1]
        key=hashlib.sha256((result['sha256']+obj['asset_label']+str(crop)).encode()).hexdigest()[:20]
        name='look-'+key+'.png';maskname='look-'+key+'-mask.png'
        rgba=rgb.convert('RGBA');rgba.putalpha(Image.fromarray(mask.astype('uint8')*255));rgba.crop(box).save(folder/name)
        Image.fromarray(mask.astype('uint8')*255).save(folder/maskname)
        rows.append(dict(key=key,label=obj['asset_label'],object_id=obj['id'],path=name,mask=maskname,box=box,pixels=len(xx),manual=crop is not None))
    return rows


def establish(folder,task,index,*,temporary=False,crop=None,label=None):
    result=task['results'][index]
    if not (folder/'ids.png').is_file() or not (folder/'depth.png').is_file():
        raise ValueError('旧任务缺少对齐的深度或物体图，请重新取景')
    if crop is not None:
        from .view_image_sources import crop as validate_crop
        crop=validate_crop(crop)
        if label not in [o['asset_label'] for o in task.get('objects',[])]:raise ValueError('请选择画面中的物体')
    rows=cards(folder,task,result,crop,label)
    previous=result.get('established_look',{})
    if crop is not None:
        rows=[c for c in previous.get('cards',[]) if c['label']!=label]+rows
    else:
        manual=[c for c in previous.get('cards',[]) if c.get('manual')]
        rows=[c for c in rows if c['label'] not in {m['label'] for m in manual}]+manual
    result['established_look']=dict(created_at=previous.get('created_at',time.time()),updated_at=time.time(),cards=rows,temporary=bool(temporary),scene_sha256=task['scene']['sha256'],camera=task['camera'],depth_encoding=task['depth_encoding'])
    return rows


def project(points, camera):
    local=(points-camera['position'])@basis(camera['quaternion'])
    clip=np.concatenate([local,np.ones((*local.shape[:2],1))],-1)@np.asarray(camera['projection_matrix']).reshape(4,4)
    ndc=clip[...,:2]/np.maximum(clip[...,3:4],1e-12)
    u=(ndc[...,0]+1)*camera['width']/2;v=(1-ndc[...,1])*camera['height']/2
    return u,v,-local[...,2],(clip[...,3]>0)&(u>=0)&(u<camera['width'])&(v>=0)&(v<camera['height'])


def reproject(camera,depth,ids,objects,evidence):
    points=world_points(camera,depth);rgba=np.zeros((*ids.shape,4),np.uint8)
    labels={o['asset_label']:o for o in objects}
    # Angle first, source sampling density second. Empty/occluded pixels stay empty.
    forward=-basis(camera['quaternion'])[:,2]
    ranked=sorted(evidence,key=lambda e:(-float(forward@(-basis(e['camera']['quaternion'])[:,2])),-e['resolution']))
    for row in ranked:
        u,v,z,inside=project(points,row['camera']);sd=row['depth'];h,w=sd.shape
        x=np.clip(u*w/row['camera']['width'],0,w-1).astype(int);y=np.clip(v*h/row['camera']['height'],0,h-1).astype(int)
        good=inside&(depth>0)&(sd[y,x]>0)&(np.abs(z-sd[y,x])<=np.maximum(sd[y,x]*.025,1e-5))&(rgba[...,3]==0)
        allowed=np.zeros(ids.shape,bool)
        for card in row['cards']:
            obj=labels.get(card['label'])
            if not obj:continue
            if (obj.get('person') or obj.get('animal') or obj.get('held_by')) and abs(camera['time_seconds']-row['camera']['time_seconds'])>.001:continue
            allowed |= (ids==obj['id'])&card['bits'][y,x]
        good &= allowed
        rgb=row['rgb'];ix=np.clip(u*rgb.shape[1]/row['camera']['width'],0,rgb.shape[1]-1).astype(int);iy=np.clip(v*rgb.shape[0]/row['camera']['height'],0,rgb.shape[0]-1).astype(int)
        rgba[good,:3]=rgb[iy[good],ix[good]];rgba[good,3]=255
    return rgba


def prepare(ws,folder,camera,scene,ids,encoding,scene_sha,*,enabled=True,excluded=(),temporary=None):
    if not enabled:return []
    if not isinstance(excluded,list) or not all(isinstance(k,str) for k in excluded):raise ValueError('外观卡选择无效')
    evidence=[];visible={o['asset_label'] for o in scene['visible']};chosen={}
    records=[(p,read(p)) for p in ws.path('evidence/view-images').glob('*/task.json')]
    excluded_labels={c['label'] for _,t in records for r in t.get('results',[]) for c in r.get('established_look',{}).get('cards',[]) if c['key'] in excluded}
    records.sort(key=lambda item:item[1].get('created_at',0))
    for path,t in records:
        if t.get('scene',{}).get('sha256')!=scene_sha:continue
        for index,result in enumerate(t.get('results',[])):
            if result.get('deleted'):continue
            temp=temporary=={'task_id':t['id'],'result_index':index}
            look=result.get('established_look')
            if not look or not (result.get('accepted') or temp or any(c.get('manual') for c in look['cards'])):continue
            cs=[c for c in look['cards'] if (result.get('accepted') or temp or c.get('manual')) and c['label'] in visible and c['label'] not in excluded_labels and c['key'] not in excluded and not c.get('disabled')]
            if not cs:continue
            with Image.open(path.parent/str(result['path']).split('/')[-1]) as im:rgb=np.array(im.convert('RGB'))
            enriched=[]
            for card in cs:
                with Image.open(path.parent/card['mask']) as im:bits=np.asarray(im.convert('L'))>0
                enriched.append(dict(card,bits=bits))
                # First established design wins; explicit manual redesign supersedes it.
                if card['label'] not in chosen or card.get('manual'):
                    chosen[card['label']]=(path.parent,card,t,index,temp)
            evidence.append(dict(camera=t['camera'],depth=decode_depth(path.parent/'depth.png',t['depth_encoding']),rgb=rgb,resolution=rgb.shape[0]*rgb.shape[1],cards=enriched))
    # Explicit manual redesign wins. Other accepted views may fill disoccluded surfaces.
    manual_keys={label:v[1]['key'] for label,v in chosen.items() if v[1].get('manual')}
    for row in evidence:row['cards']=[c for c in row['cards'] if c['label'] not in manual_keys or c['key']==manual_keys[c['label']]]
    refs=[]
    def importance(value):
        _,card,task,_,_=value
        obj=next(o for o in task['objects'] if o['asset_label']==card['label'])
        return (not card.get('manual'),not bool(obj.get('person') or obj.get('animal') or obj.get('prop') or re.search(r'gate|door|pier|pillar|house|building|vehicle|门|柱|房',card['label'],re.I)),-card['pixels'])
    for origin,card,t,index,temp in sorted(chosen.values(),key=importance):
        name='established-'+card['key']+'.png';shutil.copyfile(origin/card['path'],folder/name)
        refs.append(dict(path=name,purpose='design-card',person=card['label'],look_key=card['key'],name=card['label'],reason='established object design',accepted=not temp,temporary=temp,source_task=t['id'],source_result=index,manual=False))
    if evidence and 'projection' not in excluded:
        rgba=reproject(camera,decode_depth(folder/'depth.png',encoding),ids,scene['visible'],evidence)
        if (rgba[...,3]>0).any():
            Image.fromarray(rgba).save(folder/'established-look.png')
            refs.insert(0,dict(path='established-look.png',purpose='established-look',look_key='projection',name='Established appearance projection',reason='depth-tested visible surfaces; blank pixels unknown',manual=False))
    return refs


def colour_distance(a,b):
    def hist(pixels):
        h=np.histogramdd(pixels.reshape(-1,3)/256,bins=(8,8,8),range=((0,1),)*3)[0];return h/max(1,h.sum())
    return float(np.abs(hist(a)-hist(b)).sum()/2)


# Compare equal relative parts of the object across camera views.
PART_COLOUR_THRESHOLD=.46

def part_colours(rgb,mask,card):
    yy,xx=np.where(mask)
    if not len(xx):return []
    x0,x1=int(xx.min()),int(xx.max()+1);y0,y1=int(yy.min()),int(yy.max()+1)
    target=rgb[y0:y1,x0:x1];bits=mask[y0:y1,x0:x1]
    cy,cx=np.where(card[...,3]>128)
    if not len(cx):return []
    card=card[cy.min():cy.max()+1,cx.min():cx.max()+1]
    parts=[]
    for name,axis,side in [('upper',0,0),('lower',0,1),('left',1,0),('right',1,1)]:
        def select(array,valid):
            coords=np.indices(valid.shape)[axis]
            return array[valid & ((coords<valid.shape[axis]/2) if side==0 else (coords>=valid.shape[axis]/2)),:3]
        a=select(target,bits);b=select(card,card[...,3]>128)
        if min(len(a),len(b))<32:continue
        distance=colour_distance(a,b)
        box=[x0,y0,x1,y1];mid=(box[axis^1]+box[(axis^1)+2])/2
        box[(axis^1)+(0 if side else 2)]=mid
        parts.append(dict(part=name,colour_distance=round(distance,4),warning=distance>PART_COLOUR_THRESHOLD,
                          box=[box[0]/mask.shape[1],box[1]/mask.shape[0],box[2]/mask.shape[1],box[3]/mask.shape[0]]))
    return parts


def check(folder,task,path):
    ids=read_ids(folder/'ids.png') if (folder/'ids.png').is_file() else None
    if ids is None:return []
    with Image.open(path) as im:rgb=np.array(im.convert('RGB').resize((ids.shape[1],ids.shape[0])))
    checks=[]
    for ref in task.get('references',[]):
        if ref.get('purpose')!='design-card':continue
        obj=next((o for o in task.get('objects',[]) if o['asset_label']==ref.get('person')),None)
        if not obj:continue
        pixels=rgb[ids==obj['id']]
        with Image.open(folder/ref['path']) as im:
            card=np.array(im.convert('RGBA'));sample=card[card[...,3]>128,:3]
        if min(len(pixels),len(sample))<16:continue
        distance=colour_distance(pixels,sample)
        parts=part_colours(rgb,ids==obj['id'],card)
        colour_warning=distance>.55 or any(p['warning'] for p in parts)
        shape_score=None
        projection=folder/'established-look.png'
        if projection.is_file():
            with Image.open(projection) as im:projected=np.array(im.convert('RGBA'))
            support=(ids==obj['id'])&(projected[...,3]>128)
            if support.sum()>64 and support.sum()/max(1,(ids==obj['id']).sum())>.5:
                def edges(array):
                    gray=np.asarray(Image.fromarray(array).convert('L').filter(ImageFilter.FIND_EDGES),float)
                    return (gray>max(20,float(np.percentile(gray[support],65))))&support
                a,b=edges(rgb),edges(projected[...,:3])
                if a.sum()>8 and b.sum()>8:
                    def dilate(mask):return np.asarray(Image.fromarray(mask.astype('uint8')*255).filter(ImageFilter.MaxFilter(5)))>0
                    shape_score=float(((a&dilate(b)).sum()+(b&dilate(a)).sum())/(a.sum()+b.sum()))
        checks.append(dict(object=obj['asset_label'],object_id=obj['id'],parts=parts,look_key=ref.get('look_key'),colour_distance=round(distance,4),warning=colour_warning or (shape_score is not None and shape_score<.25),colour_warning=colour_warning,outline_similarity=None if shape_score is None else round(shape_score,4),shape_warning=shape_score is not None and shape_score<.25,shape_status='projected edge heuristic' if shape_score is not None else 'unverified',parts_status='unverified',reason='geometry-mask colour heuristic; lighting, occlusion and silhouette mismatch can affect score'))
    return checks


def mark_outdated(jobs):
    """Annotate response copies only; never mutate old saved generation results."""
    settings=[]
    for task in jobs:
        for result in task.get('results',[]):
            look=result.get('established_look',{})
            labels={c['label'] for c in look.get('cards',[]) if result.get('accepted') or c.get('manual')}
            if labels:settings.append((task['id'],task.get('scene',{}).get('sha256'),look.get('updated_at',look.get('created_at',0)),labels))
    for task in jobs:
        visible={o['asset_label'] for o in task.get('objects',[])}
        changed=set().union(*(labels&visible for jid,scene,stamp,labels in settings if jid!=task['id'] and scene==task.get('scene',{}).get('sha256') and stamp>task.get('created_at',0)))
        for result in task.get('results',[]):
            if changed:result.update(lookOutdated=True,look_outdated_objects=sorted(changed))
