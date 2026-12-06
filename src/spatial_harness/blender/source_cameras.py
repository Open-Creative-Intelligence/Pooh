"""Write work/source-cameras.json: where the source photos / video were taken, in the model's coordinates.

Executed inside Blender next to the GLB export. A camera object is a source camera when it has the custom
property ``pooh_source`` set to one of:

  "image"   one photo; ``pooh_source_image`` is its project-relative path (evidence/...)
  "video"   the video camera; animate it over the scene frames (GLB time = frame / fps, the same clock as
            the model's animation; source video time = that time, plus the clip origin the viewer knows)

Optional ``pooh_source_width`` / ``pooh_source_height``: the source pixel size (sets the frustum shape).

Coordinates are glTF (Y up, camera looks down -Z with +Y up), so the viewer can draw them over the GLB
without conversion. The file is removed when the scene has no source cameras, so it never goes stale.
"""
import json
import math

import bpy
from mathutils import Matrix

TO_GLTF = Matrix(((1, 0, 0, 0), (0, 0, 1, 0), (0, -1, 0, 0), (0, 0, 0, 1)))  # Blender Z-up -> glTF Y-up
MAX_TRACK_FRAMES = 2400


def _matrix(obj):
    m = TO_GLTF @ obj.matrix_world
    # Drop any object scale so the pose is a pure rotation + translation.
    loc, rot, _ = m.decompose()
    m = Matrix.Translation(loc) @ rot.to_matrix().to_4x4()
    return [[round(v, 6) for v in row] for row in m]


def _intrinsics(obj):
    """Pixel intrinsics from the Blender lens, for the source size (or the render size)."""
    scene, cam = bpy.context.scene, obj.data
    width = int(obj.get('pooh_source_width') or scene.render.resolution_x)
    height = int(obj.get('pooh_source_height') or scene.render.resolution_y)
    if cam.type != 'PERSP':
        raise ValueError(f'{obj.name}: source cameras must be perspective')
    vertical = cam.sensor_fit == 'VERTICAL' or (cam.sensor_fit == 'AUTO' and height > width)
    sensor = cam.sensor_height if cam.sensor_fit == 'VERTICAL' else cam.sensor_width
    f = cam.lens / sensor * (height if vertical else width)
    return {'width': width, 'height': height, 'fx': round(f, 4), 'fy': round(f, 4),
            'cx': round(width / 2 - cam.shift_x * max(width, height), 4),
            'cy': round(height / 2 + cam.shift_y * max(width, height), 4)}


def collect(scene=None):
    scene = scene or bpy.context.scene
    images, video = [], None
    for obj in scene.objects:
        kind = obj.get('pooh_source') if obj.type == 'CAMERA' else None
        if kind == 'image':
            path = str(obj.get('pooh_source_image') or '')
            if not path.startswith('evidence/') or '..' in path.split('/'):
                raise ValueError(f'{obj.name}: pooh_source_image must be a project path under evidence/')
            images.append({'name': obj.name, 'image': path, 'camera_to_world': _matrix(obj), **_intrinsics(obj)})
        elif kind == 'video':
            if video is not None:
                raise ValueError('Only one camera can have pooh_source = "video"')
            video = obj
        elif kind is not None:
            raise ValueError(f'{obj.name}: pooh_source must be "image" or "video"')
    track = None
    if video is not None:
        fps = scene.render.fps / scene.render.fps_base
        start, end = scene.frame_start, scene.frame_end
        step = max(1, math.ceil((end - start + 1) / MAX_TRACK_FRAMES))
        current = scene.frame_current
        frames = []
        try:
            for frame in range(start, end + 1, step):
                scene.frame_set(frame)
                frames.append({'time': round(frame / fps, 5), 'camera_to_world': _matrix(video), **_intrinsics(video)})
        finally:
            scene.frame_set(current)
        track = {'name': video.name, 'frames': frames}
    images.sort(key=lambda c: c['name'])
    return {'schema': 'pooh-source-cameras-v1', 'coordinates': 'glTF Y-up, camera looks down -Z',
            'images': images, 'video': track}


def write(work_dir):
    path = work_dir / 'source-cameras.json'
    data = collect()
    if not data['images'] and not data['video']:
        path.unlink(missing_ok=True)
        return None
    tmp = path.with_suffix('.tmp')
    tmp.write_text(json.dumps(data, ensure_ascii=False))
    tmp.replace(path)
    return path
