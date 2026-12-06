"""Real Blender integration, no model calls. Uses an isolated synthetic scene."""
import json,os,sys,tempfile
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'src'))
from spatial_harness.core import Workspace
from spatial_harness.blender.blender_session import request,stop
ws=Workspace(tempfile.mkdtemp(prefix='grounded-smoke-'))
exe=os.environ['BLENDER_BIN'];ws.path('evidence/feedback.json').write_text('{}')
def call(action,**kwargs):return request(ws,exe,action,**kwargs)
def edit(code):
    ws.path('work/test.py').write_text(code);return call('execute',script='work/test.py',render=False)
try:
    assert call('grounded_initialization')['provider_status']['vggt']=='not configured'
    result=edit("import bpy\nfrom mathutils import Vector\nbpy.ops.mesh.primitive_cube_add(size=1,location=(3,0,.5));bpy.context.object.name='Chair'\nbpy.ops.mesh.primitive_cube_add(size=1,location=(0,0,-.5));o=bpy.context.object;o.name='Floor';o.scale=(10,10,1)\nbpy.ops.object.camera_add(location=(0,-8,5));o=bpy.context.object;o.name='Camera';o.rotation_euler=(Vector((0,0,.5))-o.location).to_track_quat('-Z','Y').to_euler()")
    assert result['ok'],result
    req=[{'kind':'bounds','object':'Chair','target':[-.5,-.5,0,.5,.5,1],'tolerance':.1,'hard':False,'evidence':'Synthetic ground truth box'}, {'kind':'support','object':'Chair','other':'Floor','tolerance':.01,'evidence':'Synthetic floor top Z=0'}]
    assert call('grounded_begin',editable_objects=['Chair'],requirements=req)['ok']
    improved=edit("import bpy\nbpy.data.objects['Chair'].location.x=1")
    assert improved['ok'],improved
    digest=ws.path('work/scene.blend').read_bytes()
    bad=edit("import bpy\nbpy.data.objects['Chair'].location.x=4")
    assert not bad['ok'] and bad['rolled_back'],bad
    assert ws.path('work/scene.blend').read_bytes()==digest
    assert next(x for x in call('index')['objects'] if x['name']=='Chair')['location'][0]==1
    protected=edit("import bpy\nbpy.data.objects['Floor'].location.x=5")
    assert not protected['ok'],protected
    exhausted=edit("import bpy\nbpy.data.objects['Chair'].location.x=0")
    assert not exhausted['ok'] and 'budget' in exhausted['error'].lower(),exhausted
    # A distinct genuine objective checks successful hard constraints and camera projections.
    req2=[{'kind':'exists','object':'Chair','evidence':'Synthetic required chair'}, {'kind':'projected_bbox','object':'Chair','camera':'Camera','target':[0,0,1,1],'tolerance':1,'evidence':'Synthetic full-frame loose target'}]
    assert call('grounded_begin',editable_objects=['Chair'],requirements=req2,require_improvement=False)['ok']
    assert edit("import bpy\nbpy.data.objects['Chair'].location.x=0")['ok']
    report=call('grounded_validate');assert report['all_pass'],report
    assert report['scene_signature'] and report['contract_signature']
    out={'ok':True,'workspace':str(ws.root),'regression_rolled_back':True,'protected_object_rolled_back':True,'budget_enforced':True,'calibrated_projection_measured':True,'paid_calls':0}
    print(json.dumps(out),flush=True)
finally:stop(ws)
