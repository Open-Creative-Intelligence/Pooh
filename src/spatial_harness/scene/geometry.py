"""Measured-depth surface utilities. Imported inside Blender (numpy required).

Only PINHOLE COLMAP cameras + axial Z-depth in the same world units are supported.
No invented hidden geometry, automatic scale fitting, or watertightness claims.
"""
import json
from pathlib import Path
import numpy as np


def safe_path(root, name):
    path = (Path(root) / name).resolve()
    if not path.is_relative_to(Path(root).resolve()):
        raise ValueError('Geometry input escapes workspace')
    return path


def rotation(q):
    q = np.asarray(q, dtype=float)
    if not np.isfinite(q).all() or np.linalg.norm(q) < 1e-9:
        raise ValueError('Invalid camera quaternion')
    w, x, y, z = q / np.linalg.norm(q)
    return np.array([[1-2*(y*y+z*z), 2*(x*y-z*w), 2*(x*z+y*w)],
                     [2*(x*y+z*w), 1-2*(x*x+z*z), 2*(y*z-x*w)],
                     [2*(x*z-y*w), 2*(y*z+x*w), 1-2*(x*x+y*y)]])


def catalog(root):
    root = Path(root)
    cameras = {}
    for line in (root/'evidence/sparse/0/cameras.txt').read_text().splitlines():
        if not line.strip() or line.startswith('#'): continue
        v = line.split()
        if v[1] != 'PINHOLE':
            raise ValueError('Only undistorted PINHOLE cameras supported; do not guess distortion')
        cameras[int(v[0])] = dict(width=int(v[2]), height=int(v[3]), K=list(map(float,v[4:8])))
    refs = json.loads((root/'evidence/feedback.json').read_text()).get('references', [])
    by_name = {r['name']:r for r in refs}
    views = []
    lines = iter((root/'evidence/sparse/0/images.txt').read_text().splitlines())
    for line in lines:
        if not line.strip() or line.startswith('#'): continue
        v = line.split(); next(lines, None)  # second line is POINTS2D, including empty lines
        if len(v) < 10 or v[9] not in by_name: continue
        ref = by_name[v[9]]
        depth = 'evidence/depths/'+Path(v[9]).stem+'.npy'
        if not safe_path(root,depth).is_file(): continue
        safe_path(root,ref['path'])
        w2c = np.eye(4); w2c[:3,:3] = rotation(list(map(float,v[1:5]))); w2c[:3,3] = list(map(float,v[5:8]))
        views.append({**cameras[int(v[8])], 'id':ref['id'], 'name':v[9], 'image':ref['path'],
                      'depth':depth, 'world_to_camera':w2c.tolist()})
    if not views: raise ValueError('No matched image/depth/calibration triplets')
    return views


def load_depth(root, view):
    d = np.load(safe_path(root, view['depth']), allow_pickle=False)
    if d.shape != (view['height'], view['width']) or d.dtype.kind not in 'fiu':
        raise ValueError('Depth shape/type does not match camera')
    return d.astype(np.float32)


def backproject(view, u, v, z):
    fx,fy,cx,cy = view['K']
    cam = np.stack(((u-cx)*z/fx, (v-cy)*z/fy, z), axis=-1)
    m = np.asarray(view['world_to_camera'])
    return (cam-m[:3,3]) @ m[:3,:3]


def project(view, xyz):
    m = np.asarray(view['world_to_camera']); cam = xyz @ m[:3,:3].T + m[:3,3]
    fx,fy,cx,cy = view['K']; z = cam[:,2]
    den = np.where(z>1e-8,z,1)
    return np.stack((fx*cam[:,0]/den+cx,fy*cam[:,1]/den+cy),axis=-1), z


def alignment(view, depth, points):
    uv,z = project(view,points)
    good = (z>0)&np.isfinite(uv).all(axis=1)&(uv[:,0]>=0)&(uv[:,0]<view['width']-1)&(uv[:,1]>=0)&(uv[:,1]<view['height']-1)
    uv,z = uv[good].astype(int),z[good]
    observed = depth[uv[:,1],uv[:,0]]
    valid = np.isfinite(observed)&(observed>0)
    error = np.abs(z[valid]-observed[valid])/np.maximum(observed[valid],1e-8)
    # Multiple cloud surfaces project to one pixel. Ignore points behind the observed surface.
    visible = z[valid] <= observed[valid]*1.05
    e = error[visible]
    median = float(np.median(e)) if len(e) else None
    passed = bool(len(e)>=100 and median is not None and median<.05 and np.mean(e<.05)>.6)
    return {'passed':passed,'projected_samples':int(len(error)), 'visible_samples':int(len(e)),
            'median_relative_depth_error':median,'within_5_percent':float(np.mean(e<.05)) if len(e) else 0,
            'note':'Sampled cloud/depth consistency only; not full calibration or independent reconstruction accuracy.'}


def surface(view, depth, stride=8, max_relative_jump=.04, bbox=None):
    if not 4 <= stride <= 32: raise ValueError('Stride must be 4–32')
    h,w = depth.shape
    vv,uu = np.meshgrid(np.arange(0,h,stride),np.arange(0,w,stride),indexing='ij')
    z=depth[vv,uu]; valid=np.isfinite(z)&(z>0)
    if bbox is not None:
        x0,y0,x1,y1=bbox
        if not (0<=x0<x1<=1 and 0<=y0<y1<=1): raise ValueError('bbox must be normalized x0,y0,x1,y1')
        valid &= (uu>=x0*w)&(uu<=x1*w)&(vv>=y0*h)&(vv<=y1*h)
    clean=np.where(valid,z,0)
    xyz=backproject(view,uu,vv,clean).reshape(-1,3)
    rows,cols=z.shape; a=(np.arange(rows-1)[:,None]*cols+np.arange(cols-1)[None,:]).ravel()
    faces=np.concatenate((np.stack((a,a+cols,a+1),axis=1),np.stack((a+1,a+cols,a+cols+1),axis=1)))
    dz=clean.ravel()[faces]
    keep=valid.ravel()[faces].all(axis=1)&((dz.max(axis=1)-dz.min(axis=1))<=max_relative_jump*np.maximum(dz.min(axis=1),1e-8))
    faces=faces[keep]
    if not len(faces):raise ValueError('No valid connected depth triangles')
    used,inv=np.unique(faces,return_inverse=True)
    uv=np.stack((uu.ravel()/w,1-vv.ravel()/h),axis=1)
    return xyz[used], inv.reshape(-1,3), uv[used]
