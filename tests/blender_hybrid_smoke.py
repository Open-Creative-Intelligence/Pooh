from pathlib import Path
import json,sys,struct
r=Path(__file__).resolve().parents[2];sys.path.insert(0,str(r/'spatial-harness/src'))
from spatial_harness.core import Workspace
from spatial_harness.scene.asset_plan import save_plan
from spatial_harness.blender.blender_session import request
import tempfile
ws=Workspace(tempfile.mkdtemp(prefix='hybrid-asset-smoke-'));exe=str(r/'work/blender36/Blender/Blender.app/Contents/MacOS/Blender')
ws.path('evidence/feedback.json').write_text(json.dumps({'references':[{'id':'fixture','name':'fixture'}]}))
pts=[(9+i*.05,-2+j*.1,0.) for i in range(41) for j in range(41)]
with ws.path('evidence/reference.ply').open('wb') as f:
 f.write(('ply\nformat binary_little_endian 1.0\nelement vertex %d\nproperty float x\nproperty float y\nproperty float z\nend_header\n'%len(pts)).encode())
 for p in pts:f.write(struct.pack('<fff',*p))
code='''import bpy
bpy.ops.mesh.primitive_cube_add(size=2)
o=bpy.context.object;o.name='MeasuredFixture';o['evidence_backed']=True;o['source_reference']='fixture'
m=bpy.data.materials.new('SharedSourceMaterial');m.diffuse_color=(.2,.3,.4,1);o.data.materials.append(m)
bpy.ops.mesh.primitive_uv_sphere_add(segments=12,ring_count=6,radius=.2,location=(3,0,0))
bpy.context.object.name='GeneratedDetail'
'''
ws.path('work/setup.py').write_text(code)
assert request(ws,exe,'execute',script='work/setup.py')['ok']
assets=[{'id':'organic','label':'Measured object','method':'scan_patch','min':[-1.1,-1.1,-1.1],'max':[1.1,1.1,1.1],'reference_ids':['fixture']},
{'id':'wall','label':'Fitted wall','method':'plane_box','min':[8.9,-2.1,-.1],'max':[11.1,2.1,.1],'reference_ids':['fixture'],'thickness':.1},
{'id':'detail','label':'Coded detail','method':'coding','min':[2,-1,-1],'max':[4,1,1],'reference_ids':['fixture'],'inferred':'Synthetic fixture'}]
save_plan(ws,assets)
results=[]
for action,params in [('build_scene_asset',{'aid':'organic'}),('build_scene_asset',{'aid':'wall'}),('register_asset_parts',{'aid':'detail','names':['GeneratedDetail']}),('edit_scene_asset',{'aid':'organic','translation':[1,0,0],'base_color':[.8,.1,.2]}),('verify_scene_assets',{'asset_only':True})]:
 x=request(ws,exe,action,params=params);results.append({'action':action,'result':x});print(action,x.get('ok'),x.get('error',''),flush=True);assert x['ok'],x
index=json.loads(ws.path('work/scene-index.json').read_text());by_name={o['name']:o for o in index['objects']};assert abs(by_name['GeneratedDetail']['location'][0]-3)<1e-5,by_name['GeneratedDetail'];assert abs(by_name['Part_organic']['location'][0]-1)<1e-5,by_name['Part_organic']
report=results[-1]['result']['assets'];assert report['ok'],report
blob=ws.path('work/scene.glb').read_bytes();n=struct.unpack_from('<I',blob,12)[0];doc=json.loads(blob[20:20+n]);names=[n.get('name') for n in doc['nodes']]
assert 'MeasuredFixture' not in names and 'reference' not in names,names
assert {'Asset_organic','Asset_wall','Asset_detail'}<=set(names),names
ws.path('validation.json').write_text(json.dumps({'checks':results,'exported_nodes':names},indent=2))
print('Independent edit/move checks and asset-only GLB passed',flush=True)
