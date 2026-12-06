"""Blender-side grounded measurements. No learned predictions are fabricated."""
import json
import math
import bpy
from mathutils import Vector
from bpy_extras.object_utils import world_to_camera_view
from spatial_harness.scene.grounded_checks import evaluate, validate_requirements, signature

def bounds(obj):
    evaluated=obj.evaluated_get(bpy.context.evaluated_depsgraph_get())
    points=[evaluated.matrix_world@Vector(p) for p in evaluated.bound_box]
    return points,[min(p[i] for p in points) for i in range(3)]+[max(p[i] for p in points) for i in range(3)]

def measure(requirements):
    rows=[]
    for r in validate_requirements(requirements):
        obj=bpy.context.scene.objects.get(r['object']);kind=r['kind']
        if kind=='exists':rows.append({'known':True,'exists':obj is not None});continue
        if obj is None:rows.append({'known':False,'reason':'Object missing'});continue
        points,box=bounds(obj);m={'known':True}
        if kind=='bounds':m['value']=box
        elif kind=='support':
            other=bpy.context.scene.objects.get(r['other'])
            if other is None:m={'known':False,'reason':'Support object missing'}
            else:
                _,b=bounds(other);m.update(gap=box[2]-b[5],horizontal_gap=max(0.,b[0]-box[3],box[0]-b[3],b[1]-box[4],box[1]-b[4]))
        else:
            cam=bpy.context.scene.objects.get(r['camera'])
            if cam is None or cam.type!='CAMERA':m={'known':False,'reason':'Reference camera missing'}
            elif kind=='projected_bbox':
                p=[world_to_camera_view(bpy.context.scene,cam,v) for v in points]
                if any(v.z<=0 for v in p):m={'known':False,'reason':'Object crosses or is behind camera; bbox projection unavailable'}
                else:m['value']=[min(v.x for v in p),1-max(v.y for v in p),max(v.x for v in p),1-min(v.y for v in p)]
            else:
                other=bpy.context.scene.objects.get(r['other'])
                if other is None:m={'known':False,'reason':'Comparison object missing'}
                else:
                    other_points,_=bounds(other);inv=cam.matrix_world.inverted()
                    m.update(depth=-(inv@(sum(points,Vector())/8)).z,other_depth=-(inv@(sum(other_points,Vector())/8)).z)
                    if m['depth']<=0 or m['other_depth']<=0:m={'known':False,'reason':'Depth ordering requires objects in front of camera'}
        if m.get('known') and any(not math.isfinite(x) for x in m.get('value',[])):m={'known':False,'reason':'Non-finite geometry'}
        rows.append(m)
    return evaluate(requirements,rows)

def report(root,index):
    contract=json.loads((root/'work/grounded-contract.json').read_text());result=measure(contract['requirements'])
    result.update(scene_signature=signature(index),contract_signature=signature(contract),quality_verified=False)
    (root/'work/grounded-validation.json').write_text(json.dumps(result,indent=2));return result

def initialization(root):
    result={'coordinates':'Existing Blender world; do not infer metric scale or gravity from image alone',
            'provider_status':{'vggt':'not configured','sam':'not configured','monocular_depth':'not configured'},
            'calibrated_views':[], 'pointcloud':None,'next_action':'Use supplied calibrated evidence, or explicitly record uncertain image-based layout before coding.'}
    try:
        from spatial_harness.scene.geometry import catalog
        for view in catalog(root):
            result['calibrated_views'].append({k:v for k,v in view.items() if k in ('id','name','image','width','height','K','world_to_camera')})
    except (ValueError,FileNotFoundError,KeyError) as e:result['calibration_note']=str(e)
    if (root/'evidence/reference.ply').exists():
        try:
            from spatial_harness.blender.geometry_blender import cloud_points
            import numpy as np
            xyz=cloud_points(root)
            if len(xyz):result['pointcloud']={'sampled_points':len(xyz),'p02':np.quantile(xyz,.02,axis=0).tolist(),'p98':np.quantile(xyz,.98,axis=0).tolist(),'note':'Raw PLY coordinates (glTF Y-up as shown in the viewer; Blender = (x, -z, y) unless calibrated views are supplied). Verify registration with geometry_check before using as Blender constraints.'}
        except (ValueError,KeyError) as e:result['pointcloud_note']=str(e)
    result['calibrated_views']=[{k:(v.tolist() if hasattr(v,'tolist') else v) for k,v in row.items()} for row in result['calibrated_views']]
    (root/'work/grounded-initialization.json').write_text(json.dumps(result,indent=2));return {'ok':True,**result}
