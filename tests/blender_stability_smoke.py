"""Run with Blender --background --python-exit-code 1 --python this_file."""
import json
import sys
from pathlib import Path
import bpy
import numpy as np
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))
from spatial_harness.blender.stable_animation_blender import create_rig
from spatial_harness.blender.animation_stability_blender import inspect

bpy.ops.wm.read_factory_settings(use_empty=True)
scene=bpy.context.scene;scene.render.fps=24;scene.frame_start=1;scene.frame_end=25
angles=np.deg2rad([0,120,240,359,361])
points=[]
for i,a in enumerate(angles):
    root=np.array([i*.2,0,0]);elbow=root+np.array([np.sin(a),np.cos(a),0])*(1+i*.05)
    points.append([root,elbow,elbow+np.array([0,0,1+i*.03])])
bones=[('upper',0,1,None),('lower',1,2,'upper')];frames=[1,7,13,19,25]
rig,report=create_rig('Stable',points,bones,frames)
for i,f in enumerate(frames):
    scene.frame_set(f)
    pb=rig.pose.bones['upper'];direction=np.array(pb.tail-pb.head);direction/=np.linalg.norm(direction)
    np.testing.assert_allclose(direction,[np.sin(angles[i]),np.cos(angles[i]),0],atol=1e-5)
    np.testing.assert_allclose(pb.head,points[i][0],atol=1e-5)
for frame in np.arange(1,25.01,.5):
    scene.frame_set(int(frame),subframe=frame%1)
    for name,_,_,_ in bones:
        pb=rig.pose.bones[name]
        assert abs((pb.tail-pb.head).length-report['lengths'][name])<1e-5,(frame,name,(pb.tail-pb.head).length,report['lengths'][name],list(pb.scale))
    assert (rig.pose.bones['lower'].head-rig.pose.bones['upper'].tail).length<1e-6
scene.frame_set(3,subframe=.375)
audit=inspect(['Stable'],1,25,24)
assert audit['structural_passed'] and not audit['counts'],audit
assert scene.frame_current==3 and scene.frame_subframe==.375
cut,unused=create_rig('Cut',points[:2],bones,[1,7],break_before=[1])
scene.frame_set(6,subframe=.5)
np.testing.assert_allclose(cut.pose.bones['upper'].head,points[0][0],atol=1e-5)
# A malformed authored animation between sparse evidence samples must be found.
bad=bpy.data.objects.new('SizeSpike',None);scene.collection.objects.link(bad)
for f,v in [(1,1),(2,1.4),(3,1)]:
    bad.scale=(v,v,v);bad.keyframe_insert('scale',frame=f)
bad_audit=inspect(['SizeSpike'],1,3,24)
assert bad_audit['counts']['scale_change']>0 and bad_audit['needs_review']
assert bad_audit['structural_passed'] # warning requires source review, not a hard speed/size gate
missing=inspect(['Missing'],1,3,24);assert not missing['structural_passed']
bounded=inspect(['Stable'],1,25,24,max_samples=3);assert not bounded['sampling_complete'] and not bounded['structural_passed']
print(json.dumps({'passed':True,'source_length_variation':.2,'fixed_length_error_max':'<1e-5',
    'frames_and_half_frames':49,'preserved_120_degree_actions':True,'detected_size_spike':True,
    'endpoint_residual_max':report['endpoint_residual_max'],'motion_verified':False}))
