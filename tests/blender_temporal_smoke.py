"""Synthetic temporal data -> actual Blender rigs/morphs/keyframes -> animated GLBs."""
import json,os,subprocess,tempfile,struct
from pathlib import Path
import numpy as np
from spatial_harness.core import Workspace
from spatial_harness.blender.blender_runtime import blender_command
from spatial_harness.reconstruction.geometry import write_ply
from spatial_harness.reconstruction.motion import analyze,TO_BLENDER
root=Path(tempfile.mkdtemp(prefix='temporal-smoke-'));ws=Workspace(root)
# A deterministic parametric closed ellipsoid, not a reconstructed scan asset.
vertices=[];faces=[]
for j in range(1,12):
 for i in range(24):
  phi=np.pi*j/12;theta=2*np.pi*i/24;vertices.append([np.sin(phi)*np.cos(theta)*.5,np.sin(phi)*np.sin(theta)*.3,np.cos(phi)*.8+1])
for j in range(10):
 for i in range(24):faces.append([j*24+i,j*24+(i+1)%24,(j+1)*24+(i+1)%24,(j+1)*24+i])
vertices.extend([[0,0,1.8],[0,0,.2]])
for i in range(24):faces.extend([[264,i,(i+1)%24],[265,240+(i+1)%24,240+i]])
v=np.array(vertices);frames=[]
pose=np.zeros((33,3));pose[0]=[0,0,1.8]
for idx,point in {11:[-.3,0,1.5],12:[.3,0,1.5],13:[-.6,0,1.4],14:[.6,0,1.4],15:[-.9,0,1.3],16:[.9,0,1.3],23:[-.2,0,1],24:[.2,0,1],25:[-.2,0,.55],26:[.2,0,.55],27:[-.2,0,.1],28:[.2,0,.1],31:[-.2,-.2,.05],32:[.2,-.2,.05]}.items():pose[idx]=point
for i in range(3):
 p=f'objects/person/{i}.ply';write_ply(ws.path('evidence/reconstruction/'+p),(v+[i*.2,0,0])@TO_BLENDER,np.zeros_like(v))
 bent=pose.copy();angle=i*.04;vfore=bent[16]-bent[14];bent[16]=bent[14]+np.array([np.cos(angle)*vfore[0]-np.sin(angle)*vfore[2],vfore[1],np.sin(angle)*vfore[0]+np.cos(angle)*vfore[2]])
 pp=f'objects/person/{i}-pose.json';ws.path('evidence/reconstruction/'+pp).write_text(json.dumps({'joints':((bent+[i*.2,0,0])@TO_BLENDER).tolist()}))
 frames.append({'frame_index':i,'time_seconds':i/2,'path':p,'pose':pp})
m={'coordinates':'glTF-compatible world axes','units':'synthetic','frames':[{'time_seconds':0}],
   'objects':[{'id':'person','label':'person','frames':frames,'representative_frame':0}]}
ws.path('evidence/reconstruction/manifest.json').write_text(json.dumps(m));report=analyze(ws,'person');assert report['registration_passed']
config={'vertices':vertices,'faces':faces,'report':report['path']};ws.path('work/fixture.json').write_text(json.dumps(config))
module=Path(__file__).resolve().parents[1]/'src/spatial_harness'
script="""
import bpy,json,sys
from pathlib import Path
sys.path.insert(0,MODULE)
import temporal_blender as temporal
import numpy as np
from reconstruction.geometry import write_ply
from reconstruction.motion import TO_BLENDER
root=Path(ROOT);f=json.loads((root/'work/fixture.json').read_text())
for mode in ['rigid','deform','skeleton']:
 bpy.ops.wm.read_factory_settings(use_empty=True)
 mesh=bpy.data.meshes.new('BodyMesh');mesh.from_pydata(f['vertices'],[],f['faces']);mesh.update()
 o=bpy.data.objects.new('Body',mesh);bpy.context.collection.objects.link(o)
 plan=dict(parts=['Body'],object_id='person',mode=mode,fps=24,report=f['report'],root_name='Motion',result='work/'+mode+'-binding.json',validation='work/'+mode+'-validation.json')
 if mode=='deform':
  pts=np.array(f['vertices']);pts[:,2]=1+(pts[:,2]-1)*1.06;pts[:,0]+=.4
  write_ply(root/'evidence/reconstruction/objects/person/2.ply',pts@TO_BLENDER,np.zeros_like(pts))
 temporal.bind(root,plan)
 if mode=='deform':
  key=mesh.shape_keys.key_blocks[-1];assert max((a.co-b.co).length for a,b in zip(key.data,mesh.vertices))>.005
  pts=np.array(f['vertices'])+[.4,0,0];write_ply(root/'evidence/reconstruction/objects/person/2.ply',pts@TO_BLENDER,np.zeros_like(pts))
 assert len(mesh.vertices)==len(f['vertices'])
 if mode=='deform':assert len(mesh.shape_keys.key_blocks)==4
 if mode=='skeleton':assert len(bpy.data.objects['Motion'].data.bones)==12
 bpy.context.scene.frame_set(25);dg=bpy.context.evaluated_depsgraph_get();ev=o.evaluated_get(dg);em=ev.to_mesh()
 xs=[(ev.matrix_world@v.co).x for v in em.vertices];ev.to_mesh_clear()
 assert abs(sum(xs)/len(xs)-.4)<.02,(mode,sum(xs)/len(xs))
 validation=temporal.validate(root,plan);assert validation['sampling_check_passed'],(mode,validation)
 bpy.ops.wm.save_as_mainfile(filepath=str(root/'work'/ (mode+'.blend')))
 bpy.ops.export_scene.gltf(filepath=str(root/'work'/(mode+'.glb')),export_format='GLB',export_animations=True)
 print('PASS',mode)
""".replace('MODULE',repr(str(module))).replace('ROOT',repr(str(root)))
ws.path('work/smoke.py').write_text(script)
run=subprocess.run([*blender_command(os.environ['BLENDER_BIN']),'--factory-startup','--python-exit-code','1','--python',str(ws.path('work/smoke.py'))],capture_output=True,text=True,timeout=180)
ws.path('logs/blender.txt').write_text(run.stdout+run.stderr)
if run.returncode:print((run.stdout+run.stderr)[-5000:]);raise SystemExit(run.returncode)
for mode in ['rigid','deform','skeleton']:
 raw=ws.path('work/'+mode+'.glb').read_bytes();length=struct.unpack_from('<I',raw,12)[0];g=json.loads(raw[20:20+length]);assert g.get('animations'),mode
 if mode=='skeleton':assert g.get('skins')
 if mode=='deform':assert any(p.get('targets') for mesh in g['meshes'] for p in mesh['primitives'])
print('PASS: rigid, morph and skeleton animation evaluated in Blender, preserved topology, per-frame checks, animated GLB exports. Synthetic fixture only.')
print(root)

# Exercise the same MCP-facing workflow used by the product, with rollback guards.
import asyncio
from spatial_harness.blender.blender_session import request,stop
from spatial_harness.previs.temporal_workflow import TemporalWorkflow
async def workflow_test():
 async def call(action,**kw):return await asyncio.to_thread(request,ws,os.environ['BLENDER_BIN'],action,**kw)
 code="import bpy,json\nfrom pathlib import Path\nf=json.loads(Path("+repr(str(ws.path('work/fixture.json')))+").read_text())\nm=bpy.data.meshes.new('BodyMesh');m.from_pydata(f['vertices'],[],f['faces']);m.update()\no=bpy.data.objects.new('Body',m);bpy.context.collection.objects.link(o)\n"
 ws.path('work/create.py').write_text(code)
 r=await call('execute',script='work/create.py',allowed_objects=['Body'],render=False);assert r['ok'],r
 await call('grounded_begin',editable_objects=['Body'],requirements=[{'kind':'exists','object':'Missing','evidence':'Synthetic missing-object guard test'}])
 workflow=TemporalWorkflow(ws,call)
 failed=await workflow.begin_scene_animation();assert not failed['ok'] and ws.path('work/grounded-contract.json').exists(),failed
 await call('grounded_begin',editable_objects=['Body'],requirements=[{'kind':'exists','object':'Body','evidence':'Synthetic object presence'}])
 r=await workflow.begin_scene_animation();assert r['ok'] and not ws.path('work/grounded-contract.json').exists(),r
 assert list(ws.path('work/motion').glob('static-contract-*.json'))
 r=await workflow.animate_scene_object('person',['Body'],'rigid');assert r['ok'],r
 r=await workflow.validate_scene_motion('person');assert r['ok'] and r['sampling_check_passed'] and len(r['previews'])==3,r
 r=await workflow.inspect_animation_stability(['Body']);assert r['ok'] and r['structural_passed'] and r['sample_count']==49,r
 assert ws.path('work/scene.glb').exists();print('PASS: product tool workflow, failed static-contract guard, successful archive transition, scoped animation execution and 3 temporal previews')
try:asyncio.run(workflow_test())
finally:stop(ws)
