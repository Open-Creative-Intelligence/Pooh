"""Build continuous scenes before clustering recurring locations."""
from dataclasses import dataclass
import os
from pathlib import Path

import numpy as np
from PIL import Image


@dataclass
class Feature:
    hue: np.ndarray
    layout: np.ndarray
    luminance: float
    warmth: float
    outdoor: float
    semantic: np.ndarray | None = None


class SqueezeFeatures:
    """Optional Apache-2.0 ONNX Model Zoo SqueezeNet 1.1 on OpenCV CPU."""
    def __init__(self, path):
        import cv2
        self.net = cv2.dnn.readNetFromONNX(str(path))

    def __call__(self, frame):
        self.net.setInput(frame.transpose(2,0,1)[None])
        # OpenCV CPU backend and the globally pooled ImageNet responses.
        return unit(self.net.forward().reshape(-1))


def unit(array):
    return array / max(float(np.linalg.norm(array)),1e-8)


def provider():
    path = Path(os.environ.get('POOH_VIDEO_SCENE_MODEL') or
                Path.home()/'.cache/pooh/scene-features/squeezenet1.1-7.onnx').expanduser()
    if path.is_file():
        try:
            return SqueezeFeatures(path)
        except (ImportError, RuntimeError, OSError, ValueError):
            pass
        except Exception as error:
            if type(error).__module__.split('.')[0] != 'cv2':
                raise
    return None


def frame_feature(path, embed=None):
    with Image.open(path) as source:
        # Center crop to remove most graphics at the edges, regardless of aspect.
        rgb = source.convert('RGB')
        w,h = rgb.size
        rgb = rgb.crop((round(.07*w),round(.09*h),round(.93*w),round(.88*h)))
        small = np.asarray(rgb.resize((32,24),Image.Resampling.BILINEAR),np.float32)/255
        semantic = None
        if embed:
            model_input = np.asarray(rgb.resize((224,224),Image.Resampling.BILINEAR),np.float32)/255
            model_input -= np.array([.485,.456,.406],np.float32)
            model_input /= np.array([.229,.224,.225],np.float32)
            semantic = embed(model_input)
    light = small.mean(axis=2)
    layout = np.clip((light-light.mean())/max(float(light.std()),.06),-3,3)
    chroma = small/np.maximum(.12,small.sum(axis=2,keepdims=True))
    hue = np.array([np.histogram(chroma[:,:,i], bins=8, range=(0,1))[0] for i in range(3)])/light.size
    r,g,b = small[:12].transpose(2,0,1)
    sky = (b>1.12*r) & (b>g+.035) & (b>.42)
    return Feature(hue,layout,float(light.mean()),float((small[:,:,0]-small[:,:,2]).mean()),
                   float(sky.mean()),semantic)


def shot_feature(paths, embed=None):
    frames=[frame_feature(path,embed) for path in paths]
    def mean(key):
        return np.mean([getattr(f,key) for f in frames],axis=0)
    return Feature(mean('hue'),mean('layout'),float(mean('luminance')),float(mean('warmth')),
                   float(mean('outdoor')),unit(mean('semantic')) if embed else None)


def distance(a,b):
    colors = float(np.abs(a.hue-b.hue).sum()/6)
    layout = min(1.,float(np.abs(a.layout-b.layout).mean()/1.8))
    if a.semantic is None or b.semantic is None:
        return .65*colors+.35*layout
    return .30*colors+.19*layout+.51*max(0.,1-float(a.semantic@b.semantic))


def boundaries(shots, features):
    """Score persistent changes in adjoining contexts, suppress reverse shots."""
    result=[(0,[{'kind':'start','score':0.}])]
    for i in range(1,len(shots)):
        current,prev=features[i],features[i-1]
        evidence=[]
        trans=shots[i].get('transition',{}).get('kind')
        if trans=='fade_through_black':
            evidence.append(dict(kind=trans,score=5.))
        elif trans=='cross_dissolve':
            evidence.append(dict(kind=trans,score=2.7))
        old=features[max(0,i-4):i]
        upcoming=features[i:min(i+3,len(features))]
        novelty=float(np.median([min(distance(b,a) for a in old) for b in upcoming]))
        if novelty>(.23 if current.semantic is not None else .34):
            evidence.append(dict(kind='new_view_context',score=2.2))
        if abs(current.warmth-prev.warmth)>.13 or abs(current.luminance-prev.luminance)>.18:
            evidence.append(dict(kind='lighting_change',score=1.2))
        adjacent=distance(current,prev)
        leaving_establishing=(not trans and prev.outdoor>.42 and current.outdoor<.13 and
                              float(np.median([f.outdoor for f in upcoming]))<.15 and adjacent>.19)
        if leaving_establishing and novelty>.15:
            evidence.append(dict(kind='establishing_view',score=3.8))
        elif max(current.outdoor,prev.outdoor)>.16 and abs(current.outdoor-prev.outdoor)>.17 and novelty>.28:
            evidence.append(dict(kind='establishing_view',score=1.9))
        palette=float(np.abs(current.hue-prev.hue).sum()/6)
        consistent_light=abs(current.luminance-float(np.median([f.luminance for f in old])))>.19
        held_light=(shots[i]['end']-shots[i]['start']>=2 or
                    abs(float(np.median([f.luminance for f in upcoming]))-
                        float(np.median([f.luminance for f in old])))>.19)
        time_change=palette<.19 and consistent_light and held_light and abs(current.luminance-prev.luminance)>.19
        if time_change:
            evidence.append(dict(kind='lighting_change',score=3.8))
        reverse_pair=min(distance(features[i-2],current) if i>=2 else 1.,
                         distance(prev,features[i+1]) if i+1<len(features) else 1.)
        reverse=reverse_pair<.19 and (reverse_pair<.10 or reverse_pair<.80*adjacent)
        if reverse and trans!='fade_through_black' and not leaving_establishing and not time_change:
            continue
        if sum(item['score'] for item in evidence)>=3.7:
            result.append((i,evidence))
    return result


def representative_indices(start, end, count=6):
    return [int(i) for i in np.linspace(start,end-1,min(count,end-start)).round()]


def cluster_locations(representatives):
    """Agglomerate with complete linkage so one incidental match cannot chain many sets."""
    def scene_distance(a,b):
        pairs=np.array([[distance(x,y) for y in b] for x in a])
        agreement=np.r_[pairs.min(axis=0),pairs.min(axis=1)]
        return float(np.quantile(agreement,.62))
    threshold=.12 if representatives and representatives[0][0].semantic is not None else .255
    n=len(representatives)
    scores={(a,b):scene_distance(representatives[a],representatives[b])
            for a in range(n) for b in range(a+1,n)}
    clusters=[[index] for index in range(n)]
    while len(clusters)>1:
        best=None
        for i,a in enumerate(clusters):
            for j in range(i+1,len(clusters)):
                value=max(scores[min(x,y),max(x,y)] for x in a for y in clusters[j])
                if value<threshold and (best is None or value<best[0]):
                    best=(value,i,j)
        if best is None:
            break
        _,i,j=best
        clusters[i].extend(clusters.pop(j))
    locations={}
    for i,cluster in enumerate(sorted(clusters,key=min),1):
        for scene in cluster:
            locations[scene]=f'l{i}'
    return locations


def assign(shots, features):
    starts=boundaries(shots,features)
    ends=[i for i,_ in starts[1:]]+[len(shots)]
    reps=[representative_indices(i,j) for (i,_),j in zip(starts,ends)]
    groups=cluster_locations([[features[i] for i in indices] for indices in reps])
    scenes=[]
    for number,((first,evidence),stop,indices) in enumerate(zip(starts,ends,reps)):
        part=shots[first:stop]
        uid=f's{part[0]["id"]}'
        group=groups[number]
        scenes.append(dict(id=uid,group=group,start=part[0]['start'],end=part[-1]['end'],
                           first_shot=part[0]['id'],last_shot=part[-1]['id'],
                           evidence=evidence,representatives=[shots[i]['id'] for i in indices]))
        for j,shot in enumerate(part):
            jump='possible' if shot.get('transition') or (first and not j) else ''
            shot.update(scene_id=uid,group=group,local_group=group,jump=jump,local_jump=jump)
            if shot.get('transition'):
                shot['transition_hint']='possible_scene_or_time_change'
    return scenes,len(set(groups.values()))
