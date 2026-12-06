"""Measurements in one predicted metric camera frame; never silently fuse worlds."""
import hashlib
import json
from pathlib import Path
import numpy as np


def checked_array(folder, entry):
    path = (Path(folder)/entry['path']).resolve()
    path.relative_to(Path(folder).resolve())
    if hashlib.sha256(path.read_bytes()).hexdigest() != entry['sha256']:
        raise ValueError('测量证据已变化，请重新导入')
    return np.load(path, allow_pickle=False)


def measure(folder, pixels):
    folder = Path(folder); meta = json.loads((folder/'metadata.json').read_text())
    if meta.get('scale_status') != 'model_predicted_metric_not_measured':
        raise ValueError('证据尺度类型不受支持')
    if not isinstance(pixels,list) or len(pixels)!=2:
        raise ValueError('请选择两个点')
    points = checked_array(folder,meta['files']['points_camera_m'])
    valid = checked_array(folder,meta['files']['valid'])
    if points.shape != (meta['height'],meta['width'],3) or valid.shape != points.shape[:2]:
        raise ValueError('测量像素网格不一致')
    samples=[]
    for pixel in pixels:
        if not isinstance(pixel,list) or len(pixel)!=2 or any(type(x) is not int for x in pixel):
            raise ValueError('像素坐标无效')
        x,y=pixel
        if not 0<=x<meta['width'] or not 0<=y<meta['height'] or not valid[y,x] or not np.isfinite(points[y,x]).all():
            raise ValueError('选中的位置没有有效深度，请重新选点')
        samples.append(points[y,x].astype(float))
    result={'distance_m':float(np.linalg.norm(samples[1]-samples[0])), 'pixels':pixels,
            'points_camera_m':[p.tolist() for p in samples], 'measurement':'3D straight-line endpoint distance; not surface path length',
            'scale_status':'model_predicted_metric_not_measured','calibrated':False,
            'world_alignment':meta.get('world_alignment','not_established'),'normal_angle_degrees':None}
    if 'normals_camera' in meta['files']:
        normals=checked_array(folder,meta['files']['normals_camera'])
        ns=[normals[y,x] for x,y in pixels]
        if all(np.isfinite(n).all() and np.linalg.norm(n)>1e-6 for n in ns):
            cosine=np.dot(ns[0],ns[1])/np.linalg.norm(ns[0])/np.linalg.norm(ns[1])
            result['normal_angle_degrees']=float(np.degrees(np.arccos(np.clip(cosine,-1,1))))
    return result


def measure_registered(ws, frame, pixels):
    image = ws.path(frame['image'])
    if hashlib.sha256(image.read_bytes()).hexdigest() != frame['image_sha256']:
        raise ValueError('原图已变化，不能与旧深度测量')
    return measure(ws.path(frame['directory']), pixels)
