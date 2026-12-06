"""Frozen v2 reference selector and verbose description for explicit A/B comparisons.

This baseline is never selected for normal generation. Keep its algorithm fixed
so paired platform runs can distinguish the new reference/control pipeline.
"""
import math
import numpy as np
from PIL import Image
from spatial_harness.previs.body_facing import torso_front
from spatial_harness.agent.view_image_plan import ZH
from .view_image_sources import read, sampled, source_image, video_at, photo, sharpness

def choose(ws, project, bundle, manifest, video, match, scene, mode):
    frames = {f['index']:f for f in manifest.get('frames',[]) if f.get('image')}
    refs = []
    def append(s,purpose,reason,track=None):
        if s:
            refs.append(dict(s,purpose=purpose,reason=reason,track=track))
    def frame_source(f):
        if video and f.get('time_seconds') is not None:
            return video_at(video,f['time_seconds'])
        return dict(source_path=str((bundle/f['image']).relative_to(ws.root)),name=f['image'])
    base = match['closest'] if mode=='edit_original' else match['setting']
    if mode=='edit_original' and base:
        append(base,'base','closest source camera')
    tracks = read(bundle/'body/manifest.json').get('tracks',{})
    used = set()
    people=sorted((r for r in scene['visible'] if r.get('person') or r.get('track') in tracks),key=lambda r:-r['coverage_percent'])[:2]
    for person in people:
        tid=person.get('track')
        if (mode=='edit_original' and not base) or not tid or tid in used or tid not in tracks or len(used)>=2:
            continue
        data=read(ws.path(str((bundle/tracks[tid]).relative_to(ws.root))))
        candidates=[b for b in data.get('frames',[]) if b.get('status')=='estimated' and b.get('mask') and b.get('frame_index') in frames]
        ranked=[]
        for b in sampled(candidates,36):
            front=torso_front(b.get('points',{}))
            if front is None or b.get('torso_keypoints_in_mask',4)<4:
                continue
            f=frames[b['frame_index']]
            path=source_image(ws,str((bundle/f['image']).relative_to(ws.root)))
            mask=source_image(ws,str((bundle/b['mask']).relative_to(ws.root)))
            if not mask.is_file() or not path.is_file():
                continue
            with Image.open(mask) as m:
                bits=m.convert('L')
                area=float(np.mean(np.asarray(bits)>0))
                box=bits.getbbox()
                if not box:
                    continue
                norm=tuple(v/(bits.width if i%2==0 else bits.height) for i,v in enumerate(box))
            score=area*(1.1-float(front[2]))*math.log1p(sharpness(path))
            ranked.append((score,f,norm))
        if ranked:
            _,f,norm=max(ranked,key=lambda x:x[0])
            image=str((bundle/f['image']).relative_to(ws.root))
            identity=dict(source_path=image,name=f['image'],sample_index=f['index'],time_seconds=f.get('time_seconds'),
                          crop_fraction=norm)
            append(identity,'identity','SAM 3 area, SAM 3D Body facing and sharpness',tid)
            refs[-1]['person']=person['asset_label']
            used.add(tid)
    if mode=='new_view':
        append(base,'setting','smallest source viewing-direction angle')
    fallback=(not used or len(used)<len(people)) if mode=='new_view' else base is None
    if not refs or (mode=='new_view' and fallback and len(refs)<3):
        photos=[frame_source(f) | {'sample_image':str((bundle/f['image']).relative_to(ws.root))} for f in frames.values()]
        photos=photos or [photo(r) for r in project.get('references',[])]
        choices=sampled(photos,36)
        count=3-len(refs) if mode=='new_view' else 1
        for group in np.array_split(np.arange(len(choices)),count):
            ranked=[]
            for i in group:
                s=choices[i]
                if any(r['source_path']==s['source_path'] and r.get('time_seconds')==s.get('time_seconds') for r in refs):
                    continue
                p=source_image(ws,s.get('sample_image') or s['source_path'])
                if p.is_file():
                    ranked.append((sharpness(p),s))
            if ranked:
                append(max(ranked,key=lambda x:x[0])[1],'base' if mode=='edit_original' else 'appearance','sharpest in time bin')
    # The original snapshot caller assigned these after ordering its own refs.
    # A comparison starts from a newer scene record, so clear its panel indices.
    for obj in scene['visible']:
        obj.pop('identity_image',None);obj.pop('identity_panel',None)
        for number,ref in enumerate(refs,2):
            if ref.get('purpose')=='identity' and ref.get('person')==obj['asset_label']:
                obj['identity_image']=number
    return refs,fallback


def scene_text(info,zh=False):
    c=info['camera']
    ratio=c['height_body_ratio']
    h='unknown' if ratio is None else ('above head' if ratio>1.05 else 'eye level' if ratio>.86 else 'chest level' if ratio>.58 else 'waist level' if ratio>.38 else 'low')
    heights={'unknown':'未知','above head':'高过头顶','eye level':'齐眼高','chest level':'齐胸高','waist level':'齐腰高','low':'低机位'}
    rows=[f"相机 · 35 mm 等效焦距 {c['equivalent_focal_mm']} mm，{heights[h]}，俯仰 {c['pitch_deg']}°，{ZH[c['framing']]}" if zh else
          f"Camera: {c['equivalent_focal_mm']} mm full-frame equivalent (horizontal), {h}, pitch {c['pitch_deg']}°, {c['framing']} shot."]
    d=c['relative_to_source']
    if d:
        rows.append(f"相对原片：向右转 {d['yaw_right_deg']}°，升高 {d['height_change']} 场景单位，视野差 {d['fov_delta_deg']}°。" if zh else
                    f"Relative to source: yaw {d['yaw_right_deg']}° right, height change {d['height_change']} scene units, FOV difference {d['fov_delta_deg']}°.")
    rows.append('3D 实测，从近到远；边界框为左、上、右、下百分比。' if zh else 'Observed in the staged 3D view, near to far. Boxes are left, top, right, bottom percentages.')
    for o in info['visible']:
        x,y=o['horizontal'],o['vertical']
        fields=[o['asset_label'],(ZH[x]+ZH[y] if zh else x+' '+y),str(o['bbox_percent']),
                ('占画面 ' if zh else 'covers ')+str(o['coverage_percent'])+'%']
        if o['occluded_by']:
            fields.append(('被遮挡于 ' if zh else 'occluded by ')+', '.join(o['occluded_by']))
        if o.get('person'):
            fields.extend([ZH[o['facing']] if zh else o['facing'],ZH.get(o['action'],o['action']) if zh else o['action'],
                           ('视线 ' if zh else 'gaze ')+(ZH.get(o['gaze'],o['gaze']) if zh else o['gaze'])])
            evidence=o.get('pose_evidence')
            if evidence:
                fields.append(('原片姿态记录 ' if zh else 'Source pose record ')+str(evidence['source_index']))
                fields.append(('掩码支持 ' if zh else 'Mask-supported joints: ')+', '.join(evidence['mask_supported']))
                fields.append(('推断关节 ' if zh else 'Inferred joints: ')+', '.join(evidence['inferred']))
            if o.get('identity_image'):
                fields.append(('认人图 ' if zh else 'identity image ')+str(o['identity_image']))
        fields.extend(o['relations'])
        rows.append(' · '.join(fields))
    if info['lighting_observation']:
        rows.append(('原片光线证据：' if zh else 'Source lighting evidence: ')+str(info['lighting_observation']))
    rows.append('原片提供外观观测。遮挡后方和原片未拍到的外观需要推断。' if zh else info['observed']+' '+info['inferred'])
    return '\n'.join(rows)
