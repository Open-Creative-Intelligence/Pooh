"""Run explicitly with BLENDER_BIN; no model/API calls."""
import asyncio,tempfile,json
from spatial_harness.core import Workspace
from spatial_harness.agent.native_agent import NativeTools
from spatial_harness.blender.blender_session import stop
async def main():
 with tempfile.TemporaryDirectory() as d:
  w=Workspace(d);w.path('evidence/brief.json').write_text('{"output_profile":"white_model"}');w.path('evidence/feedback.json').write_text('{}')
  k=NativeTools(w)
  try:
   r=await k.apply_edit('import bpy\nbpy.ops.mesh.primitive_cube_add(size=2)\nbpy.context.object.name="TestWall"\n',[])
   assert r['ok'],r
   assert all(w.path('work/'+n).exists() for n in ['scene.blend','scene.glb','scene.png'])
   assert k.edits==1
   assert not k.finish_candidate('unverified')['ok']
   k.images.clear()
   assert k.finish_candidate('Geometry not calibrated')['quality_verified'] is False
   before=w.path('work/scene.blend').read_bytes()
   r=await k.apply_edit('import bpy\nbpy.data.objects["TestWall"].location.x=999\nraise ValueError("smoke failure")\n',[])
   assert not r['ok'] and r['rolled_back'],r
   assert w.path('work/scene.blend').read_bytes()==before
   print('PASS: actual Blender edit/export/render, unverified geometry, preview gate, exact file rollback; zero API calls')
  finally:stop(w)
asyncio.run(main())
