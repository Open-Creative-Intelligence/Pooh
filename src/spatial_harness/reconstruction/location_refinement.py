"""Register depth views using background image ties, holding out independent points for verification."""
from collections import defaultdict
import numpy as np
from .location_alignment import measure


def distinct(xy,uv):
    # SIFT can emit several orientations for one physical point.
    keep=[];left=set();right=set()
    for i,(a,b) in enumerate(zip(xy,uv)):
        u=tuple(np.rint(a/3).astype(int));v=tuple(np.rint(b/3).astype(int))
        if u not in left and v not in right:
            keep.append(i);left.add(u);right.add(v)
    return xy[keep],uv[keep]


def estimate(xy,uv,a,b):
    import cv2
    if len(xy)<20:
        return None
    da,ka=a
    db,kb=b
    rng=np.random.default_rng(6723)
    order=rng.permutation(len(xy))
    hold=order[:max(8,len(order)//3)]
    train=order[len(hold):]
    x,y=np.rint(xy).astype(int).T
    src=(np.column_stack([xy,np.ones(len(xy))])@np.linalg.inv(ka).T)*da[y,x,None]
    ok,rv,tv,inliers=cv2.solvePnPRansac(src[train],uv[train].astype(float),kb,None,
        iterationsCount=200,reprojectionError=3.5,confidence=.999,flags=cv2.SOLVEPNP_EPNP)
    if not ok or inliers is None or len(inliers)<9:
        return None
    fit=train[inliers.ravel()]
    rv,tv=cv2.solvePnPRefineLM(src[fit],uv[fit].astype(float),kb,None,rv,tv)
    rotation=cv2.Rodrigues(rv)[0]
    translation=tv.ravel()
    z=(src[fit]@rotation.T+translation)[:,2]
    x,y=np.rint(uv[fit]).astype(int).T
    scale=float(np.median(z/db[y,x]))
    if not .2<scale<5:
        return None
    rel=np.column_stack((rotation,translation))
    identity=np.eye(4)[:3]
    metrics=measure(xy[hold],uv[hold],(da,ka,identity),(db*scale,kb,rel))
    if metrics['points']<6 or metrics['fraction']<.5 or metrics['cells']<3:
        return None
    return rotation,translation,scale,metrics,hold


def register(matches,plan,depth,k,e):
    # Edges express camera j in camera i coordinates. A probe can attach only as a leaf.
    edges=[]
    for (i,j),(xy,uv) in matches.items():
        result=estimate(xy,uv,(depth[i],k[i]),(depth[j],k[j]))
        if result is None:
            continue
        rot,t,s,metric,hold=result
        edges.append((metric['points'],i,j,rot,t,s,metric))
    adj=defaultdict(set)
    for _,i,j,*_ in edges:
        if not plan['frames'][i]['probe'] and not plan['frames'][j]['probe']:
            adj[i].add(j);adj[j].add(i)
    if not adj:
        return [],{}
    # Prefer a component with many different shots; select its best connected real frame as the gauge.
    components=[]
    todo=set(adj)
    while todo:
        seen=set();stack=[min(todo)]
        while stack:
            i=stack.pop()
            if i in seen:continue
            seen.add(i);stack.extend(adj[i]-seen)
        todo-=seen;components.append(seen)
    group=max(components,key=lambda c:(len({plan['frames'][i]['shot'] for i in c}),len(c)))
    root=max(sorted(group),key=lambda i:len(adj[i]))
    scales={root:1.}
    log=[]
    for _ in range(len(plan['frames'])):
        candidates=[row for row in edges if (row[1] in scales)!=(row[2] in scales)
                    and not plan['frames'][row[1] if row[1] in scales else row[2]]['probe']]
        if not candidates:break
        _,i,j,rot,t,s,metric=max(candidates,key=lambda r:r[0])
        if j in scales:
            i,j=j,i
            rot=rot.T;t=-(rot@t)/s;s=1/s
        scale=scales[i]
        e[j]=np.column_stack((rot@e[i,:3,:3],rot@e[i,:3,3]+t*scale))
        scales[j]=s*scale
        log.append(dict(parent=i,frame=j,scale=scales[j],holdout=metric))
    for j,scale in scales.items():
        depth[j]*=scale
    return log,scales
