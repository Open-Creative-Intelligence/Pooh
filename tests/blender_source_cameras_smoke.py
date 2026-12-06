"""Real Blender check for src/spatial_harness/blender/source_cameras.py.

Run: <blender> --background --factory-startup --python tests/blender_source_cameras_smoke.py
A photo camera and an animated video camera look at a known point; the written glTF poses and intrinsics
must project that point to where Blender's own camera projection puts it."""
import json, math, sys, tempfile
from pathlib import Path
import bpy
from bpy_extras.object_utils import world_to_camera_view
from mathutils import Vector

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))
from spatial_harness.blender import source_cameras

bpy.ops.wm.read_factory_settings(use_empty=True)
scene = bpy.context.scene
scene.render.fps = 24; scene.frame_start = 1; scene.frame_end = 48
scene.render.resolution_x, scene.render.resolution_y = 1600, 900

def camera(name, kind):
    cam = bpy.data.objects.new(name, bpy.data.cameras.new(name)); scene.collection.objects.link(cam)
    cam['pooh_source'] = kind; cam.data.sensor_fit = 'HORIZONTAL'; cam.data.lens = 28
    return cam

photo = camera('SourceCam_01', 'image')
photo['pooh_source_image'] = 'evidence/references/a.jpg'
photo['pooh_source_width'], photo['pooh_source_height'] = 1600, 900
photo.location = (1, -6, 1.5)
photo.rotation_euler = (Vector((0.3, 0, 0.8)) - photo.location).to_track_quat('-Z', 'Y').to_euler()
video = camera('SourceCam_Video', 'video')
for frame, x in ((1, -3), (48, 3)):
    video.location = (x, -5, 1.2)
    video.rotation_euler = (Vector((0, 0, 0.5)) - video.location).to_track_quat('-Z', 'Y').to_euler()
    video.keyframe_insert('location', frame=frame); video.keyframe_insert('rotation_euler', frame=frame)
scene.frame_set(10)

out = Path(tempfile.mkdtemp())
assert source_cameras.write(out)
data = json.loads((out / 'source-cameras.json').read_text())
assert scene.frame_current == 10, 'frame restored'

def project(rec, point_blender):
    """Project with the written record exactly as the web viewer will (glTF camera, OpenGL axes)."""
    p = Vector((point_blender.x, point_blender.z, -point_blender.y, 1))
    m = [[*row] for row in rec['camera_to_world']]
    from mathutils import Matrix
    c = Matrix(m).inverted() @ p          # camera space: looks down -Z, +Y up
    u = rec['cx'] + rec['fx'] * (c.x / -c.z)
    v = rec['cy'] - rec['fy'] * (c.y / -c.z)
    return u / rec['width'], v / rec['height']

def blender_view(cam, point):
    q = world_to_camera_view(scene, cam, point)
    return q.x, 1 - q.y

target = Vector((0.4, 0.2, 0.9))
img = data['images'][0]
assert img['image'] == 'evidence/references/a.jpg' and img['width'] == 1600
a, b = project(img, target), blender_view(photo, target)
assert max(abs(a[0] - b[0]), abs(a[1] - b[1])) < 1e-3, (a, b)

track = data['video']['frames']
assert len(track) == 48 and abs(track[0]['time'] - 1 / 24) < 1e-4 and abs(track[-1]['time'] - 2.0) < 1e-4
scene.frame_set(30)
a, b = project(track[29], target), blender_view(video, target)
assert max(abs(a[0] - b[0]), abs(a[1] - b[1])) < 1e-3, (a, b)

for bad in ({'pooh_source': 'photo'}, {'pooh_source_image': '../secret.jpg'}):
    for k, v in bad.items(): photo[k] = v
    try:
        source_cameras.collect(); raise SystemExit('expected rejection: %s' % bad)
    except ValueError:
        pass
    photo['pooh_source'] = 'image'; photo['pooh_source_image'] = 'evidence/references/a.jpg'
for o in (photo, video): o['pooh_source'] = None; del o['pooh_source']
source_cameras.write(out)
assert not (out / 'source-cameras.json').exists(), 'stale file removed'
print('SOURCE CAMERAS OK')
