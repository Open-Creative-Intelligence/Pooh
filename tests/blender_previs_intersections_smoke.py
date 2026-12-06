"""Exercise the same evaluated-mesh checks used by the all-frame previs audit."""
from pathlib import Path
import sys

import bpy
from mathutils import Matrix, Vector

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'skills/pooh-world/scripts'))
from previs_intersections import FrameMesh, check


def cube(name, size):
    bpy.ops.mesh.primitive_cube_add(size=size)
    obj = bpy.context.object
    obj.name = name
    return obj


bpy.ops.wm.read_factory_settings(use_empty=True)
actor = cube('Actor', 1.)
wall = cube('Wall', 2.)
for t, x in ((1, 3.), (2, 1.5), (3, 1.), (4, 0.)):
    actor.location.x = x
    actor.keyframe_insert(data_path='location', frame=t)


def evaluate(t, same_actor=False, parts=(None,None)):
    bpy.context.scene.frame_set(t)
    deps = bpy.context.evaluated_depsgraph_get()
    return check([FrameMesh(actor, deps, 'Actor', True, parts[0]),
                  FrameMesh(wall, deps, 'Actor' if same_actor else 'Wall', same_actor, parts[1])])


assert not evaluate(1)['flags']
assert not evaluate(2)['flags']
assert evaluate(3)['flags'][0]['kind'] == 'with_set'
assert evaluate(4)['flags'][0]['depth_over_extent'] >= .49
assert not evaluate(4, True, ('upper_arm_L','forearm_L'))['flags']
assert evaluate(4, True, ('hand_L','thigh_L'))['flags'][0]['kind'] == 'self'
floor=cube('Inclined thin floor',1.)
foot=cube('Foot',1.)
up=Vector((-.117418,-.641783,.757844)).normalized()
orientation=Vector((0,0,1)).rotation_difference(up).to_matrix().to_4x4()
origin=Matrix.Translation((-1.03,.49,-.87))@orientation
floor.matrix_world=origin@Matrix.Diagonal((2.22,1.37,.024,1.))
foot.matrix_world=origin@Matrix.Translation((.07,0,.012+.05))@Matrix.Diagonal((.05,.08,.10,1.))
bpy.context.view_layer.update()
deps=bpy.context.evaluated_depsgraph_get()
pair=lambda:[FrameMesh(foot,deps,'Walker',True,'foot_R'),FrameMesh(floor,deps,'Floor',False,None)]
assert not check(pair())['flags'], 'A foot touching the top of a tilted thin floor is not penetrating'
foot.matrix_world.translation-=up*.014
bpy.context.view_layer.update()
assert check(pair())['flags'], 'The same foot moved inside the closed floor must be detected'
print('Previs interior checks passed for separation, contact, partial and complete overlap, and rig adjacency.')
