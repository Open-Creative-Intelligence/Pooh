"""Nearest visible source-time detail crops, with explicit landmark fallbacks."""
import numpy as np
from PIL import Image
from . import view_image_sources as sources


def choose(ws,bundle,manifest,scene,time):
    frames={f['index']:f for f in manifest.get('frames',[]) if f.get('image') and f.get('time_seconds') is not None}
    objects={o['id']:o for o in manifest.get('objects',[])}
    tracks=sources.read(bundle/'body/manifest.json').get('tracks',{})
    refs=[];missing=[]
    for subject in scene['visible']:
        if not (subject.get('person') or subject.get('animal')):continue
        tid=subject.get('track');body=sources.read(bundle/tracks[tid]) if tid in tracks else {}
        body_frames={b['frame_index']:b for b in body.get('frames',[]) if b.get('status')=='estimated'}
        observations={b['frame_index']:b for b in objects.get(tid,{}).get('frames',[])}
        for i,b in body_frames.items():observations[i]={**observations.get(i,{}),**b}
        found=None
        for obs in sorted(observations.values(),key=lambda b:abs(frames.get(b['frame_index'],{}).get('time_seconds',1e20)-time)):
            f=frames.get(obs['frame_index'])
            if not f or not obs.get('mask'):continue
            mask_path=sources.source_image(ws,str((bundle/obs['mask']).relative_to(ws.root)))
            frame_path=sources.source_image(ws,str((bundle/f['image']).relative_to(ws.root)))
            if not mask_path.is_file() or not frame_path.is_file():continue
            with Image.open(mask_path) as im:bits=np.array(im.convert('L'));box=im.getbbox();w,h=im.size
            if box is None:continue
            with Image.open(frame_path) as im:
                if im.size!=(w,h):continue
            x,y,r,b=box;basis='upper subject mask estimate; no observed head/hand landmarks'
            # Native body output uses COCO's first five face and two wrist keypoints.
            points=np.asarray(body_frames.get(f['index'],{}).get('keypoints_2d',[]),float)
            head=[];hands=[]
            if points.ndim==2 and points.shape[1]==2:
                for i in [0,1,2,3,4,9,10]:
                    if i>=len(points) or not np.isfinite(points[i]).all():continue
                    u,v=points[i];ix,iy=int(u),int(v)
                    if 0<=ix<w and 0<=iy<h and bits[iy,ix]>0:(head if i<5 else hands).append([u,v])
            if head:
                pts=np.array(head+hands);pad=max(8,(r-x)*.14);a=pts.min(0)-pad;z=pts.max(0)+pad
                crop=[max(x,a[0]),max(y,a[1]),min(r,z[0]),min(b,z[1])];basis='visible source face and wrist keypoints inside the SAM mask'
            else:crop=[x,y,r,y+.6*(b-y)]
            found=dict(source_path=str((bundle/f['image']).relative_to(ws.root)),sample_index=f['index'],time_seconds=f['time_seconds'],target_time_seconds=time,
                crop_fraction=[float(v)/(w if i%2==0 else h) for i,v in enumerate(crop)],name=f['image'],purpose='expression',person=subject['asset_label'],object_id=subject['id'],track=tid,
                reason=f'Nearest visible source frame to director time {time:.3f}s; {basis}',detail_crop_basis=basis)
            break
        if found:refs.append(found)
        else:missing.append(dict(person=subject['asset_label'],purpose='expression',reason='No visible source frame with a usable mask for current-time expression details'))
    return refs,missing
