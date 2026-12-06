# Source cameras

The workbench draws where each source photo or the source video was taken, with a thumbnail. Designers click
a camera to look through it with the photo laid over the model, which is how they check proportions and
placement. Those cameras must sit in the model's own coordinates. Put them in `scene.blend`. The export tool
writes them to `work/source-cameras.json` next to `scene.glb`; do not write that file yourself.

## When

- New construction from photos or video: always, once the layout is in place. They are the cameras you
  modelled against.
- Local edits: leave existing source cameras alone. Change one only if the user asks, or if a camera was
  clearly wrong (say why in the report).

## How

One Blender camera object per source photo, in a collection named `Source Cameras`:

```python
cam = bpy.data.objects.new('SourceCam_01', bpy.data.cameras.new('SourceCam_01'))
bpy.data.collections['Source Cameras'].objects.link(cam)
cam['pooh_source'] = 'image'
cam['pooh_source_image'] = 'evidence/references/<id>.jpg'  # the `path` from evidence/diagnostic-catalog.json
cam['pooh_source_width'], cam['pooh_source_height'] = 4032, 3024  # source pixels
cam.data.sensor_fit = 'HORIZONTAL'; cam.data.sensor_width = 36
cam.data.lens = fx_pixels / width * 36   # from calibration if you have it; otherwise your estimate
```

For a video, one camera with `cam['pooh_source'] = 'video'`, animated over the scene frames. Key it on the
same clock as the model animation: Blender frame `f` is GLB time `f / fps`, and that time is the source video
time (plus the clip origin, if the evidence names one). Key every sampled frame you have a pose for; the
viewer interpolates between keys.

Pose:

- With GPU evidence (`calibration.world_to_camera` in references or the reconstruction manifest), the pose is
  given in glTF coordinates. Invert it to camera-to-world, flip the camera's Y and Z axes (OpenCV → Blender
  camera) and convert glTF → Blender (`x, -z, y`). If you rescaled or moved the evidence to build the model,
  apply the same transform to the cameras.
- Without it, place the camera where the model has to be seen from to match the photo: match the horizon,
  vanishing lines and the silhouettes of two or three large objects. Render through it and compare with the
  photo before you finish. This is an estimate; say so in the report.

Do not make a source camera the scene camera (`scene.camera`), and do not hide or delete it to clean up the
scene. Cameras must be perspective. A wrong `pooh_source` value or a path outside `evidence/` fails the export
with a message saying which camera.
