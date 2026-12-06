"""Run in Blender with -b -P. Check directional pointing and multi-part legacy clothing."""
from pathlib import Path
import sys
import bpy
from mathutils import Vector
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'skills/pooh-world/scripts'))
from previs_motion import pose_at
import previs_motion_attachments as clothes
import previs_person as person


class Flat:
    def floor(self, point, height):
        return 0


origin=Vector((0,0,0))
for target, minimum in [({'here':True}, .75), ([0,0,0], 0)]:
    beat=dict(start=0,end=1,template='point',body=0,head=0,speed=0,target=target,contacts=[])
    pose=pose_at((beat,origin,origin,None,origin,[]),1,1,Flat(),0,0)
    wrist=pose[5]['R']
    if minimum:
        assert wrist.z > minimum and wrist.y > .26, wrist
    else:
        assert wrist.z < .65, wrist

import math
start_yaw = math.pi
start_head = start_yaw - math.radians(30)
beat=dict(start=0,end=1,template='turn',body=0,head=45,speed=0,target={'here':True},contacts=[])
course=(beat,origin,origin,None,origin,[])
values=[]
for t in (0,.25,.5,1):
    pose=pose_at(course,t,1,Flat(),start_yaw,0,head0=start_head)
    assert abs(pose[1]-start_yaw)<1e-6
    values.append(round(math.degrees(pose[2]), 2))
assert values==[-30,7.5,45,45], values

bpy.ops.wm.read_factory_settings(use_empty=True)
parts=person.build('Case',1.75)
person.stand(parts)
bpy.context.view_layer.update()
pieces=[]
for name in ('chest','upper_arm_L','upper_arm_R'):
    ob=parts[name].copy();ob.data=parts[name].data.copy()
    bpy.context.scene.collection.objects.link(ob);pieces.append(ob)
bpy.ops.object.select_all(action='DESELECT')
for ob in pieces:ob.select_set(True)
bpy.context.view_layer.objects.active=pieces[0]
bpy.ops.object.join()
coat=pieces[0];coat.name='Jacket and sleeves'
coat.shape_key_add(name='Rest');coat.shape_key_add(name='Previous performance')
out=clothes.garment_sections(coat,('upper_arm_L','forearm_L'),parts,1.75)
assert {keys[0] for _,keys in out} == {'chest','upper_arm_L','upper_arm_R'}, [keys for _,keys in out]
assert all(not ob.data.shape_keys for ob,_ in out)
print('Directional wrist, explicit low target and both sleeves passed')
