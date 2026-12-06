"""Export a 23.976 fps animated mesh through the workbench and inspect the actual GLB clock."""
import json
import os
import struct
import tempfile

from spatial_harness.blender.blender_session import request,stop
from spatial_harness.core import Workspace

with tempfile.TemporaryDirectory() as folder:
    ws=Workspace(folder)
    try:
        ws.path('work/animate.py').write_text("""
import bpy
s=bpy.context.scene
s.render.fps=24
s.render.fps_base=1.001
s.frame_start=0
s.frame_end=24
bpy.ops.mesh.primitive_cube_add(size=.5)
subject=bpy.context.object
subject.name='Timed subject'
for f in (0,24):
    subject.location.x=f/12
    subject.keyframe_insert(data_path='location',frame=f)
s.frame_set(0)
""")
        result=request(ws,os.getenv('BLENDER_BIN','blender'),'execute',script='work/animate.py',render=False)
        assert result.get('ok'),result
        packed=ws.path('work/scene.glb').read_bytes()
        length=struct.unpack_from('<I',packed,12)[0]
        gltf=json.loads(packed[20:20+length])
        clocks=[gltf['accessors'][s['input']]['max'][0] for c in gltf['animations'] for s in c['samplers']]
        assert clocks and abs(max(clocks)-1.001)<2e-6,clocks
        print('PASS: 24 animated frames at 24/1.001 fps export with an actual GLB end time of',max(clocks))
    finally:stop(ws)
