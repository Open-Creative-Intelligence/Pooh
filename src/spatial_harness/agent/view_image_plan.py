"""Bilingual review and precise ordered native-image inputs for a frozen view."""
import hashlib
import json

from . import director_runtime

KEYFRAME_RULES = """This is a video animation keyframe, NOT an edit of the source photograph. Render the current animation time from the frozen target camera even when it matches a source camera. Current-frame layout controls alone determine positions, scale, action, facing, silhouettes and occlusion. The source artwork is STYLE ONLY: brushwork, palette and rendering technique; never copy its composition, subject locations or poses. Established looks and named design cards preserve object appearance, not the placement or action in their source frames. Never preserve a source figure's old position when it conflicts with the current layout. An empty geometric edit list does not mean nothing moves: render the whole current frame. Source-colour projections, if present, are appearance hints only and cannot restore old subject locations. Describe the current-frame layout in the review; do not instruct preservation of the source photograph's composition."""

EDIT = "Edit image 1. Modify only the numbered regions according to the change list. Follow image 2 for size, placement and occlusion. Outside the marks preserve image 1's faces, clothes, background, lighting and framing. Add nothing outside the list. Do not reproduce outlines or numbers."
NEW = "Follow image 1 for framing, perspective, placement and occlusion. Match identity, clothing, set materials and light to each designated source. Complete newly visible areas consistently. Keep the target camera rather than returning to any reference camera."
PURPOSE = {
    'design-card':'Established object design — preserve shape, colour, material, proportions and number of parts.',
    'established-look':'Established appearance projection — preserve the design of covered surfaces; blank pixels are unknown.',
    'render':'White-model render — layout only.',
    'source-colour':'Source-colour projection — colours and materials; blank areas to be completed.',
    'colour-ids':'Colour-ID map — who is where (see cast).',
    'depth':'Depth map — near is white, far is black.',
    'alignment-mask':'Alignment contours — preserve these exact silhouettes; never draw the lines in the output.',
    'skeleton':'Skeleton map — body poses.',
    'before':'Previous white-model render — previous layout only.',
    'annotation':'Edit contours — only the marked changes; never reproduce outlines or numbers.',
    'base':'Edit base — modify only requested changes; preserve everything else.',
    'identity':'Identity — face and clothing only; ignore camera, background and pose.',
    'expression':'Expression and action details — current source-time face, mouth, eyes and hands; ignore camera and whole-body placement.',
    'prop':'Prop — appearance of the named object only.',
    'setting':'Setting — set appearance, materials and lighting only.',
    'style':'Style — brushwork and palette only.',
    'lighting':'Lighting — illumination only; ignore layout and identities.',
    'consistency':'Consistency — appearance from a user-adopted generation; ignore its camera and layout.',
    'appearance':'Appearance — colours, materials and lighting only; ignore layout.'}

ZH={'added':'新增','deleted':'删除','moved':'移动','deformed':'变形','left':'左','right':'右','up':'上','down':'下','toward camera':'靠近镜头','away from camera':'远离镜头',
    'upper':'上','middle':'中','lower':'下','center':'中','wide':'全景','full':'全身景','medium':'中景','close':'近景','unknown':'未知',
    'facing camera':'面对镜头','back to camera':'背对镜头','side-on':'侧身','stand':'站立','walk':'行走','sit':'坐','run':'跑','raise hand':'举手'}


def canonical(value):
    return json.dumps(value,sort_keys=True,ensure_ascii=False,separators=(',',':'),allow_nan=False).encode()


def digest(value):
    return hashlib.sha256(canonical(value)).hexdigest()


def change_text(c,zh=False):
    key=c['kind']
    text=f"{c['number']}. {ZH[key] if zh else key} · {c['asset_label']}"
    if key=='moved':
        direction=c['direction']
        distance=c.get('distance_m',c['distance'])
        unit='m' if 'distance_m' in c else ('场景单位' if zh else 'scene units')
        text+=f" · {ZH[direction] if zh else direction} {distance} {unit}"
    return text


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
    rows.append('3D 实测人物与物体对照。' if zh else 'Cast and objects observed in the staged view.')
    for o in info['visible']:
        fields=[o.get('colour',''),o['asset_label']]
        if o.get('person') or o.get('animal'):
            fields.extend([ZH.get(o.get('facing'),o.get('facing','unknown')) if zh else o.get('facing','unknown'),
                           ZH.get(o.get('action'),o.get('action','unknown')) if zh else o.get('action','unknown')])
        if o.get('identity_image'):
            fields.append(('参考图 ' if zh else 'reference image ')+str(o['identity_image']))
        rows.append(' · '.join(filter(None,fields)))
    if info['lighting_observation']:
        rows.append(('原片光线证据：' if zh else 'Source lighting evidence: ')+str(info['lighting_observation']))
    rows.append('原片提供外观观测。遮挡后方和原片未拍到的外观需要推断。' if zh else info['observed']+' '+info['inferred'])
    return '\n'.join(rows)


def ordered(mode,refs,controls=None):
    controls=['render'] if controls is None else controls
    items=[dict(path=k+'.png',purpose=k,reason='same frozen target camera and pixel grid') for k in controls]
    if mode=='edit_original':
        items=[refs[0],*items,dict(path='before.png',purpose='before'),dict(path='annotated.png',purpose='annotation'),*refs[1:]]
    else:
        items+=refs
    return [dict(path=r['path'],role=r['purpose'],purpose=PURPOSE[r['purpose']]+(' · '+r['person'] if r.get('person') else '')+
                 (' · '+r['note'] if r.get('note') else ''),
                 **{k:r[k] for k in ('name','reason','person','object_id','crop_fraction','time_seconds','accepted') if k in r},
                 **({'source':r['name']} if 'name' in r else {'source':'frozen 3D scene'})) for r in items]


REVIEW_RULES = """Review a still-image generation plan. Use the supplied ordered images and measured facts. No tools. If plan.workflow is keyframe, the source artwork is style only; current animation layout controls all placement and action even at an identical camera. Never preserve source positions or treat an empty changes list as an unchanged original.
Return just JSON with zh and en, each a natural-language review in that language. Explain which source frame was chosen and why,
each numbered edit, exactly what to preserve, and specific uncertainties. Keep each language under 180 words. Do not repeat bounding boxes or numerical coverage tables. Explain the layout strength and its meaning, any dropped references and blank control regions. For moderate and loose, only overall camera, placement, size, facing, rough pose and occlusion are binding; source face/hand/clothing detail overrides layout placeholders. Do not request exact silhouettes or use the phrases strict or precise silhouettes in those modes. Reference sheets have labelled panels with separate roles; identify both image and panel. Incorporate the user's revision as direction for the image.
Do not invent changes, identities, measurements or source observations. State conflicts or missing evidence explicitly."""


async def review(bridge,folder,plan,note):
    result=await director_runtime.run(bridge,folder,{},lambda *_:None,instructions=REVIEW_RULES,
        text=json.dumps({'plan':plan,'user_direction':note},ensure_ascii=False),
        sources=[folder/r['path'] for r in plan['images']])
    reply=result['reply'].strip()
    try:
        data=json.loads(reply[reply.index('{'):reply.rindex('}')+1])
        if not all(isinstance(data[k],str) and 0<len(data[k].strip())<=12000 for k in ('en','zh')):
            raise ValueError()
    except (KeyError,TypeError,ValueError):
        raise ValueError('Codex 未返回完整的中英文方案，请重新准备') from None
    return {k:data[k] for k in ('en','zh')},result['usage']


def instruction(plan):
    if plan.get('workflow')=='keyframe' and not plan.get('quick_edit'):
        return KEYFRAME_RULES+'\n'+instruction({k:v for k,v in plan.items() if k!='workflow'})
    if plan.get('quick_edit'):
        from spatial_harness.app.view_image_edit import instruction as edit_instruction
        return edit_instruction(plan)
    if plan.get('comparison_method')=='legacy-v2':
        return '\n'.join([NEW,'Attached images in order:',
            *[f"{i}. {r['purpose']}" for i,r in enumerate(plan['images'],1)],
            'Change list:',*plan.get('changes',[]),'Confirmed direction:',plan.get('review',{}).get('en') or plan.get('initial_direction',''),
            '3D scene information:',plan.get('scene_info','')])
    strength=plan.get('layout_strength','strict')
    c=plan.get('camera',{})
    w,h=c.get('width',1024),c.get('height',1024)
    from math import gcd
    divisor=gcd(w,h)
    ratio=c.get('height_body_ratio')
    height='unknown height' if ratio is None else ('above head' if ratio>1.05 else 'eye level' if ratio>.86 else 'chest level' if ratio>.58 else 'waist level' if ratio>.38 else 'low height')
    numbers={r.get('role'):i for i,r in enumerate(plan['images'],1)}
    panels={}
    for i,image in enumerate(plan['images'],1):
        for panel in image.get('panels',[]):
            numbers.setdefault(panel['role'],i)
            panels[panel['role']]=panel['panel']
    look=f"style of image {numbers['style']}"+(' panel '+panels['style'] if panels.get('style') else '') if 'style' in numbers else 'photographic film still matching the source film'
    parts=[f"Target frame: {w//divisor}:{h//divisor} {w}x{h}, {c.get('framing','unknown')} shot, {c.get('equivalent_focal_mm','unknown')} mm full-frame equivalent, camera at {height}, pitch {c.get('pitch_deg','unknown')}°.",
           f"Look: {look}. Natural lens behaviour for this focal length.",
           'Layout strength: '+strength+'. '+plan.get('layout_meaning',{}).get('en',''), '', 'Images in order:']
    for i,image in enumerate(plan['images'],1):
        parts.append(f"{i}. {image['purpose']}")
        for panel in image.get('panels',[]):
            parts.append(f"   Panel {panel['panel']}: {panel['purpose']}")
    if 'colour-ids' in numbers:
        parts += ['',f"Cast (colour on image {numbers['colour-ids']}"+(' panel '+panels['colour-ids'] if panels.get('colour-ids') else '')+' → who → identity image):']
        for obj in plan.get('cast',[]):
            if obj.get('colour') and (obj.get('person') or obj.get('animal')):
                ref=(f"image {obj['identity_image']}"+(' panel '+obj['identity_panel'] if obj.get('identity_panel') else '')) if obj.get('identity_image') else 'identity reference unavailable'
                expression=(f"image {obj['expression_image']}"+(' panel '+obj['expression_panel'] if obj.get('expression_panel') else '')) if obj.get('expression_image') else 'current-time detail reference unavailable'
                box=obj.get('bbox_percent',[0,0,100,100]);size='large' if box[3]-box[1]>65 else 'medium' if box[3]-box[1]>30 else 'small'
                place=f"{obj.get('horizontal','center')} third, {obj.get('vertical','middle')} region, {size} in frame"
                parts.append(f"- {obj['colour']} → {obj['asset_label']} → {ref}; {place}; {obj.get('facing','unknown facing')}; rough action: {obj.get('action','unknown action')}; face and clothing: {ref}; expression and hands: {expression}")
        props=[f"{o['colour']} → {o['asset_label']} → "+(f"image {o['identity_image']}"+(' panel '+o['identity_panel'] if o.get('identity_panel') else '') if o.get('identity_image') else 'reference unavailable')
               for o in plan.get('cast',[]) if o.get('colour') and not (o.get('person') or o.get('animal'))]
        if props:
            parts.append('Props: '+'; '.join(props))
    if not plan.get('camera') and plan.get('scene_info'):
        parts.append(plan['scene_info'].splitlines()[0])
    for number,image in enumerate(plan['images'],1):
        for item in [image]+image.get('panels',[]):
            if item.get('role')=='design-card':
                suffix=(' panel '+item['panel']) if item.get('panel') else ''
                parts.append(f"{item.get('person',item.get('name','Object'))} 必须与外观卡 {number}{suffix} 一致。 Match this design in shape, colour, material, proportions and number of parts ONLY for this named object. Keep its layout placement, scale and action; do not transfer this design to any other object or alter other objects.")
    parts += ['', 'Direction from the director:', plan.get('review',{}).get('en') or plan.get('initial_direction','')]
    if plan['mode']=='edit_original':
        parts += [f"Edit image {numbers.get('base',1)}. Modify only the requested changes. Keep everything outside them."]
        if numbers.get('annotation'):
            parts.append(f"Use the marked contours on image {numbers['annotation']} to locate edits; do not reproduce outlines or numbers.")
        parts += plan.get('changes',[])
    if plan.get('target_edit_base'):
        base=numbers[plan['target_edit_base']]
        parts += [f"Edit base: image {base}. Replace the guide appearance across the frame with source-film appearance. Preserve the exact camera, silhouettes and occlusion; align to the contours in image {numbers['alignment-mask']}. Never return to a source-reference camera."]
    if strength=='strict':
        parts.append("Use the first render as a strict projection/camera and occlusion template. Use its precise silhouettes for alignment; source references provide appearance details.")
    else:
        parts.append("Layout controls fix only overall camera, perspective, crop, position, size, facing, rough body pose and occlusion order. Faces, mouths, eyes, hands, ears, hair, fur and clothing shapes are crude placeholders: do not copy them. Identity and expression references override these detail shapes.")
    render=numbers.get('render')
    colour=numbers.get('colour-ids')
    keep=[]
    if render:
        keep += [f'target camera and framing from image {render}']
    if colour:
        keep += [f'every person and animal in the same overall position and size as image {colour}']
    if render:
        keep += [f'occlusion as in image {render}']
    if keep:
        parts += ['', 'Must keep: '+'; '.join(keep)+'.']
    parts += ['Must not: return to any reference camera; show white-model or flat-colour look; add or remove people.']
    return '\n'.join(parts)
