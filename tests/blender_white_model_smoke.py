import tempfile,os,json
from spatial_harness.core import Workspace
from spatial_harness.blender.blender_session import request,stop
w=Workspace(tempfile.mkdtemp(prefix='white-smoke-'));w.path('evidence/brief.json').write_text('{"output_profile":"white_model"}')
exe=os.environ['BLENDER_BIN']
def call(a,**kw):return request(w,exe,a,**kw)
try:
 w.path('work/build.py').write_text("import bpy\nbpy.ops.mesh.primitive_cube_add();bpy.context.object.name='Cube'")
 assert call('execute',script='work/build.py',render=False)['ok']
 before=w.path('work/scene.blend').read_bytes()
 req=[{'kind':'exists','object':'Cube','evidence':'synthetic'}]
 assert call('grounded_begin',editable_objects=['Cube'],requirements=req)['ok']
 w.path('work/measure.py').write_text("import bpy,json\nfrom pathlib import Path\nassert bpy.data.objects['Cube'].data.materials[0].name=='Harness_White_Model'\nbpy.data.objects['Cube'].location.x=99\nPath('work/measurement.json').write_text(json.dumps({'value':42}))\nprint('measured')")
 assert call('measure',script='work/measure.py')['ok']
 w.path('work/parents.py').write_text("""import bpy
root=bpy.data.objects['Cube']
arm=bpy.data.objects.new('arm', None)
hand=bpy.data.objects.new('hand', None)
arm.parent=root
hand.parent=arm
assert [p.name for p in hand.parent_recursive] == ['arm','Cube']
assert not root.parent_recursive
""")
 parents=call('measure',script='work/parents.py')
 assert parents['ok'], parents
 assert w.path('work/scene.blend').read_bytes()==before
 assert json.loads(w.path('work/measurement.json').read_text())['value']==42
 assert next(o for o in call('index')['objects'] if o['name']=='Cube')['location'][0]==0
 print('PASS: white material; diagnostics under contract; scene restored; evidence retained; zero model calls')
finally:stop(w)
