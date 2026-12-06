"""Check the shipped white-model export, including linked grey props and a second save."""
import json
import os
from pathlib import Path
import struct
import tempfile

from spatial_harness.blender.blender_session import request, stop
from spatial_harness.core import Workspace

helper = Path(__file__).resolve().parents[1] / 'skills/pooh-world/scripts'
build = '''
import bpy, sys
sys.path.insert(0, HELPER)
import previs_person as person
blue = person.build('Blue', index=0)
red = person.build('Red', index=1)
person.stand(blue)
person.stand(red, at=(1,0,0))
for name,action,crowd,fraction,override,expected in [
    ('Distant','stand',True,.08,'auto','one'), ('Walker','walk',False,.2,'auto','two'),
    ('Close','stand',True,.5,'auto','full'), ('Waving','wave',False,.05,'auto','full'),
    ('Pinned','run',False,.6,'one','one')]:
    parts=person.build(name,action=action,crowd=crowd,frame_fraction=fraction,representation=override)
    person.stand(parts,facing_deg=90)
    assert parts['carrier']['pooh_geometry_tier']==expected
    assert parts['chest_bar'].parent==parts['chest'] and parts['chest_bar'].location.y>0
    assert ('upper_arm_L' in parts)==(expected=='full')
prop = blue['chest'].copy()
prop.name = 'Linked set prop'
bpy.context.scene.collection.objects.link(prop)
prop.parent = None
prop.location.x = 3
other = person.prop('Blue', 'held_object', (.05, .05, .1), blue['hand_R'])
red['carrier']['asset_id'] = 'existing_red'
blue['carrier']['asset_label'] = 'Lead dancer'
red['carrier']['asset_label'] = 'Second dancer'
del red['carrier']['pooh_identity_material']
# Old .blend files have only the names and ancestry written by the original helper.
for obj in red.values():
    if 'pooh_previs_part' in obj:
        del obj['pooh_previs_part']
'''.replace('HELPER', repr(str(helper)))


def assignments(path):
    with path.open('rb') as f:
        f.seek(12)
        size, kind = struct.unpack('<II', f.read(8))
        assert kind == 0x4E4F534A
        gltf = json.loads(f.read(size))
    materials = {node['name']: {gltf['materials'][prim['material']]['name']
                           for prim in gltf['meshes'][node['mesh']]['primitives']}
            for node in gltf['nodes'] if 'mesh' in node}
    groups = {node['extras']['asset_label']: node['extras'].get('asset_id') for node in gltf['nodes']
              if node.get('extras', {}).get('asset_label')}
    return materials, groups


with tempfile.TemporaryDirectory(prefix='white-previs-') as folder:
    ws = Workspace(folder)
    ws.path('evidence/brief.json').write_text('{"output_profile":"white_model"}')
    try:
        prior = None
        for script in (build, "import bpy\nbpy.context.view_layer.update()"):
            ws.path('work/build.py').write_text(script)
            r = request(ws, os.environ['BLENDER_BIN'], 'execute', script='work/build.py', render=False)
            assert r['ok'], r
            actual, groups = assignments(ws.path('work/scene.glb'))
            assert groups['Second dancer'] == 'existing_red' and groups['Lead dancer'].startswith('previs_')
            assert prior is None or groups == prior
            prior = groups
            for name,count in [('Distant',2),('Pinned',2),('Walker',4),('Close',17),('Waving',17)]:
                actor={k:v for k,v in actual.items() if k.startswith(name+'__')}
                assert len(actor)==count,(name,actor)
                assert all(m==({'Previs facing marks'} if n.endswith('_bar') else {name+'__identity'}) for n,m in actor.items())
            for name in ('Blue', 'Red'):
                assert actual[name+'__chest'] == {name+'__identity'}, actual
                assert actual[name+'__head_bar'] == actual[name+'__chest_bar'] == {'Previs facing marks'}
            assert actual['Linked set prop'] == actual['Blue__held_object'] == {'Harness_White_Model'}
        print('PASS exported two identity colours, both facing marks per person and neutral linked/held props after two saves')
    finally:
        stop(ws)
