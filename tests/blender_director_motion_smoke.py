"""Real Blender, static tagged figure and measured set. Each timing includes a fresh headless process."""
import json
import math
import os
from pathlib import Path
import struct
import subprocess
import tempfile
import time

ROOT=Path(__file__).resolve().parents[1]
SCRIPTS=ROOT/'skills/pooh-world/scripts'
BLENDER=os.environ.get('BLENDER_BIN','blender')


def gltf(path):
    with path.open('rb') as f:
        f.seek(12);size,=struct.unpack('<I',f.read(4));f.read(4)
        return json.loads(f.read(size))


def assert_running_limbs(path, doc):
    required = {'Lead__upper_arm_L', 'Lead__upper_arm_R', 'Lead__thigh_L', 'Lead__thigh_R'}
    moving = set()
    raw = path.read_bytes()
    binary_offset = 28 + struct.unpack_from('<I', raw, 12)[0]
    for clip in doc['animations']:
        for channel in clip['channels']:
            target = channel['target']
            name = doc['nodes'][target['node']]['name']
            if name not in required or target['path'] != 'rotation':
                continue
            sampler = clip['samplers'][channel['sampler']]
            keys = doc['accessors'][sampler['output']]
            assert keys['componentType'] == 5126 and keys['type'] == 'VEC4'
            view = doc['bufferViews'][keys['bufferView']]
            start = binary_offset + view.get('byteOffset', 0) + keys.get('byteOffset', 0)
            stride = view.get('byteStride', 16)
            cubic = sampler.get('interpolation') == 'CUBICSPLINE'
            rotations = [struct.unpack_from('<4f', raw, start + i * stride)
                         for i in range(1 if cubic else 0, keys['count'], 3 if cubic else 1)]
            # Opposite quaternion signs are the same local pose. Ignore floating-point drift.
            if any(abs(sum(a*b for a,b in zip(rotations[0], q))) < math.cos(math.radians(3)/2)
                   for q in rotations[1:]):
                moving.add(name)
    assert moving == required, f'Exported arms or legs stayed in one pose: {sorted(required-moving)}'


def run(folder):
    folder.mkdir(parents=True,exist_ok=True)
    setup=folder/'fixture.py'
    setup.write_text(f"""import sys,bpy
sys.path.insert(0,{str(SCRIPTS)!r})
import previs_person as p
bpy.ops.wm.read_factory_settings(use_empty=True)
actor=p.build('Lead',1.75,1)
p.stand(actor)
actor['carrier']['asset_id']='lead'
def box(name,pos,dims):
 bpy.ops.mesh.primitive_cube_add(size=1,location=pos)
 obj=bpy.context.object;obj.name=name;obj.dimensions=dims
 return obj
# A scene-level hair mesh also happens to position an unrelated, distant set piece.
hair=box('Hair fringe',(0,.04,1.65),(.13,.08,.12))
marker=box('Set marker',(0,0,0),(.1,.1,.1));marker.parent=hair;marker.location=(20,0,0)
box('Sleeve',(.30,0,1.20),(.15,.13,.54)).parent=actor['carrier']
box('Floor',(0,0,-.1),(20,20,.2))
box('Wall',(0,2,.55),(3,.24,1.1))
box('Chair',(2,0,.23),(.55,.55,.46))
box('Parcel',(.32,.48,1.04),(.20,.18,.16))
door=bpy.data.objects.new('Open doorway',None);bpy.context.scene.collection.objects.link(door)
for name,y,z,dims in [('Left jamb',-.52,1,(.18,.12,2)),('Right jamb',.52,1,(.18,.12,2)),('Lintel',0,2,(.18,1.16,.12))]:
 box(name,(-2.4,y,z),dims).parent=door
bpy.ops.export_scene.gltf(filepath={str(folder/'input.glb')!r},export_extras=True)
import previs_motion_attachments as clothes
inventory=clothes.wardrobe(actor['carrier'],actor,1.75)
assert hair in inventory and marker not in inventory and bpy.data.objects['Floor'] not in inventory
head=actor['head']
for frame,turn in ((0,0),(4,.8),(8,0)):
 head.rotation_euler.z=turn;head.keyframe_insert('rotation_euler',frame=frame)
stuck,_=clothes.motion_check(bpy.context.scene,actor,{{hair.name:'head'}},1.75,range(9))
assert stuck==['Hair fringe'],stuck

""")
    command=[BLENDER,'-b','-t','2','--disable-autoexec','--factory-startup','--python-exit-code','1','-P']
    subprocess.run(command+[str(setup)],check=True,stdout=subprocess.DEVNULL)
    timing={};failed=[]
    for kind in ('stand','walk','run','jump','vault','climb','sit','rise','fall','get_up','turn','wave','point','push','take','poses'):
        work=folder/kind;work.mkdir(exist_ok=True)
        target={'node':'Wall'} if kind in ('vault','climb') else [2.5,0,0] if kind in ('walk','run','jump') else [0,0,0]
        if kind in ('take','push'):target={'node':'Parcel'}
        if kind=='sit':target={'node':'Chair'}
        if kind=='walk' or kind=='poses':target={'node':'Open doorway'}
        beat=dict(action=kind,template=kind,start=0,end=2,target=target,body=90 if kind=='turn' else 'travel',head='travel',speed=1.25,contacts=[])
        if kind=='walk':beat['arrival']='through'
        if kind=='poses':
            beat.pop('template')
            beat.update(action='duck and shield the face',speed=0)
            key=dict(hip=.50,lean=0,hand_L=[-.18,.03,.44],hand_R=[.18,.03,.44],foot_L=[-.064,.03,.029],foot_R=[.064,.03,.029])
            duck=dict(key,hip=.34,lean=22,hand_L=[-.14,.21,.83],hand_R=[.14,.20,.83])
            beat['poses']=[dict(key,at=0),dict(duck,at=.30),dict(duck,at=.70),dict(key,at=1)]
        plan=dict(actor='Lead__carrier',beats=[beat],camera=dict(position=[3,2.2,4],target=[0,1,0],fov=45,aspect=1.6))
        path=work/'plan.json';path.write_text(json.dumps(plan))
        start=time.monotonic()
        with (work/'log.txt').open('w') as log:
            subprocess.run(command+[str(SCRIPTS/'previs_motion.py'),'--',str(folder/'input.glb'),str(path),str(work)],check=True,stdout=log,stderr=log)
        report=json.loads((work/'motion-check.json').read_text())
        doc=gltf(work/'scene.glb')
        assert any(n.get('extras',{}).get('asset_id')=='lead' and n['extras'].get('pooh_actor') for n in doc['nodes'])
        assert any(n['name']=='Wall' for n in doc['nodes'])
        assert len(report['views'])==2 and all((work/v['path']).stat().st_size>0 for v in report['views'])
        if kind in ('walk','run'):
            actor_node=next(n for n in doc['nodes'] if n.get('extras',{}).get('asset_id')=='lead')
            tier=actor_node['extras']['pooh_geometry_tier']
            if kind=='walk' and tier=='two':
                assert (work/'editable.glb').exists()
                assert_running_limbs(work/'editable.glb', gltf(work/'editable.glb'))
                visible=[n for n in doc['nodes'] if 'mesh' in n and not n['name'].startswith('_retired_')]
                assert not any(n.get('extras',{}).get('pooh_previs_part')=='upper_arm_L' for n in visible)
                assert any(n.get('extras',{}).get('pooh_previs_part')=='head_bar' for n in visible)
            else:
                assert tier=='full'
                assert_running_limbs(work/'scene.glb', doc)
        if kind=='run':
            first=report['attempts'][0]
            assert any('walking speed' in issue for issue in first['issues']),first
            assert first['beats'][0]['speed_heights_per_second'] < .85
            assert report['attempts'][-1]['beats'][0]['speed_heights_per_second'] >= .85
            assert 0 < report['attempts'][-1]['shot_visibility'][0]['actor_height_fraction_of_shot']
        if kind=='poses':
            nodes=doc['nodes']
            parent={child:i for i,node in enumerate(nodes) for child in node.get('children',[])}
            def holder(name):
                indices=[i for i,node in enumerate(nodes) if node.get('name')==name]
                assert len(indices)==1,(name,indices)
                return nodes[parent[indices[0]]]
            assert holder('Hair fringe')['name']=='Lead__head'
            assert holder('Set marker')['name'].startswith('_attachment_parent_')
            assert holder('Sleeve')['name']=='Lead__upper_arm_R'
            assert holder('Sleeve__forearm_R_cloth')['name']=='Lead__forearm_R'
            assert report['stationary_parts']==[]
            assert report['attachment_motion']['Hair fringe']['movement_in_heights']>.001
            metrics=report['attempts'][-1]['beats'][0]
            assert metrics['travel_in_heights']==0,metrics
            assert metrics['hip_range']>=.15 and metrics['lean_degrees']>=21,metrics
            assert metrics['action']==beat['action']
        if not report['passed']:failed.append([kind,report['issues']])
        timing[kind]=[round(report['through_glb_seconds'],3),round(time.monotonic()-start,3)]
        print(kind,*timing[kind],report['issues'],flush=True)
    (folder/'timings.json').write_text(json.dumps(timing,indent=2))
    assert not failed,failed


if __name__=='__main__':
    import sys
    if len(sys.argv)>1:run(Path(sys.argv[1]))
    else:
        with tempfile.TemporaryDirectory() as temp:run(Path(temp))
