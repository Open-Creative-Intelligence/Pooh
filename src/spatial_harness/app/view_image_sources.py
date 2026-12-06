"""Resolve source cameras and appearance images within the selected project."""
import io
import json
import math
import os
from pathlib import Path

import numpy as np
from PIL import Image, ImageFilter, ImageStat

from spatial_harness.previs.body_facing import torso_front
from spatial_harness.reconstruction.video_frames import command


def read(path):
    return json.loads(path.read_text()) if path.is_file() else {}


def versions(ws, project):
    result = {project['version']:project['model']}
    name = Path(project['model']).name
    for v in project.get('history', []):
        path = f"versions/{v['id']}/{name}"
        if ws.path(path).is_file():
            result[v['id']] = path
    return result


def source_image(ws, name):
    path = ws.path(name)
    if not path.is_relative_to(ws.path('evidence')) or path.suffix.lower() not in {'.jpg','.jpeg','.png','.webp'}:
        raise ValueError('原片路径无效')
    return path


def catalogue(ws, project, model_path):
    root = ws.path(project.get('reconstruction') or 'evidence/reconstruction/manifest.json')
    manifest = read(root)
    frames = manifest.get('frames', [])
    synced = project.get('synced_source_video')
    videos = project.get('videos', [])
    video = next((v for v in videos if v['path']==synced), videos[0] if len(videos)==1 else None)
    timeline = read(ws.path(project['camera_timeline'])) if project.get('camera_timeline') else manifest
    timeline_frames = timeline.get('frames', [])
    origin = timeline_frames[0].get('time_seconds',0) if timeline_frames else 0
    side = read(ws.path(model_path).with_name('source-cameras.json'))
    cameras = []
    def add(c, source, clip=0):
        if not all(c.get(k,0)>0 for k in ('fx','fy','width','height')):
            return
        pose = c.get('camera_to_world')
        if pose is None and c.get('world_to_camera'):
            pose = (np.linalg.inv(c['world_to_camera']) @ np.diag([1,-1,-1,1])).tolist()
        if pose is not None:
            cameras.append(dict(c,pose=pose,source=source,clip_time=clip))
    for f in side.get('images',[]):
        add(f,dict(source_path=f['image'],name=f.get('name') or f['image']))
    if video:
        sampling=manifest.get('sampling') or {}
        # A Blender camera export may include the exclusive end of the video.
        # When provenance proves the final decoded source frame, never ask the
        # decoder for a camera timestamp after it or silently shift that time.
        last_time=None
        if frames and sampling.get('source_frame_count') and sampling.get('window_stop_index')==sampling['source_frame_count']:
            last_time=max(f.get('time_seconds',0) for f in frames)
        for f in (side.get('video') or {}).get('frames',[]):
            if last_time is not None and origin+f['time']>last_time+.001:
                continue
            add(f,video_at(video,origin+f['time']),f['time'])
    if not cameras:
        for f in timeline_frames:
            t=f.get('time_seconds',0)
            if video:
                src=video_at(video,t)
            elif f.get('image'):
                src=dict(source_path=str((root.parent/f['image']).relative_to(ws.root)),name=f['image'])
            else:
                continue
            add(f.get('calibration') or {},src,t-origin)
        for ref in project.get('references',[]):
            add(ref.get('calibration') or {},photo(ref))
    return cameras, root.parent, manifest, video


def video_at(video,t):
    return dict(video_id=video['id'],source_path=video['path'],time_seconds=t,name=f"{video.get('name','Video')} @ {t:.3f}s")


def photo(ref):
    return dict(reference_id=ref['id'],source_path=ref['path'],name=ref.get('name') or ref['path'])


def sharpness(path):
    with Image.open(path) as im:
        im.thumbnail((250,250))
        gray=im.convert('L')
        edges=gray.filter(ImageFilter.FIND_EDGES)
        return ImageStat.Stat(edges.crop((1,1,edges.width-1,edges.height-1))).var[0] if min(edges.size)>2 else 0


def sampled(items,limit):
    if len(items)<=limit:
        return items
    return [items[round(i*(len(items)-1)/(limit-1))] for i in range(limit)]


def generated(ws):
    """Only persisted results in this project, never inferred acceptance."""
    rows=[]
    for path in ws.path('evidence/view-images').glob('*/task.json'):
        task=read(path)
        for i,result in enumerate(task.get('results',[])):
            if result.get('deleted'):continue
            rows.append(dict(task_id=task['id'],result_index=i,source_path=result['path'],
                name=f"Generation {task['id'][:8]} / {i+1}",accepted=result.get('accepted') is True,
                sha256=result['sha256'],camera=task.get('camera'),created_at=result.get('created_at',0)))
    return sorted(rows,key=lambda r:-r['created_at'])


def picker_catalogue(ws,project):
    manifest=read(ws.path(project.get('reconstruction') or 'evidence/reconstruction/manifest.json'))
    bundle=ws.path(project.get('reconstruction') or 'evidence/reconstruction/manifest.json').parent
    videos=project.get('videos',[])
    video=next((v for v in videos if v['path']==project.get('synced_source_video')),videos[0] if len(videos)==1 else {})
    images=[dict(photo(r),kind='photo') for r in project.get('references',[])]
    images += [dict(source_path=str((bundle/f['image']).relative_to(ws.root)),name=f['image'],
                    sample_index=f['index'],time_seconds=f.get('time_seconds'),kind='keyframe',origin_video_id=video.get('id'))
               for f in manifest.get('frames',[]) if f.get('image')]
    return dict(images=images,videos=project.get('videos',[]),generated=generated(ws))


def crop(value):
    if not isinstance(value,(list,tuple)) or len(value)!=4 or any(type(x) not in (int,float) or not math.isfinite(x) for x in value):
        raise ValueError('参考图框选无效')
    x,y,r,b=value
    if not 0<=x<r<=1 or not 0<=y<b<=1:
        raise ValueError('参考图框选无效')
    return list(value)


def choose(ws, project, bundle, manifest, video, match, scene, mode, *, settings=None, consistency=True, camera=None):
    frames = {f['index']:f for f in manifest.get('frames',[]) if f.get('image')}
    refs=[]
    missing=[]
    base=match.get('closest') if mode=='edit_original' else match.get('setting')
    if mode=='edit_original' and base:
        refs.append(dict(base,purpose='base',reason='closest source camera'))
    tracks=read(bundle/'body/manifest.json').get('tracks',{})
    objects={o['id']:o for o in manifest.get('objects',[])}
    subjects=sorted(scene['visible'],key=lambda r:-(1000 if r.get('person') or r.get('animal') else 0)-r['coverage_percent'])
    used=set()
    for subject in subjects:
        tid=subject.get('track')
        obj=objects.get(tid,{})
        identity=subject.get('person') or subject.get('animal') or (tid and tid in tracks)
        prop=subject.get('held_by') or subject.get('prop') or (subject['coverage_percent']>=1 and obj and not obj.get('static'))
        if not identity and not prop:
            continue
        if tid and tid in used:
            continue
        body=read(ws.path(str((bundle/tracks[tid]).relative_to(ws.root)))) if tid in tracks else {}
        body_frames={f['frame_index']:f for f in body.get('frames',[]) if f.get('status')=='estimated'}
        observations={f['frame_index']:f for f in obj.get('frames',[])}
        for i,b in body_frames.items():
            observations[i]={**observations.get(i,{}),**b}
        ranked=[]
        for b in sampled(list(observations.values()),36):
            f=frames.get(b['frame_index'])
            if not f or not b.get('mask'):
                continue
            path=source_image(ws,str((bundle/f['image']).relative_to(ws.root)))
            mask=source_image(ws,str((bundle/b['mask']).relative_to(ws.root)))
            if not mask.is_file() or not path.is_file():
                continue
            with Image.open(mask) as m, Image.open(path) as original:
                bits=m.convert('L')
                if bits.size!=original.size:
                    continue
                area=float(np.mean(np.asarray(bits)>0)); box=bits.getbbox()
                if not box:
                    continue
                norm=tuple(v/(bits.width if i%2==0 else bits.height) for i,v in enumerate(box))
            front=torso_front(b.get('points',{})) if b.get('points') else None
            facing=subject.get('facing','facing camera')
            direction=1.
            if front is not None and b.get('torso_keypoints_in_mask',4)>=4:
                # Body observations are in source-camera coordinates (-Z faces the source).
                target={'facing camera':-1.,'back to camera':1.,'side-on':0.}.get(facing)
                if target is not None:
                    direction=2.1-abs(float(front[2])-target)
            score=area*direction*(1+math.log1p(sharpness(path)))
            ranked.append((score,f,norm))
        if ranked:
            _,f,norm=max(ranked,key=lambda x:x[0])
            refs.append(dict(source_path=str((bundle/f['image']).relative_to(ws.root)),name=f['image'],sample_index=f['index'],
                time_seconds=f.get('time_seconds'),crop_fraction=norm,purpose='identity' if identity else 'prop',track=tid,
                person=subject['asset_label'],object_id=subject.get('id'),
                reason='SAM mask area and sharpness; source body facing matched to target view when available'))
            used.add(tid)
        elif identity:
            missing.append(subject['asset_label'])
    if mode=='new_view':
        if settings:
            refs.extend(settings)
        elif base:
            refs.append(dict(base,purpose='setting',reason='coverage unavailable; registered viewing-direction fallback'))
    if not refs:
        photos=[dict(source_path=str((bundle/f['image']).relative_to(ws.root)),name=f['image'],time_seconds=f.get('time_seconds')) for f in frames.values()]
        photos=photos or [photo(r) for r in project.get('references',[])]
        ranked=[(sharpness(source_image(ws,s['source_path'])),s) for s in sampled(photos,36) if source_image(ws,s['source_path']).is_file()]
        if ranked:
            refs.append(dict(max(ranked,key=lambda x:x[0])[1],purpose='base' if mode=='edit_original' else 'setting',reason='sharpest available source; identity evidence unavailable'))
    if consistency and camera:
        from spatial_harness.scene.view_image_scene import basis,degrees
        candidates=[]
        for result in generated(ws):
            other=result.get('camera')
            if not result['accepted'] or not other:
                continue
            angle=degrees((np.trace(basis(camera['quaternion']).T@basis(other['quaternion']))-1)/2)
            distance=float(np.linalg.norm(np.asarray(camera['position'])-other['position']))
            scale=max(1e-6,float(scene.get('scene_scale',1)))
            if angle<=15 and distance/scale<=.1:
                candidates.append((angle+distance/scale*100,result))
        if candidates:
            result=min(candidates,key=lambda r:r[0])[1]
            refs.append(dict(result,purpose='consistency',reason='user-adopted generation at a nearby registered camera'))
    scene['missing_identity_references']=missing
    return refs,bool(missing or not used)


def budget(refs, controls, mode, maximum=10):
    """Reserve controls/edit context, then keep manual choices and visible identities."""
    available=maximum-len(controls)-(2 if mode=='edit_original' else 0)
    if available<0:
        raise ValueError('控制图超过输入上限')
    priority={'base':0,'identity':2,'prop':3,'setting':4,'consistency':5,'style':6,'lighting':6,'appearance':7}
    ranked=sorted(enumerate(refs),key=lambda r:(0 if r[1].get('manual') else priority.get(r[1]['purpose'],8),r[0]))
    keep={i for i,_ in ranked[:available]}
    dropped=[dict(name=r.get('name'),purpose=r['purpose'],person=r.get('person'),reason=f'Input limit {maximum}, including controls; lower priority than selected inputs') for i,r in enumerate(refs) if i not in keep]
    return [r for i,r in enumerate(refs) if i in keep],dropped


async def materialize(ws,source,out):
    if source.get('video_id'):
        t=source['time_seconds']
        if type(t) not in (float,int) or not math.isfinite(t) or not 0<=t<86400:
            raise ValueError('原片时间无效')
        path=ws.path(source['source_path'])
        raw=await command([os.environ.get('FFMPEG_BIN','ffmpeg'),'-nostdin','-v','error','-protocol_whitelist','file,pipe',
                           '-ss',str(t),'-i',str(path),'-frames:v','1','-vf',"scale=w='min(2048,iw)':h='min(2048,ih)':force_original_aspect_ratio=decrease",
                           '-f','image2pipe','-vcodec','png','pipe:1'])
        if not raw:
            raise ValueError('无法读取该时间的原片')
        src=io.BytesIO(raw)
    else:
        src=source_image(ws,source['source_path'])
        if source.get('sha256'):
            import hashlib
            if hashlib.sha256(src.read_bytes()).hexdigest()!=source['sha256']:
                raise ValueError('参考图片已变化')
    with Image.open(src) as im:
        if source.get('crop_fraction'):
            x,y,r,b=source['crop_fraction']
            crop(source['crop_fraction'])
            pad=0
            im=im.crop((max(0,int((x-pad)*im.width)),max(0,int((y-pad)*im.height)),
                        min(im.width,math.ceil((r+pad)*im.width)),min(im.height,math.ceil((b+pad)*im.height))))
        im.thumbnail((2048,2048),Image.Resampling.LANCZOS)
        im.convert('RGB').save(out)

