import tempfile,os,json,asyncio
from spatial_harness.core import Workspace
from spatial_harness.blender.blender_session import request,stop
from spatial_harness.scene.modeling_workflow import plan,SceneBuild
w=Workspace(tempfile.mkdtemp(prefix='white-batch-'));w.path('evidence/brief.json').write_text('{"output_profile":"white_model"}');w.path('evidence/feedback.json').write_text('{}');exe=os.environ['BLENDER_BIN']
async def call(a,**kw):return await asyncio.to_thread(request,w,exe,a,**kw)
async def test():
 plan(w,[{'id':'floor','parts':['Floor'],'criteria':'floor','construction':'Scale a unit cube into one continuous slab','parameters':{'width':4,'depth':4,'thickness':.1,'units':'synthetic_units'},'evidence':'Synthetic fixture, not a real reconstruction'}, {'id':'statue','parts':['Statue'],'criteria':'shape','sculpt':True}],[])
 w.path('work/blockout.py').write_text("import bpy\nbpy.ops.mesh.primitive_cube_add(size=1,location=(0,0,-.1));o=bpy.context.object;o.name='Floor';o.scale=(4,4,.1)\nbpy.ops.mesh.primitive_uv_sphere_add(radius=.5,location=(0,0,1));bpy.context.object.name='Statue'")
 b=SceneBuild(w,call);r=await b.execute_scene_blockout('work/blockout.py','Synthetic geometry for integration test');assert r['ok'],r
 d=json.loads(w.path('work/scene-build.json').read_text());assert all(o['completed']==['blockout'] for o in d['objects']);assert d['layout'];assert 'materials' not in str([o['stages'] for o in d['objects']]);assert not (await b.check_scene_build())['ok']
 from spatial_harness.scene.scene_program import report
 program=report(w);assert program['source_integrity_verified'] and program['declared_parts_present'];assert program['objects'][0]['design']['parameters']['width']==4
 assert program['objects'][0]['shared_scene_steps']==[1];assert program['remaining'];assert not program['geometry_verified']
 print('PASS: real Blender batch blockout, neutral white assets, object-to-source index with valid hashes; unfinished modeling/sculpt remains explicit; no model calls')
try:asyncio.run(test())
finally:stop(w)
