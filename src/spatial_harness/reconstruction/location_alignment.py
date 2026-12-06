"""Independent image correspondences checked against both predicted cameras and depths."""
from collections import defaultdict
import numpy as np

MIN_POINTS = 8
MIN_CELLS = 3
MAX_PIXELS = 6.0
MAX_DEPTH_ERROR = .12


def classify(edge, context):
    if edge and edge['points'] >= MIN_POINTS and edge['cells'] >= MIN_CELLS and edge['fraction'] >= .35:
        return 'located'
    return 'unlocated' if context else 'suspect'


def features(rgb, valid):
    import cv2
    h,w = valid.shape
    mask = valid.astype('uint8')*255
    # Suppress broadcaster marks, subtitles, black borders and the central face of a close-up.
    mask[:int(.17*h)] = 0
    mask[int(.80*h):] = 0
    mask[:, :int(.04*w)] = mask[:, int(.96*w):] = 0
    mask[int(.23*h):int(.73*h),int(.39*w):int(.61*w)] = 0
    detector = cv2.SIFT_create(nfeatures=1600, contrastThreshold=.025)
    keys, desc = detector.detectAndCompute(cv2.cvtColor(rgb,cv2.COLOR_RGB2GRAY),mask)
    return np.array([k.pt for k in keys],np.float32).reshape(-1,2), desc


def match(a,b):
    import cv2
    if a[1] is None or b[1] is None or min(len(a[1]),len(b[1]))<2:
        return None
    matcher=cv2.BFMatcher()
    def ratios(left,right):
        return {(m.queryIdx,m.trainIdx) for m,n in matcher.knnMatch(left,right,k=2) if m.distance < .73*n.distance}
    pairs=ratios(a[1],b[1]) & {(j,i) for i,j in ratios(b[1],a[1])}
    if len(pairs)<4:
        return None
    i,j=np.array(sorted(pairs)).T
    from .location_refinement import distinct
    return distinct(a[0][i], b[0][j])


def transfer(xy, depth, k, e, target_depth, target_k, target_e, target_xy):
    x,y=np.rint(xy).astype(int).T
    z=depth[y,x]
    local=(np.column_stack((xy,np.ones(len(xy)))) @ np.linalg.inv(k).T)*z[:,None]
    world=(local-e[:3,3])@e[:3,:3]
    dest=world@target_e[:3,:3].T+target_e[:3,3]
    image=dest@target_k.T
    with np.errstate(divide='ignore',invalid='ignore'):
        delta=np.linalg.norm(image[:,:2]/image[:,2:]-target_xy,axis=1)
        x,y=np.rint(target_xy).astype(int).T
        relative=np.abs(dest[:,2]-target_depth[y,x])/np.maximum(target_depth[y,x],1e-8)
    return np.where(dest[:,2]>0,delta,np.inf),relative


def measure(xy, uv, a,b):
    p,z=transfer(xy,*a,b[0],b[1],b[2],uv)
    q,v=transfer(uv,*b,a[0],a[1],a[2],xy)
    error=np.maximum(p,q)
    depth=np.maximum(z,v)
    ok=(error<=MAX_PIXELS)&(depth<=MAX_DEPTH_ERROR)
    h,w=a[0].shape
    def cells(points):
        return len(set(map(tuple,(points[ok]*[4/w,4/h]).astype(int))))
    return dict(matches=len(xy),points=int(ok.sum()),cells=min(cells(xy),cells(uv)),
                fraction=round(float(ok.mean()),4),
                median_pixels=round(float(np.median(error[ok])),3) if ok.any() else None,
                median_relative_depth=round(float(np.median(depth[ok])),4) if ok.any() else None)


def decide(plan, edges):
    frames=plan['frames']
    links=defaultdict(set)
    for e in edges:
        a,b=e['a'],e['b']
        if not frames[a]['probe'] and not frames[b]['probe'] and classify(e,False)=='located':
            links[a].add(b)
            links[b].add(a)
    remaining=set(links)
    components=[]
    while remaining:
        component=set()
        queue=[min(remaining)]
        while queue:
            i=queue.pop()
            if i not in component:
                component.add(i)
                queue.extend(links[i]-component)
        components.append(component)
        remaining-=component
    anchor=max(components,key=lambda c:(len({frames[i]['shot'] for i in c}),len(c),-min(c)),default=set())
    by_shot=defaultdict(list)
    best={}
    passing_probes=set()
    target_support=set()
    for e in edges:
        for i,j in ((e['a'],e['b']),(e['b'],e['a'])):
            if j not in anchor:
                continue
            sid=frames[i]['shot']
            if sid not in best or (classify(e,False)=='located',e['points']) > (classify(best[sid],False)=='located',best[sid]['points']):
                best[sid]=dict(e,peer=frames[j]['shot'])
            if classify(e,False)=='located' and frames[i]['probe']:
                passing_probes.add(sid)
                target_support.add(frames[j]['shot'])
    for i in sorted(anchor):
        by_shot[frames[i]['shot']].append(i)
    rows=[]
    for shot in plan['shots']:
        sid=shot['id']
        if shot['probe']:
            continue
        located=by_shot[sid]
        state='located' if located else classify(None,shot['context'] or not shot['count'])
        rows.append(dict(shot,status=state,frames=located,best=best.get(sid),
                         reason='shared_geometry' if located else 'frame_budget' if not shot['count'] else
                         'scene_context_only' if shot['context'] else 'weak_context_and_no_overlap'))
    proposal=None
    if plan['candidate']:
        proposal=dict(**plan['candidate'],probe_shots=sorted(passing_probes),target_shots=sorted(target_support),
                      suggested=len(passing_probes)>=2 and len(target_support)>=2,decision='pending')
    return rows,proposal


def evaluate(plan,rgb,depth,conf,k,e):
    import cv2
    from .geometry import valid_depth
    cv2.setNumThreads(2)
    features_by_frame=[features(im,valid_depth(d,c)) for im,d,c in zip(rgb,depth,conf)]
    small=np.array([cv2.resize(im,(12,9)).astype(float).ravel()/255 for im in rgb])
    pairs=set()
    for i,f in enumerate(plan['frames']):
        ranked=sorted((float(np.abs(small[i]-s).mean()),j) for j,s in enumerate(small)
                      if plan['frames'][j]['shot']!=f['shot'] and not plan['frames'][j]['probe'])
        for _,j in ranked[:len(ranked) if f['probe'] else 14]:
            pairs.add(tuple(sorted((i,j))))
    matched={}
    for i,j in sorted(pairs):
        pair=match(features_by_frame[i],features_by_frame[j])
        if pair is not None and len(pair[0])>=4:
            matched[i,j]=pair
    from .location_refinement import register
    refinements,scales=register(matched,plan,depth,k,e)
    tree={tuple(sorted((row['parent'],row['frame']))) for row in refinements}
    edges=[]
    control=[]
    for (i,j),matches in matched.items():
        if (i,j) in tree:
            order=np.random.default_rng(6723).permutation(len(matches[0]))
            hold=order[:max(8,len(order)//3)]
            matches=tuple(v[hold] for v in matches)
        if len(matches[0]):
            metrics=measure(*matches,(depth[i],k[i],e[i]),(depth[j],k[j],e[j]))
            edges.append(dict(a=i,b=j,**metrics))
            # Negative control keeps each camera, depth and feature distribution but breaks point identity.
            xy,uv=matches
            mismatch=measure(xy,np.roll(uv,len(uv)//2,axis=0),(depth[i],k[i],e[i]),(depth[j],k[j],e[j]))
            control.append({key:mismatch[key] for key in ('points','cells','fraction')})
    rows,proposal=decide(plan,edges)
    return dict(shots=rows, candidate=proposal, pairs_tested=len(pairs),edges=edges,permuted_controls=control,
                pose_refinements=refinements,depth_scales=scales,
                thresholds=dict(min_points=MIN_POINTS,min_cells=MIN_CELLS,max_pixels=MAX_PIXELS,
                                max_relative_depth=MAX_DEPTH_ERROR,min_fraction=.35),
                confidence_basis='Depth-confidence masked image matches passing bidirectional camera reprojection; no native pose confidence.')
