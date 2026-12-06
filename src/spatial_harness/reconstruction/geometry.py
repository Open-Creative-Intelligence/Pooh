import numpy as np


def unproject(depth, intrinsics, world_to_camera):
    """Optical-axis depth -> shared world coordinates; no object-dependent fitting."""
    depth=np.asarray(depth,dtype=float);k=np.asarray(intrinsics,dtype=float);e=np.asarray(world_to_camera,dtype=float)
    if depth.ndim!=2 or k.shape!=(3,3) or e.shape not in [(3,4),(4,4)]:raise ValueError('Invalid camera/depth dimensions')
    if not np.isfinite(k).all() or not np.isfinite(e).all() or k[0,0]<=0 or k[1,1]<=0:raise ValueError('Invalid camera')
    y,x=np.indices(depth.shape)
    rays=np.stack([x,y,np.ones_like(x)],-1)@np.linalg.inv(k).T
    camera=rays*depth[...,None]
    return (camera-e[:3,3])@e[:3,:3]


def valid_depth(depth, confidence, quantile=.2):
    if depth.shape!=confidence.shape:raise ValueError('Confidence/depth pixel mismatch')
    valid=np.isfinite(depth)&(depth>0)&np.isfinite(confidence)
    if valid.any():valid &= confidence>=np.quantile(confidence[valid],quantile)
    return valid


def write_ply(path,points,colors,limit=50000):
    points=np.asarray(points).reshape(-1,3);colors=np.asarray(colors).reshape(-1,3)
    if len(points)!=len(colors):raise ValueError('Point/color mismatch')
    good=np.isfinite(points).all(1);points=points[good];colors=colors[good]
    stride=max(1,int(np.ceil(len(points)/limit)))
    points=points[::stride];colors=np.clip(colors[::stride],0,255).astype('u1')
    path.parent.mkdir(parents=True,exist_ok=True)
    records=np.empty(len(points),dtype=[('xyz','<f4',(3,)),('rgb','u1',(3,))]);records['xyz']=points;records['rgb']=colors
    header=f'ply\nformat binary_little_endian 1.0\nelement vertex {len(points)}\nproperty float x\nproperty float y\nproperty float z\nproperty uchar red\nproperty uchar green\nproperty uchar blue\nend_header\n'
    with path.open('wb') as f:f.write(header.encode());f.write(records.tobytes())
    return {'point_count':len(points),'bounds':{'min':points.min(0).tolist(),'max':points.max(0).tolist()} if len(points) else None,
            'centroid':points.mean(0).tolist() if len(points) else None}


def similarity(src, dst, rounds=3, keep=.8):
    """Scale, rotation and translation with dst ≈ s·R·src + t (Umeyama), refitted on the best `keep` share of points each round.
    Returns s, R, t and the median residual."""
    src=np.asarray(src,dtype=float);dst=np.asarray(dst,dtype=float)
    if src.shape!=dst.shape or src.ndim!=2 or src.shape[1]!=3 or len(src)<10:raise ValueError('Need at least 10 matching 3D points')
    use=np.ones(len(src),bool)
    for _ in range(rounds):
        a,b=src[use],dst[use];ma,mb=a.mean(0),b.mean(0);A,B=a-ma,b-mb
        U,S,Vt=np.linalg.svd(B.T@A/len(a));D=np.eye(3);D[2,2]=np.sign(np.linalg.det(U@Vt))
        R=U@D@Vt;s=float((S*np.diag(D)).sum()/(A**2).sum()*len(a));t=mb-s*R@ma
        res=np.linalg.norm(src@R.T*s+t-dst,axis=1);use=res<=np.quantile(res,keep)
    return s,R,t,float(np.median(res))


def blend_camera(a, b, w):
    """World-to-camera [R|t] a fraction w of the way from a to b: centres move in a line, rotations along the shortest arc."""
    ca,cb=-a[:3,:3].T@a[:3,3],-b[:3,:3].T@b[:3,3];d=b[:3,:3]@a[:3,:3].T
    angle=np.arccos(np.clip((np.trace(d)-1)/2,-1,1))
    if angle<1e-9:r=a[:3,:3]
    else:
        axis=np.array([d[2,1]-d[1,2],d[0,2]-d[2,0],d[1,0]-d[0,1]])/(2*np.sin(angle));x=np.array([[0,-axis[2],axis[1]],[axis[2],0,-axis[0]],[-axis[1],axis[0],0]])
        r=(np.eye(3)+np.sin(w*angle)*x+(1-np.cos(w*angle))*x@x)@a[:3,:3]
    c=(1-w)*ca+w*cb
    return np.concatenate([r,(-r@c)[:,None]],1)


def merge_windows(parts, windows, anchors=()):
    """Join geometry predicted in overlapping batches of one frame sequence into the first batch's world.

    parts: per window (rgb[n,h,w,3], depth[n,h,w], conf[n,h,w], world_to_camera[n,3,4], intrinsics[n,3,3]);
    windows: per window the global frame indices it covers, in order, each overlapping the one before; anchors: indices
    that are in every window but not in the time sequence (photos beside a video): they help the fit and are not blended.
    The same image on the same pixel grid in two batches gives exact 3D correspondences, so each batch is placed by a
    similarity fit on the overlapping frames' confident pixels (not on camera centres, which a straight track leaves
    free to roll). Across the shared frames the cameras and depths pass gradually from the earlier batch to the later one. Returns the joined arrays and a report per batch."""
    if len(parts)!=len(windows) or not parts:raise ValueError('One prediction per window')
    rgb,depth,conf,ext,k=[list(x) for x in parts[0]]
    order=list(windows[0]);first=[g for g in order if g not in anchors];report=[{'frames':[first[0],first[-1]],'scale':1.0,'median_residual_relative':0.0}]
    for (prgb,pdepth,pconf,pext,pk),win in zip(parts[1:],windows[1:]):
        shared=[g for g in win if g in order]
        if len(shared)<2:raise ValueError('Batches must overlap by at least two frames')
        src,dst=[],[]
        rng=np.random.default_rng(0)
        for g in shared:
            i,j=order.index(g),win.index(g)
            ok=valid_depth(depth[i],conf[i])&valid_depth(pdepth[j],pconf[j])
            a=unproject(pdepth[j],pk[j],pext[j])[ok];b=unproject(depth[i],k[i],ext[i])[ok]
            if len(a)>4000:pick=rng.choice(len(a),4000,replace=False);a,b=a[pick],b[pick]
            src.append(a);dst.append(b)
        s,R,t,res=similarity(np.concatenate(src),np.concatenate(dst))
        scale=float(np.median([np.median(depth[order.index(g)][depth[order.index(g)]>0]) for g in shared]))
        report.append({'frames':[min(g for g in win if g not in anchors),max(g for g in win if g not in anchors)],'overlap':len(shared),'scale':s,'median_residual_relative':res/max(scale,1e-9)})
        moved=lambda e:(lambda rc:np.concatenate([rc,(s*e[:3,3]-rc@t)[:,None]],1))(np.asarray(e,dtype=float)[:3,:3]@R.T)
        # The two batches still differ a little; hand over from one to the other across the shared frames instead of at one frame.
        timed=[g for g in shared if g not in anchors]
        for n,g in enumerate(timed):
            i,j,w=order.index(g),win.index(g),(n+1)/(len(timed)+1)
            ext[i]=blend_camera(np.asarray(ext[i],dtype=float),moved(pext[j]),w)
            both=(depth[i]>0)&(pdepth[j]>0);depth[i]=np.where(both,(1-w)*depth[i]+w*pdepth[j]*s,depth[i])
        # A photo is in every batch: keep the estimate of the batch most confident about it (the one whose frames see the same place).
        for g in anchors:
            if g in win and g in order:
                i,j=order.index(g),win.index(g)
                if float(np.mean(pconf[j]))>float(np.mean(conf[i])):
                    ext[i],depth[i],conf[i],k[i],rgb[i]=moved(pext[j]),pdepth[j]*s,pconf[j],pk[j],prgb[j]
        for j,g in enumerate(win):
            if g in order:continue
            ext.append(moved(pext[j]));depth.append(pdepth[j]*s)
            rgb.append(prgb[j]);conf.append(pconf[j]);k.append(pk[j]);order.append(g)
    seq=[g for g in order if g not in anchors]
    if seq!=sorted(seq):raise ValueError('Windows must run forward in time')
    at=np.argsort(order)
    return np.stack(rgb)[at],np.stack(depth)[at],np.stack(conf)[at],np.stack(ext)[at],np.stack(k)[at],report
