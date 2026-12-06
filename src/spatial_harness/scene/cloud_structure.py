"""Deterministic source-frame plane hypotheses; never infer gravity from axis labels."""
import numpy as np


def measure(points, seed=17, max_planes=6):
    p=np.asarray(points,dtype=float)
    p=p[np.isfinite(p).all(axis=1)]
    if len(p)<100:raise ValueError('At least 100 finite source points required')
    rng=np.random.default_rng(seed)
    if len(p)>12000:p=p[rng.choice(len(p),12000,replace=False)]
    lo,hi=np.percentile(p,[2,98],axis=0)
    diagonal=float(np.linalg.norm(hi-lo));tol=max(diagonal*.002,1e-6)
    remaining=p.copy();planes=[]
    for _ in range(max_planes):
        if len(remaining)<100:break
        best=None;best_count=0
        for trial in range(180):
            a,b,c=remaining[rng.choice(len(remaining),3,replace=False)]
            n=np.cross(b-a,c-a);length=np.linalg.norm(n)
            if length<1e-10:continue
            n/=length;mask=np.abs(np.einsum("ij,j->i",remaining,n)-np.dot(n,a))<tol
            if mask.sum()>best_count:best=mask;best_count=int(mask.sum())
        if best_count<max(100,len(p)*.025):break
        sample=remaining[best];center=np.median(sample,axis=0)
        _,_,vh=np.linalg.svd(sample-center,full_matrices=False);n=vh[-1]
        if n[np.argmax(np.abs(n))]<0:n=-n
        offset=float(np.dot(n,center));mask=np.abs(np.einsum("ij,j->i",remaining,n)-offset)<tol;sample=remaining[mask]
        if len(sample)<100:break
        center=sample.mean(axis=0);u=vh[0];v=np.cross(n,u);local=np.einsum("ij,kj->ik",sample-center,np.stack([u,v]))
        planes.append({'id':f'plane_{len(planes)}','normal':n.tolist(),'offset':float(np.dot(n,center)),'center':center.tolist(),'basis_u':u.tolist(),'basis_v':v.tolist(),'uv_percentile_2_98':np.percentile(local,[2,98],axis=0).tolist(),'inliers':len(sample),'median_residual':float(np.median(np.abs(np.einsum("ij,j->i",sample,n)-np.dot(n,center)))),'semantic':'unassigned: confirm floor/wall/roof using calibrated photos'})
        remaining=remaining[~mask]
    return {'coordinate_frame':'original source world; gravity and metric scale unknown','sample_count':len(p),'distance_tolerance':tol,'robust_bounds':[lo.tolist(),hi.tolist()],'planes':planes,'limitations':'Plane hypotheses only; density biased and may mix surfaces. Do not assume world Z is gravity, axes are hall directions, or bounding box equals building dimensions. Curved roof needs measured cross sections after identifying hall basis.'}
