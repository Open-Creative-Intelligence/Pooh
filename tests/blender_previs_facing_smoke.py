"""Exercise the camera-relative facing readings in a headless Blender process."""
import math
import sys
from pathlib import Path

import bpy
from mathutils import Vector

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'skills/pooh-world/scripts'))
import previs_person
from previs_facing import facing_in_view, marked_parts


camera = bpy.data.objects.new('Test camera', bpy.data.cameras.new('Test lens'))
bpy.context.scene.collection.objects.link(camera)
camera.data.type = 'ORTHO'
camera.location = (0, 6, 1.5)
camera.rotation_euler = Vector((0, -1, 0)).to_track_quat('-Z', 'Y').to_euler()
person = previs_person.build('Runner')
previs_person.stand(person)


def read():
    bpy.context.view_layer.update()
    return facing_in_view(marked_parts(person['carrier'].children_recursive), camera,
                          bpy.context.evaluated_depsgraph_get())


def near(actual, expected):
    assert abs(actual - expected) < 0.01, (actual, expected)


person['head'].rotation_euler.z = math.radians(90)
pose = read()
near(pose['head']['view_yaw_deg'], 90)
near(pose['chest']['view_yaw_deg'], 0)
near(pose['head']['view_elevation_deg'], 0)
person['carrier'].location.x += 1
near(read()['chest']['view_yaw_deg'], 0)

camera.data.type = 'PERSP'
camera.location = person['chest'].matrix_world.translation + Vector((0, -6, 0))
camera.rotation_euler = Vector((0, 1, 0)).to_track_quat('-Z', 'Y').to_euler()
other_view = read()['chest']
near(abs(other_view['view_yaw_deg']), 180)
assert Vector(pose['chest']['world_front']).angle(Vector(other_view['world_front'])) < 1e-5

camera.data.type = 'ORTHO'
person['head'].rotation_euler = (math.pi/2, 0, 0)
vertical = read()['head']
assert vertical['view_yaw_deg'] is None
near(vertical['view_elevation_deg'], 90)

for obj in person.values():
    if 'pooh_previs_part' in obj:
        del obj['pooh_previs_part']
near(abs(read()['chest']['view_yaw_deg']), 180)
person['head_bar'].name = 'Unidentified mark'
assert read()['head'] is None
person['carrier'].scale.z = 0
assert read()['chest'] is None
print('PASS independent head turn, sideways travel, perspective reversal, vertical facing, legacy and unavailable marks')
