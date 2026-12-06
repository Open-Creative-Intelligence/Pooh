"""Render one actual reconstruction frame with its estimated camera; restore scene settings."""
import hashlib,json,math
from pathlib import Path
import bpy,numpy as np
from mathutils import Matrix


def render(root,frame_index):
    root=Path(root);mp=root/'evidence/reconstruction/manifest.json';raw=mp.read_bytes();m=json.loads(raw)
    if not str(m.get('coordinates','')).startswith('glTF-compatible'):raise ValueError('Expected shared reconstruction axes')
    f=next((x for x in m['frames'] if x['index']==frame_index),None)
    if not f or not f.get('calibration'):raise ValueError('No calibrated observation at this frame; do not fabricate camera')
    c=f['calibration'];e=np.array(c['world_to_camera'],float)
    if e.shape!=(4,4) or not np.isfinite(e).all() or not np.allclose(e[3],[0,0,0,1]) or not np.allclose(e[:3,:3]@e[:3,:3].T,np.eye(3),atol=1e-3):raise ValueError('Invalid camera matrix')
    if any(not math.isfinite(c[k]) for k in ('width','height','fx','fy','cx','cy')) or min(c[k] for k in ('width','height','fx','fy'))<=0:raise ValueError('Invalid camera intrinsics')
    source=(mp.parent/f['image']).resolve()
    if not source.is_relative_to(mp.parent.resolve()) or not source.is_file():raise ValueError('Missing/unsafe source image')
    scene=bpy.context.scene;r=scene.render;t=f['time_seconds']-m['frames'][0]['time_seconds'];frame=1+t*r.fps/r.fps_base
    if not 1<=frame<=scene.frame_end+1e-5:raise ValueError('Candidate animation does not cover this timestamp')
    oldframe,oldsub=scene.frame_current,scene.frame_subframe;oldcam=scene.camera
    keys=('engine','resolution_x','resolution_y','resolution_percentage','pixel_aspect_x','pixel_aspect_y','filepath')
    old={k:getattr(r,k) for k in keys};oldformat=r.image_settings.file_format;old_samples=scene.cycles.samples;old_device=scene.cycles.device
    data=bpy.data.cameras.new('_feedback_pair');camera=bpy.data.objects.new('_feedback_pair',data);scene.collection.objects.link(camera)
    B=Matrix(((1,0,0,0),(0,0,-1,0),(0,1,0,0),(0,0,0,1)));D=Matrix.Diagonal((1,-1,-1,1))
    camera.matrix_world=B@Matrix(e.tolist()).inverted()@D
    w,h=c['width'],c['height'];fx,fy=c['fx'],c['fy'];data.sensor_fit='HORIZONTAL';data.sensor_width=36;data.lens=36*fx/w
    data.shift_x=(w/2-c['cx'])/w;data.shift_y=(c['cy']-h/2)*(fx/fy)/w;data.clip_start=.001;data.clip_end=1000
    folder=root/'work/feedback-pairs';folder.mkdir(exist_ok=True);path=folder/f'frame-{frame_index}.png'
    try:
        scene.frame_set(math.floor(frame),subframe=frame%1);scene.camera=camera;r.engine='CYCLES';scene.cycles.device='CPU';scene.cycles.samples=8
        r.resolution_x=int(w);r.resolution_y=int(h);r.resolution_percentage=min(100,max(1,int(100*960/max(w,h))))
        r.pixel_aspect_x=1;r.pixel_aspect_y=fx/fy;r.image_settings.file_format='PNG';r.filepath=str(path)
        bpy.ops.render.render(write_still=True)
    finally:
        scene.frame_set(oldframe,subframe=oldsub);scene.camera=oldcam
        for k,v in old.items():setattr(r,k,v)
        r.image_settings.file_format=oldformat;scene.cycles.samples=old_samples;scene.cycles.device=old_device
        bpy.data.objects.remove(camera,do_unlink=True);bpy.data.cameras.remove(data)
    return {'ok':True,'frame_index':frame_index,'time_seconds':f['time_seconds'],'reference':str(source.relative_to(root)),'render':str(path.relative_to(root)),'manifest_sha256':hashlib.sha256(raw).hexdigest(),'camera_basis':'same reconstruction camera and timestamp; estimated calibration, not verified alignment'}
