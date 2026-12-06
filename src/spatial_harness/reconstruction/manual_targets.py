"""User boxes exported with their exact source images. No LLM calls."""
import hashlib
import io
import json
import math
import zipfile
from pathlib import Path
from PIL import Image, ImageOps
from spatial_harness.agent.user_evidence import validate_regions


def box(value):
    if not isinstance(value,list) or len(value)!=4 or any(type(v) not in (int,float) or not math.isfinite(v) or not 0<=v<=1 for v in value) or not(value[0]<value[2] and value[1]<value[3]):raise ValueError('Invalid normalized box')
    return value


def export(ws,project,regions):
    refs={r['id']:r for r in project.get('references',[])}
    clean=validate_regions(regions,refs)
    if not clean:raise ValueError('请先添加至少一个手动目标')
    video_ids={r.get('source_video',{}).get('id') for r in clean}
    if len(video_ids)!=1:raise ValueError('同一个包请选择同一视频的帧，或仅选择普通照片')
    vid=next(iter(video_ids));video=next((v for v in project.get('videos',[]) if v['id']==vid),None)
    if vid and video is None:raise ValueError('原视频不存在')
    result={'schema':'spatial-manual-targets-v1','source_type':'video' if vid else 'images',
            'source_video_sha256':hashlib.sha256(ws.path(video['path']).read_bytes()).hexdigest() if video else None,'targets':[]}
    output=io.BytesIO()
    with zipfile.ZipFile(output,'w',zipfile.ZIP_DEFLATED) as z:
        for i,(r,original) in enumerate(zip(clean,regions)):
            purpose=original.get('purpose','model_asset')
            if purpose not in ('model_asset','analyze_motion','temporary_occluder'):raise ValueError('无效处理目的')
            if not vid and purpose=='analyze_motion':raise ValueError('运动分析请选择带时间戳的视频帧')
            source=ws.path(refs[r['reference_id']]['path'])
            if not source.is_relative_to(ws.path('evidence')):raise ValueError('目标必须来自原始素材')
            with Image.open(source) as im:
                im=ImageOps.exif_transpose(im).convert('RGB');data=io.BytesIO();im.save(data,format='PNG')
            raw=data.getvalue();name=f'frames/{i}.png';z.writestr(name,raw)
            result['targets'].append({'label':r['target'] or f'object_{i+1}','bbox':r['bbox'],
                'purpose':purpose,'motion_status':'unknown','independent_asset':purpose!='temporary_occluder',
                'image':name,'image_sha256':hashlib.sha256(raw).hexdigest(),
                'time_seconds':r.get('source_video',{}).get('time_seconds'),'reference_id':r['reference_id']})
        z.writestr('manifest.json',json.dumps(result,ensure_ascii=False))
    return output.getvalue()


def load(path,directory,source_hash=None):
    with zipfile.ZipFile(path) as z:
        if len(z.infolist())>9 or sum(x.file_size for x in z.infolist())>100_000_000:raise ValueError('Manual target package too large')
        m=json.loads(z.read('manifest.json'))
        if m.get('schema')!='spatial-manual-targets-v1' or m.get('source_type') not in ('video','images'):raise ValueError('Invalid manual target package')
        if m['source_type']=='video' and m.get('source_video_sha256')!=source_hash:raise ValueError('Wrong source video')
        ts=m.get('targets');paths=[];timestamps={}
        if not isinstance(ts,list) or not 1<=len(ts)<=8:raise ValueError('Use 1–8 manual targets')
        for i,t in enumerate(ts):
            box(t['bbox'])
            if t['purpose'] not in ('model_asset','analyze_motion','temporary_occluder'):raise ValueError('Invalid purpose')
            if m['source_type']=='video' and (type(t.get('time_seconds')) not in (float,int) or not math.isfinite(t['time_seconds']) or t['time_seconds']<0):raise ValueError('Invalid timestamp')
            if m['source_type']=='images' and t['purpose']=='analyze_motion':raise ValueError('Photos have no motion timing')
            if m['source_type']=='video':
                previous=timestamps.setdefault(t['time_seconds'],t['image_sha256'])
                if previous!=t['image_sha256']:raise ValueError('Conflicting images for the same video timestamp')
            raw=z.read(t['image'])
            if hashlib.sha256(raw).hexdigest()!=t['image_sha256']:raise ValueError('Source image changed')
            with Image.open(io.BytesIO(raw)) as im:im.verify()
            dest=Path(directory)/f'manual_{i}.png';dest.write_bytes(raw);paths.append(str(dest))
    return m,paths


def map_box(path,bbox,preprocess,resolution,expected_shape,temp):
    """Apply the SAME dimension-based image preprocessing to a rasterized box mask."""
    import numpy as np
    with Image.open(path) as im:w,h=im.size
    mask=Image.new('RGB',(w,h));from PIL import ImageDraw
    b=box(bbox);ImageDraw.Draw(mask).rectangle((math.floor(b[0]*w),math.floor(b[1]*h),math.ceil(b[2]*w)-1,math.ceil(b[3]*h)-1),fill='white')
    p=Path(temp)/'box-mask.png';mask.save(p)
    grid=preprocess([str(p)],image_resolution=resolution)
    if hasattr(grid,'detach'):grid=grid.detach().cpu().numpy()
    grid=np.asarray(grid)
    if grid.ndim==5 and grid.shape[0]==1:grid=grid[0]
    if grid.ndim!=4 or grid.shape[0]!=1 or tuple(grid.shape[-2:])!=tuple(expected_shape):raise ValueError('Box preprocessing grid mismatch')
    yy,xx=np.where(grid[0].mean(0)>.5)
    if len(xx)==0:raise ValueError('Selected object cropped out by geometry preprocessing')
    gh,gw=expected_shape
    x0,x1=xx.min()/gw,(xx.max()+1)/gw;y0,y1=yy.min()/gh,(yy.max()+1)/gh
    # SAM video accepts normalized XYWH, not center-based boxes.
    return [x0,y0,x1-x0,y1-y0]
