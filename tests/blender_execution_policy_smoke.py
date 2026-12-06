"""Real IPC test, no model calls; isolated workspace."""
import tempfile,os,json
from spatial_harness.core import Workspace
from spatial_harness.blender.blender_session import request,stop
ws=Workspace(tempfile.mkdtemp(prefix='execution-policy-'));exe=os.environ['BLENDER_BIN']
def call(action,**kwargs):return request(ws,exe,action,**kwargs)
try:
 ws.path('work/make.py').write_text("import bpy\nbpy.ops.mesh.primitive_cube_add(size=1)\nbpy.context.object.name='TestCube'")
 assert call('execute',script='work/make.py',render=False)['ok']
 paths=['work/scene.blend','work/scene.glb'];before={p:ws.path(p).read_bytes() for p in paths}
 ws.path('work/probe.py').write_text("from pathlib import Path\nPath('work/probe.txt').write_text('diagnostic')")
 r=call('execute',script='work/probe.py');assert r['no_scene_change'] and r['preview'] is None,r
 assert all(ws.path(p).read_bytes()==v for p,v in before.items())
 r=call('render_preview',objects=['TestCube']);assert r['ok'] and ws.path(r['preview']).is_file(),r
 assert all(ws.path(p).read_bytes()==v for p,v in before.items())
 ws.path('work/bad.py').write_text("bpy.ops.render.render(write_still=True)")
 r=call('execute',script='work/bad.py');assert not r['ok'] and 'render_scene_preview' in r['error'],r
 assert all(ws.path(p).read_bytes()==v for p,v in before.items())
 print(json.dumps({'ok':True,'no_op_skips_export':True,'preview_preserves_assets':True,'render_error_actionable':True,'model_calls':0}))
finally:stop(ws)
