import asyncio,json,os,sys,tempfile
from pathlib import Path
r=Path(__file__).resolve().parents[2];sys.path.insert(0,str(r/'spatial-harness/src'));os.environ.setdefault('BLENDER_BIN',str(r/'work/blender36/Blender/Blender.app/Contents/MacOS/Blender'))
from spatial_harness.core import Workspace
from spatial_harness.tools import local_tools
ws=Workspace(tempfile.mkdtemp(prefix='progressive-modeling-smoke-'));ws.path('evidence/feedback.json').write_text('{}');tools={t.__name__:t for t in local_tools(ws)}
async def step(a,stage,code):
 p='work/'+a+'_'+stage+'.py';ws.path(p).write_text(code);result=await tools['execute_modeling_step'](a,stage,p,'Local synthetic integration test; not scene fidelity evaluation');assert result['ok'],result;print(a,stage,'ok',flush=True)
async def main():
 p=tools['plan_scene_build']([{'id':'figure','parts':['Figure'],'sculpt':True,'criteria':'synthetic sculpt test'},{'id':'ground','parts':['Ground'],'criteria':'synthetic support test'}],['KeyLight']);assert p['ok'],p
 await step('scene','layout',"import bpy\nbpy.ops.mesh.primitive_uv_sphere_add(segments=32,ring_count=16,location=(0,0,1.2))\nbpy.context.object.name='Figure'\nbpy.ops.mesh.primitive_cube_add(size=1,location=(0,0,-.1))\no=bpy.context.object;o.name='Ground';o.scale=(4,4,.1)\nbpy.ops.object.light_add(type='AREA',location=(0,-3,5));bpy.context.object.name='KeyLight';bpy.context.object.data.energy=500")
 await step('figure','blockout',"import bpy\nbpy.data.objects['Figure'].scale=(.6,.5,1.1)")
 await step('ground','blockout',"import bpy\nbpy.data.objects['Ground'].scale.x=4.2")
 await step('figure','modeling',"import bpy\no=bpy.data.objects['Figure'];bpy.context.view_layer.objects.active=o;m=o.modifiers.new('SculptTopology','SUBSURF');m.levels=1;bpy.ops.object.modifier_apply(modifier=m.name)")
 before=json.loads(ws.path('work/scene-index.json').read_text());before={o['name']:o for o in before['objects']}
 for op in ('inflate','smooth','crease','inflate'):
  result=await tools['sculpt_mesh']('figure','Figure',[.55,0,1.2],.7,.06,op,2,'Test real vertex deformation');assert result['ok'],result
 after=json.loads(ws.path('work/scene-index.json').read_text());after={o['name']:o for o in after['objects']}
 assert before['Figure']['geometry_hash']!=after['Figure']['geometry_hash']
 assert before['Ground']['geometry_hash']==after['Ground']['geometry_hash']
 await step('figure','materials',"import bpy\nm=bpy.data.materials.new('Bronze');m.use_nodes=True;m.diffuse_color=(.2,.15,.08,1);bpy.data.objects['Figure'].data.materials.append(m)")
 await step('ground','modeling',"import bpy\no=bpy.data.objects['Ground'];m=o.modifiers.new('Bevel','BEVEL');m.width=.03;m.segments=2")
 await step('ground','materials',"import bpy\nm=bpy.data.materials.new('GroundMat');m.diffuse_color=(.3,.3,.3,1);bpy.data.objects['Ground'].data.materials.append(m)")
 check=await tools['check_scene_build']();assert not check['ok'] and 'scene:assembly' in check['remaining']
 await step('scene','assembly',"import bpy\nbpy.data.objects['KeyLight'].data.energy=700")
 check=await tools['check_scene_build']();assert check['ok'],check
 ws.path('verification.json').write_text(json.dumps({'workflow':check,'sculpt_changes_real_vertices':True,'other_object_unchanged':True,'more_than_three_sculpt_steps':True,'paid_model_calls':0},indent=2))
 print(json.dumps(check),flush=True)
asyncio.run(main())
