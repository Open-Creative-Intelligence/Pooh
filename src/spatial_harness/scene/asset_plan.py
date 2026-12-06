"""Explicit object scopes and provenance for hybrid reconstruction."""
import json
import math
import re


def validate_plan(assets, reference_ids):
    if not isinstance(assets,list) or not 1<=len(assets)<=60:
        raise ValueError('Plan must contain 1–60 assets')
    seen=set();result=[]
    for a in assets:
        aid=a.get('id','')
        if not re.fullmatch(r'[a-z][a-z0-9_]{0,47}',aid) or aid in seen:
            raise ValueError('Unique lowercase asset id required')
        seen.add(aid)
        if a.get('method') not in ('scan_patch','plane_box','coding'):
            raise ValueError('Choose scan_patch, plane_box, or coding')
        lo,hi=a.get('min'),a.get('max')
        if not all(isinstance(v,list) and len(v)==3 and all(isinstance(x,(int,float)) and math.isfinite(x) for x in v) for v in (lo,hi)) or any(lo[i]>=hi[i] for i in range(3)):
            raise ValueError('min/max must be finite ordered Blender-world XYZ bounds')
        refs=a.get('reference_ids',[])
        if not refs or not set(refs)<=set(reference_ids):raise ValueError('Each asset needs known reference_ids')
        if not isinstance(a.get('label'),str) or not a['label'].strip():raise ValueError('Asset label required')
        thickness=a.get('thickness',.05)
        if not isinstance(thickness,(int,float)) or not math.isfinite(thickness) or not 0<thickness<=10:
            raise ValueError('thickness must be finite and positive, at most 10 source units')
        result.append({'id':aid,'label':a['label'][:120],'method':a['method'],'min':lo,'max':hi,
                       'reference_ids':list(dict.fromkeys(refs)),'thickness':thickness,
                       'inferred':str(a.get('inferred','Unseen parts are unknown; do not claim complete geometry'))[:2000]})
    return result


def save_plan(ws, assets):
    from spatial_harness.scene.white_model import enabled
    if enabled(ws.root):
        raise ValueError('White models use plan_scene_build with procedural construction and parameters; hybrid scan asset plans are not white-model deliverables')
    refs=json.loads(ws.path('evidence/feedback.json').read_text()).get('references',[])
    clean=validate_plan(assets,[r['id'] for r in refs])
    path=ws.path('work/asset-plan.json')
    if path.exists() and json.loads(path.read_text())['assets']!=clean:
        raise ValueError('Existing asset plan differs. Use a new task/version for a different object scope')
    path.write_text(json.dumps({'assets':clean,'coordinate_system':'Blender world, original measured frame',
        'semantic_status':'Agent/user-proposed bounds, not automatic semantic segmentation'},ensure_ascii=False,indent=2))
    return {'ok':True,'assets':clean,'next':'build_scene_asset for scan_patch/plane_box; code then register_asset_parts for coding; verify_scene_assets before finishing'}


def completion_issues(ws):
    """Structural acceptance gate; never infer semantics from a good-looking render."""
    if ws.path('work/scene-build.json').exists():
        from spatial_harness.scene.modeling_workflow import read, pending
        data=read(ws);remaining=pending(data)
        issues=['Whole-scene modeling unfinished: '+', '.join(remaining)] if remaining else []
        path=ws.path('work/scene-index.json')
        names={o['name'] for o in json.loads(path.read_text())['objects']} if path.exists() else set()
        missing=[n for o in data['objects'] for n in o['parts'] if n not in names]
        if missing:issues.append('Missing modeled parts: '+', '.join(missing))
        return issues
    if not ws.path('work/reconstruction.json').exists() and not ws.path('work/asset-plan.json').exists():
        return []
    if not ws.path('work/asset-plan.json').exists():
        return ['Only measured surfaces exist. Plan and build independent scene assets before claiming completion.']
    manifest=ws.path('work/asset-manifest.json')
    if not manifest.exists():return ['Independent asset editability has not been verified. Call verify_scene_assets.']
    data=json.loads(manifest.read_text());issues=[]
    if not data.get('ok'):issues.append('Some planned assets are missing or fail independent editing checks.')
    if not data.get('asset_only'):issues.append('Hide reference surfaces with verify_scene_assets(asset_only=True) before final asset export.')
    if any(a.get('open_boundary_edges',0)>0 for a in data.get('assets',[])):
        issues.append('Some assets have open scan boundaries. Repair or explicitly deliver as partial assets; do not claim complete geometry.')
    return issues
