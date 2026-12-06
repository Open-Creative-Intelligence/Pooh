"""Run with Blender --background --python; isolated scene, zero model calls."""
import sys,tempfile,json
from pathlib import Path
import numpy as np
import bpy
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))
from spatial_harness.blender.geometry_blender import workflow_check
from spatial_harness.scene.geometry_gate import regression
root=Path(tempfile.mkdtemp(prefix='geometry-gate-'))
for name in ('work','evidence/sparse/0','evidence/depths'): (root/name).mkdir(parents=True,exist_ok=True)
(root/'evidence/sparse/0/cameras.txt').write_text('1 PINHOLE 240 240 100 100 120 120\n')
(root/'evidence/sparse/0/images.txt').write_text('1 1 0 0 0 0 0 0 1 a.jpg\n\n2 1 0 0 0 -0.1 0 0 1 b.jpg\n\n')
(root/'evidence/feedback.json').write_text(json.dumps({'references':[{'id':n,'name':n+'.jpg','path':'evidence/'+n+'.jpg'} for n in ('a','b')]}))
for n in ('a','b'):
    (root/('evidence/'+n+'.jpg')).write_bytes(b'synthetic-not-rendered')
    np.save(root/('evidence/depths/'+n+'.npy'),np.full((240,240),5.,dtype=np.float32))
x,y=np.meshgrid(np.linspace(-5,5,30),np.linspace(-5,5,30));xyz=np.column_stack((x.ravel(),y.ravel(),np.full(x.size,5))).astype('<f4')
with (root/'evidence/reference.ply').open('wb') as f:
    f.write(f'ply\nformat binary_little_endian 1.0\nelement vertex {len(xyz)}\nproperty float x\nproperty float y\nproperty float z\nend_header\n'.encode());f.write(xyz.tobytes())
bpy.ops.object.select_all(action='SELECT');bpy.ops.object.delete(use_global=False)
bpy.ops.mesh.primitive_plane_add(size=30,location=(0,0,5));plane=bpy.context.object
bpy.context.view_layer.update()
good=workflow_check(root);assert good['verified'],good
plane.location.z=6;bpy.context.view_layer.update()
bad=workflow_check(root);assert not bad['verified'],bad
assert regression(good,bad)
assert good['regions'] and len(good['regions'])==18
assert not list((root/'work').glob('*.png'))
print('GEOMETRY_GATE_SMOKE_OK',json.dumps({'regions':18,'aligned_pass':True,'misaligned_rejected':True,'render_calls':0,'model_calls':0,'root':str(root)}))
