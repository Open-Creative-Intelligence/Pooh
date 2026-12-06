"""Bounded rigid registration of temporal object observations, never proof of identity."""
import json
import hashlib
import numpy as np
from .frame_timeline import MAX_TOTAL_FRAMES

# Bundle coordinates are Y-up; Blender uses Z-up. Applied to all objects, never refitted.
TO_BLENDER = np.array([[1.,0,0],[0,0,-1],[0,1,0]])


def read_points(path, limit=800):
    """Read the worker's binary xyz/rgb PLY contract, not arbitrary executable input."""
    with path.open('rb') as f:
        header=[]
        for _ in range(32):
            line=f.readline(256).decode('ascii').strip();header.append(line)
            if line=='end_header':break
        expected=['property float x','property float y','property float z','property uchar red','property uchar green','property uchar blue']
        props=[s for s in header if s.startswith('property ')]
        if 'format binary_little_endian 1.0' not in header or props!=expected or header[-1]!='end_header':
            raise ValueError('Motion requires the GPU worker binary XYZ/RGB PLY format')
        count=int(next(s.split()[-1] for s in header if s.startswith('element vertex ')))
        if not 10<=count<=1000000:raise ValueError('Insufficient or excessive points')
        dtype=np.dtype([('xyz','<f4',(3,)),('rgb','u1',(3,))])
        raw=f.read(count*dtype.itemsize)
        if len(raw)!=count*dtype.itemsize:raise ValueError('Truncated point cloud')
        pts=np.frombuffer(raw,dtype=dtype)['xyz'].astype(float)
    if not np.isfinite(pts).all():raise ValueError('Nonfinite point coordinates')
    return pts[np.linspace(0,len(pts)-1,min(limit,len(pts)),dtype=int)]


def nearest(a,b):
    indices=[];distances=[]
    for chunk in np.array_split(a,max(1,int(np.ceil(len(a)/128)))):
        d=((chunk[:,None]-b[None])**2).sum(-1);i=d.argmin(1)
        indices.extend(i);distances.extend(np.sqrt(d[np.arange(len(i)),i]))
    return np.asarray(indices),np.asarray(distances)


def fit_rigid(source,target):
    if min(len(source),len(target))<10:raise ValueError('At least 10 points required')
    scale=float(np.linalg.norm(np.ptp(source,axis=0)))
    if scale<1e-8 or np.linalg.matrix_rank(source-source.mean(0))<2:raise ValueError('Degenerate cloud')
    r=np.eye(3);t=np.median(target,axis=0)-np.median(source,axis=0)
    for _ in range(25):
        moved=source@r.T+t;idx,dist=nearest(moved,target)
        keep=dist<=np.quantile(dist,.8)
        a=moved[keep];b=target[idx[keep]];ac=a.mean(0);bc=b.mean(0)
        u,_,vt=np.linalg.svd((a-ac).T@(b-bc));dr=vt.T@u.T
        if np.linalg.det(dr)<0:vt[-1]*=-1;dr=vt.T@u.T
        dt=bc-dr@ac;r=dr@r;t=dr@t+dt
        if np.linalg.norm(dt)<scale*1e-6 and np.linalg.norm(dr-np.eye(3))<1e-5:break
    moved=source@r.T+t;_,forward=nearest(moved,target);_,back=nearest(target,moved)
    error=float((np.median(forward)+np.median(back))/2/scale)
    coverage=float(min(np.mean(forward<scale*.08),np.mean(back<scale*.08)))
    transform=np.eye(4);transform[:3,:3]=r;transform[:3,3]=t
    return {'matrix':transform.tolist(),'relative_error':error,'coverage':coverage,
            'usable':bool(error<.04 and coverage>=.65)}


def analyze(ws, object_id):
    path=ws.path('evidence/reconstruction/manifest.json');m=json.loads(path.read_text())
    if m.get('time_basis')=='view_order_not_time':raise ValueError('Independent photos have no verified motion timestamps')
    if not m['coordinates'].startswith('glTF-compatible'):raise ValueError('Unknown coordinate system: explicit conversion required')
    matches=[o for o in m['objects'] if o['id']==object_id]
    if len(matches)!=1:raise ValueError('Select one unique reconstruction object ID')
    obj=matches[0];frames=sorted(obj['frames'],key=lambda f:f['time_seconds'])
    if len(frames)<2 or len(frames)>MAX_TOTAL_FRAMES:raise ValueError(f'Need 2–{MAX_TOTAL_FRAMES} observations for motion')
    times=[f['time_seconds'] for f in frames]
    if not np.isfinite(times).all() or any(b<=a for a,b in zip(times,times[1:])):raise ValueError('Timestamps must increase strictly')
    base=next(f for f in frames if f['frame_index']==obj['representative_frame'])
    def cloud(f):return read_points(ws.path('evidence/reconstruction/'+f['path']))@TO_BLENDER.T
    source=cloud(base);rows=[]
    for f in frames:
        try:
            result=fit_rigid(source,cloud(f))
            rows.append({'frame_index':f['frame_index'],'time_seconds':f['time_seconds'],**result})
        except ValueError as e:rows.append({'frame_index':f['frame_index'],'time_seconds':f['time_seconds'],'usable':False,'error':str(e)})
    all_ok=all(r['usable'] for r in rows)
    tag=hashlib.sha256(object_id.encode()).hexdigest()[:16]
    relative=f'work/motion/{tag}.json';dest=ws.path(relative);dest.parent.mkdir(exist_ok=True)
    report={'schema':'spatial-motion-v1','object_id':object_id,'coordinates':'Blender world Z-up',
        'units':m['units'],'representative_frame':base['frame_index'],'representative_time':base['time_seconds'],
        'source_manifest_sha256':hashlib.sha256(path.read_bytes()).hexdigest(),
        'missing_frames':sorted({f['index'] for f in m['frames'] if 'index' in f}-{f['frame_index'] for f in frames}),
        'registration_passed':all_ok,'motion_verified':False,'frames':rows,
        'status':'rigid_estimate' if all_ok else 'needs_review_or_nonrigid',
        'limitations':['ICP can confuse symmetric shapes or partial views. Track identity and camera motion are not independently verified.',
                      'Transforms map the representative world pose to each observation; no per-object scale normalization.']}
    dest.write_text(json.dumps(report,indent=2));return {'path':relative,**report}
