"""Two successive edits use current geometry; unrelated edits fail scope checks."""
import os
import tempfile
from spatial_harness.core import Workspace
from spatial_harness.blender.blender_session import request, stop
from spatial_harness.agent import edit_context as edit

with tempfile.TemporaryDirectory(prefix='spatial-edit-context-') as root:
    ws=Workspace(root); exe=os.environ['BLENDER_BIN']
    def execute(code):
        ws.path('work/edit.py').write_text(code)
        result=request(ws,exe,'execute',script='work/edit.py')
        assert result.get('ok'), result
        result=request(ws,exe,'index'); assert result.get('ok'),result
    try:
        execute("import bpy\nbpy.ops.object.select_all(action='SELECT');bpy.ops.object.delete(use_global=False)\nbpy.ops.mesh.primitive_cube_add();bpy.context.object.name='Chair'\nbpy.ops.mesh.primitive_cube_add(location=(5,0,0));bpy.context.object.name='Wall'")
        record={'layer':'model','mark':{'objects':[{'name':'Chair'}]}}
        edit.prepare_context(ws,record,'v1')
        execute("import bpy\nbpy.data.objects['Chair'].location.x=1")
        assert edit.validate_scope(ws)['status']=='passed',edit.validate_scope(ws)
        edit.checkpoint_state(ws,'v1'); edit.prepare_context(ws,record,'v2')
        assert edit.inspect_context(ws)['objects'][0]['location'][0]==1
        execute("import bpy\nbpy.data.objects['Chair'].location.x+=1")
        assert edit.inspect_context(ws)['objects'][0]['location'][0]==2
        assert edit.validate_scope(ws)['status']=='passed'
        execute("import bpy\nbpy.data.objects['Wall'].location.x+=1")
        assert edit.validate_scope(ws)['protected_changes']==['Wall']
        print('PASS: real Blender successive local edits, latest state and protected-wall violation; no model calls')
    finally: stop(ws)
