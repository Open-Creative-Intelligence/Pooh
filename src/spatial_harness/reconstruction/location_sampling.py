"""Allocate one joint geometry batch to original shots and a small cross-location probe."""
from bisect import bisect_left
from collections import Counter, defaultdict
import math

import numpy as np
from PIL import Image

from .frame_timeline import MAX_FRAMES, spread
from .video_scene_grouping import frame_feature, distance


def request_for(doc, ids, folder, compare=True):
    shots = doc['shots']
    if not isinstance(ids, list) or not ids or any(type(i) is not int or not 1 <= i <= len(shots) for i in ids):
        raise ValueError('请选择有效镜头')
    selected = [shots[i-1] for i in sorted(set(ids))]
    counts = Counter(s['group'] for s in selected)
    group = counts.most_common(1)[0][0]
    representatives = defaultdict(list)
    for scene in doc.get('scenes', []):
        representatives[scene['group']].extend(scene['representatives'])
    for s in shots:
        if s['group'] not in representatives:
            representatives[s['group']] = [t['id'] for t in shots if t['group'] == s['group']]
    features = {}
    def feature(i):
        if i not in features:
            features[i] = frame_feature(folder / shots[i-1]['thumb'])
        return features[i]
    anchors = [feature(i) for i in spread([s['id'] for s in selected if s['group']==group], 16)]
    def similarity(i):
        return min(distance(feature(i), a) for a in anchors)
    options = []
    if compare:
        for other, reps in representatives.items():
            if other in counts:
                continue
            ranked = sorted((similarity(i), i) for i in spread(sorted(set(reps)), 16))
            options.append((float(np.mean([d for d, i in ranked[:3]])), other, ranked))
    probe = []
    if options:
        score, other, ranked = min(options)
        probe = [shots[i-1] for _, i in ranked[:3]]
    reviewed = {(s['id'],s['group']) for s in doc.get('scenes',[]) if s.get('review')}
    rows = []
    for shot in selected + probe:
        motion = (shot.get('review') or {}).get('movement', 'unknown')
        sample_names = shot.get('samples') or []
        delta = None
        if len(sample_names) >= 3:
            frames = []
            for name in sample_names[1:3]:
                with Image.open(folder/name) as im:
                    frames.append(np.asarray(im.convert('L').resize((32,24)), dtype=float))
            delta = round(float(np.abs(frames[0]-frames[1]).mean()/255), 4)
        moving = motion in ('pan','zoom/dolly','follow','handheld') or (motion == 'unknown' and (delta or 0) > .08)
        duration = shot['end']-shot['start']
        wanted = min(6, 2+math.floor(duration/2)) if moving else 1+int(duration >= 4)
        in_probe = shot['group'] not in counts
        context = (shot['group']==group and (bool((shot.get('scene_id'),group) in reviewed or shot.get('scene_review') or shot.get('review') or shot.get('manual_group'))
                   or similarity(shot['id']) <= .23))
        rows.append(dict(id=shot['id'], group=shot['group'], scene=shot.get('scene_id'), start=shot['start'],
                         end=shot['end'], motion=motion, thumbnail_change=delta, requested=1 if in_probe else wanted,
                         probe=in_probe, context=context))
    return dict(group=group, shots=rows, compare=compare,
                candidate=dict(group=other, distance=score) if options else None)


def sample(request, pts, config):
    cap = min(MAX_FRAMES, int(config.get('video_frames') or MAX_FRAMES))
    if cap < 2:
        raise ValueError('GPU 配置至少需要两帧')
    origin = pts[0]
    rows = []
    for shot in request['shots']:
        start = bisect_left(pts, origin+shot['start']-1e-7)
        stop = bisect_left(pts, origin+shot['end']-1e-7)
        rows.append(dict(shot, first=start, stop=stop, count=0))
    main = [r for r in rows if not r['probe'] and r['stop']>r['first']]
    probes = [r for r in rows if r['probe'] and r['stop']>r['first']]
    reserve = min(len(probes), max(0, cap-min(2,len(main))), max(0,cap//6))
    for r in spread(probes,reserve) if reserve else []:
        r['count']=1
    left = cap-reserve
    for level in range(1, 1+max((r['requested'] for r in main),default=0)):
        eligible = [r for r in main if min(r['requested'], r['stop']-r['first'])>=level]
        for r in spread(eligible,left) if left else []:
            r['count'] += 1
        left -= min(left,len(eligible))
    frames = []
    for r in rows:
        for j in range(r['count']):
            index=r['first']+int((j+.5)*(r['stop']-r['first'])/r['count'])
            frames.append(dict(shot=r['id'],source_frame_index=index,pts_seconds=pts[index],
                               time_seconds=round(pts[index]-origin,6), probe=r['probe']))
    return dict(request, limit=cap, shots=rows, frames=sorted(frames,key=lambda f:f['source_frame_index']))
