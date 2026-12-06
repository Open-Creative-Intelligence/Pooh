"""Blender -b --python-exit-code 1 -P tests/blender_director_split_smoke.py"""
import json
import sys
from pathlib import Path
import bpy
from mathutils import Vector

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'skills/pooh-world/scripts'))
from previs_motion import identify, split_members
from previs_motion_scene import Set, Surface

bpy.ops.wm.read_factory_settings(use_empty=True)
def box(name, pos, size):
    bpy.ops.mesh.primitive_cube_add(size=1,location=pos)
    obj=bpy.context.object
    obj.name=name
    obj.dimensions=size
    return obj

armature=bpy.data.objects.new('p0-o0 body skeleton',None)
bpy.context.collection.objects.link(armature)
torso=box('p0-o0 torso',(0,0,1.2),(.5,.32,.8))
torso.parent=armature
head=box('p0-o0 head',(0,0,1.75),(.25,.26,.3))
head.parent=armature
arm=box('p0-o0 arm_L',(.3,0,1.2),(.18,.2,.5))
other=box('p0-o1 car',(4,0,.4),(2,1,.8))
roof=box('Set | roof apron',(0,0,-.15),(10,10,.3))
helper=box('hidden rig shape',(0,0,0),(1,1,1));helper.hide_set(True)
bpy.context.view_layer.update()
members=split_members(armature)
assert {o.name for o in members}=={armature.name,arm.name}
root,parts,height,_,_,_=identify(armature,members)
assert root['pooh_actor'] and 'p0-o0 arm_L' in json.loads(root['motion_old_parts'])
assert bpy.data.objects.get(other.name)==other
bpy.context.view_layer.update()
terrain=Set(root,height)
assert helper not in terrain.by_obj and roof in terrain.by_obj
assert abs(terrain.floor(Vector((0,0,0)),0))<1e-5
assert terrain.by_obj[roof].inside(Vector((0,0,-.15)),.005)
print('Split reconstruction, retained neighbour, hidden helper, rooftop support and closed solid passed')
