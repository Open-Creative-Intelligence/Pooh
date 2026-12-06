"""Run with Blender -b --factory-startup --python-exit-code 1 -P this_file."""
import json
import math
from pathlib import Path
import sys
import tempfile
from unittest.mock import patch

import bpy
from mathutils import Vector
ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT/'skills/pooh-world/scripts'),str(ROOT/'src/spatial_harness')]
import previs_person as pp
from previs_settle import pose, project
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))
from spatial_harness.blender.actor_environment_blender import inspect_scene


def box(label,center,dims):
    bpy.ops.mesh.primitive_cube_add(size=1,location=center)
    obj=bpy.context.object
    obj.name=label
    obj.scale=dims
    obj['asset_label']=label
    return obj


def run(case,root):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene=bpy.context.scene
    scene.frame_end=6
    scene.render.resolution_x=640
    scene.render.resolution_y=480
    bpy.ops.object.camera_add(location=(2,-6,2.5))
    cam=bpy.context.object
    cam.rotation_euler=(Vector((0,0,.85))-cam.location).to_track_quat('-Z','Y').to_euler()
    scene.camera=cam
    cam['pooh_source']='video'
    box('base',(0,0,-.1),(10,10,.2))
    parts=pp.build('performer',height=2.)
    pp.stand(parts,2.)
    carrier=parts['carrier']
    if case=='inward_floor':
        floor=bpy.data.objects['base']
        floor.data.flip_normals()
        carrier.location.z=.1
    elif case in ('seated','unsupported'):
        for side in ('L','R'):
            thigh,shin,foot=(parts[k+'_'+side] for k in ('thigh','shin','foot'))
            length=thigh.dimensions.z
            top=thigh.location.z+length/2
            thigh.rotation_euler.x=math.pi/2
            thigh.location.y=length/2
            thigh.location.z=top
            shin.location.y=length
            shin.location.z=top-shin.dimensions.z/2
            foot.location.y+=length
            foot.location.z=top-shin.dimensions.z-foot.dimensions.z/2
        if case=='seated':
            box('neutral support',(0,0,.67),(.9,.50,.16))
    elif case=='step':
        box('upper surface',(0,0,.39),(2,2,.18))
        carrier.location.z=.42
    elif case=='buried':
        carrier.location.z=-.2
    elif case=='jump':
        carrier.location.z=.7
    elif case=='held_forearm':
        bpy.context.view_layer.update()
        holder=parts['hand_L']
        prop=pp.prop('performer','parcel',(.55,.55,.55),holder)
        bpy.context.view_layer.update()
        prop.matrix_world.translation=parts['forearm_L'].matrix_world.translation.copy()
    elif case=='scaled_out':
        for f,scale in ((1,1.),(2,1.),(3,1e-6),(6,1e-6)):
            carrier.scale=(scale,)*3
            carrier.keyframe_insert('scale',frame=f)
        scene.frame_set(1)
    elif case in ('inside','touch'):
        bpy.context.view_layer.update()
        hand=parts['hand_L']
        p=hand.matrix_world.translation
        z=p.z if case=='inside' else min((hand.matrix_world @ Vector(v)).z for v in hand.bound_box)-.18
        box('desk',(p.x-.12,p.y,z),(.54,.52,.36))
    elif case in ('prop_explicit','prop_inferred'):
        hand = parts['hand_R']
        bpy.context.view_layer.update()
        start = hand.matrix_world.translation.copy()
        prop = box('bag',start,(.09,.09,.09))
        if case=='prop_explicit':
            prop['pooh_held_by']=carrier.name
            prop['pooh_held_hand']='hand_R'
        scene.frame_end=14
        for f in range(1,15):
            carrier.location.x=.05*f
            carrier.keyframe_insert('location',frame=f)
            prop.location=start+Vector((.05*min(f,5),0,0))
            prop.keyframe_insert('location',frame=f)
        scene.frame_set(1)
    elif case=='rotated_parent':
        parent=bpy.data.objects.new('Tilted frame',None)
        scene.collection.objects.link(parent)
        parent.rotation_euler.y=.4
        bpy.context.view_layer.update()
        carrier.parent=parent
        carrier.matrix_parent_inverse=parent.matrix_world.inverted()
        carrier.location.z=-.2
    bpy.context.view_layer.update()
    height,mode,feet,anchors,points=pose(parts)
    p=points[feet[0]]
    y=project(cam,Vector((p.x,p.y,0)))[1]
    bottom=y-.20 if case=='jump' else y+.02
    masks={i:dict(box=[.1,.12,.9,bottom],source_index=i-1) for i in range(1,scene.frame_end+1)}
    if case=='jump':
        pixels=[project(cam,obj.matrix_world @ Vector(v)) for obj in parts.values() if obj.type=='MESH'
                for v in obj.bound_box]
        xs,ys=zip(*pixels)
        box2d=[max(0.,min(xs)),max(0.,min(ys)),min(1.,max(xs)),min(1.,max(ys))]
        masks={f:dict(box=box2d,source_index=f-1) for f in masks}
    original=carrier.matrix_world.translation.copy()
    original_pose={k:o.matrix_local.copy() for k,o in parts.items() if k!='carrier'}
    report=pp.settle(parts,'performer',cam,source_masks=masks)
    bpy.context.view_layer.update()
    z=carrier.matrix_world.translation.z
    if case in ('buried','rotated_parent','step','inward_floor'):
        assert abs(pose(parts)[4][feet[0]].z-(.48 if case=='step' else 0))<1e-5,(case,report,z)
    if case=='seated':
        assert mode=='sitting' and abs(pose(parts)[4]['hips'].z-.75)<1e-5,(mode,report,z)
    if case=='jump':
        assert abs(z-.7)<1e-5 and report['pooh_settle_airborne']==6,report
    assert (carrier.matrix_world.translation-original).xy.length<1e-6
    again=pp.settle(parts,'performer',cam,source_masks=masks)
    assert again==report and abs(carrier.matrix_world.translation.z-z)<1e-6,(again,report)
    assert all(all(abs(v-w)<1e-6 for a,b in zip(parts[k].matrix_local,m) for v,w in zip(a,b)) for k,m in original_pose.items())
    with patch('spatial_harness.blender.actor_environment_blender.render',return_value={}):
        audit=inspect_scene(dict(workspace=str(root),out=str(root)))
    kinds={r['type'] for r in audit['issues']}
    if case=='held_forearm':
        assert any(r['type']=='actor_penetration' and r['part']=='forearm_L' and r['object']==prop.name
                   for r in audit['issues']),audit['issues']
    if case=='scaled_out':
        rows=json.loads(carrier['pooh_settle_samples'])
        assert all(rows[str(f)].get('reason')=='scaled_out_of_scene' for f in range(3,7))
        assert not audit['unverified_contacts']
    if case=='unsupported':
        assert 'seat_unsupported' in kinds,(report,kinds)
    if case=='inside':
        assert any(r['type']=='actor_penetration' and r['part']=='hand_L' for r in audit['issues']),kinds
    if case.startswith('prop_'):
        expected='inferred' if case=='prop_inferred' else 'annotation'
        assert any(r['type']=='prop_detached' and r['binding']==expected for r in audit['issues']),audit['issues']
    if case=='touch':
        assert not any(r['type']=='actor_penetration' and r['object']=='desk' for r in audit['issues']),audit['issues']
    if case=='jump':
        assert not kinds,kinds
    print(case,report['pooh_settle_frames'],kinds,flush=True)


with tempfile.TemporaryDirectory() as folder:
    for name in ('buried','seated','unsupported','inside','touch','jump','step','inward_floor','rotated_parent','prop_explicit','prop_inferred','held_forearm','scaled_out'):
        run(name,Path(folder))

