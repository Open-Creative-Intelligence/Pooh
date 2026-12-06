# Running native sculpt brushes in background Blender

How to make real native brush strokes (Grab, Draw, Clay Strips, Draw Sharp, Smooth, …) from a script and know they did
what was intended. This workflow uses Blender's brush-asset API. Calibrate the current installation before relying
on brush parameters. If the required API is unavailable, report native sculpt as unavailable for that environment.

## Use the helper

`scripts/sculpt_strokes.py` implements every condition below. In the workbench's Blender session:

```python
exec(open('evidence/pooh-skill/scripts/sculpt_strokes.py').read())
rec = stroke('Palm', [p1, p2, p3], brush='clay strips', radius=0.012, strength=0.15, direction='ADD',
             protect='keep_edges')          # vertex group name or indices
```

- Brushes by short name: draw, draw sharp, clay, clay strips, layer, inflate, blob, crease, smooth, flatten, fill,
  scrape, pinch, grab, elastic grab, snake hook, thumb, nudge, pose, relax (or any exact Essentials brush name).
- `radius` is in world units; points are world positions in stroke order, snapped onto the surface.
- Grab-type brushes take `grab_offset` (world vector). They move the surface in the screen plane, so a pull mostly
  along the surface normal does little; use draw/inflate for in/out.
- For hand geometry:
  - **Check the orientation first.** A wrong pose (palms facing forward when the photo has them facing the thighs)
    is the largest form error and no brush fixes it: rotate the part about its joint, then sculpt.
  - **Apply non-uniform object scale before sculpting** (bake it into the mesh, object scale 1). Parts built as
    squashed spheres (5:1) make brush radius and Grab unpredictable.
  - **Pick stroke points where the surface is open and parallel to the pull.** A point on a rounded tip faces the
    pull; a long path over a curved surface cannot be seen from one direction. The helper refuses such strokes
    (`problems` says why); use a shorter path or another point.
  - **Grab can catch nothing as the first stroke on a thin part** (cause not found). Lengthen with Draw ADD at the
    tip (it pushes along the downward normal), then smooth the tip locally; Draw alone leaves it pointed.
  - Low-poly primitive parts (≈360-vertex spheres) limit what brushes can reach: they give longer, thinner blobs,
    not fingers. Say so in the report instead of claiming a finished hand.
- The record has `moved`, `max_displacement`, `protected_max_displacement`, `ok` and `problems`; a stroke that moves
  protected vertices is undone (base mesh; with Multires, roll back the checkpoint). Verify that the object returns
  to its exact transform and that other objects remain unchanged after each stroke.

## Calibrate first

Run `scripts/calibrate_native_sculpt.py` in a fresh process before relying on brush parameters:

```sh
"$BLENDER_BIN" --background --factory-startup --python scripts/calibrate_native_sculpt.py -- <out.json>
```

Run the command from the Skill root. The [calibration script](../../scripts/calibrate_native_sculpt.py) strokes a scaled
sphere at two radii and checks the center and extent of the change. Calibration checks brush behavior; inspect the
current candidate's shape separately, including protected regions, and record the Blender version and actual results.

## Required conditions

1. **Context and undo.** Inside a `VIEW_3D` area / `WINDOW` region context override, call `bpy.ops.ed.undo_push()`
   before entering Sculpt mode; background strokes without an initialized undo stack can crash. Return to Object mode
   afterwards and read the real geometry.
2. **Unified settings.** After activating an Essentials brush, turn off
   `tool_settings.unified_paint_settings.use_unified_size` and `use_unified_strength` (or set the unified values on
   purpose). Otherwise the unified values can override `brush.strength` and `brush.unprojected_radius`. Record both
   sets of values and check the actual displacement.
3. **Radius.** Set the screen `size` first, then `use_locked_size='SCENE'` and the scene radius; changing `size` again
   changes the scene radius. Check the affected region in both local and world coordinates when object scale is
   present. Use the calibration output to establish radius behaviour in the current installation.
4. **Where the stroke lands.** Passing `location` does not place the stroke; background strokes follow the `mouse`
   screen projection. Changing only `region_3d.view_rotation` can leave a stale matrix. Keep the viewport matrix,
   temporarily orient the object to the view, project the real surface hit to the mouse position, and restore the
   object matrix afterwards. Check that projection and hit agree.
5. **Hit the right surface.** Raycast (BVH) the visible side of the actual mesh; check sampling density. Protect separate
   islands (eyeballs), thin walls and back faces with a sculpt mask or connected-island protection: being close on
   screen does not mean being the same editable surface. Rebuild the spatial index after each change.
6. **Brush parameters differ.** `direction` enums are not the same for every brush (Grab has no ADD/SUBTRACT). After
   switching brushes, check which parameters apply; do not reuse uncalibrated pressure or repeat counts across brushes.
7. **Small test, then batch.** Before batches, check the change's centre, extent, maximum displacement and that unselected
   regions did not move. If a stroke is too strong, stop and redo from the last checkpoint. `FINISHED` only means the
   operator ran.
8. **Stages.** Compare base, large-form and refined geometry with fixed camera and light, and re-import the export.
   "The brush ran" and "the shape is right" are separate conclusions.

## Strength is not total displacement

Overlapping samples, repeated strokes, mesh density, object scale and radius all add up; dense sampling is not a
harmless "smoother" setting.

- Measure maximum and percentile displacement, protected-region displacement, a section, and a fixed-camera render
  after a short stroke. Compare different strengths and repeat counts on disposable copies of the current mesh.
- On overshoot, restore the saved state and retry with lower strength or fewer repeats. Inspect protected creases
  before and after any smoothing; record feature loss instead of assuming that a smoother surface is an improvement.
- Smooth the transitions; protect creases, eyelids, silhouettes and joints. A global smooth after Draw Sharp removes the
  detail it just made.
- Do not add fine lines to a wrong form. If the local mesh is too coarse, subdivide or retopologize first, then rebuild
  regions and vertex correspondence.

## Multires

- Sculpt displacement lives in the Multires levels: `object.data.vertices` misses it. Compare evaluated meshes at the
  same level; vertex counts differ between levels, so do not diff by index across levels.
- Changing the working view means changing both the ray direction and the object-to-view projection; changing only the
  ray lands strokes on the wrong face.
- Restoring a mesh datablock copy rolls back Multires displacement only. When modifiers, materials or transforms also
  changed, save a full .blend checkpoint.
- After lowering a level to fix large forms and returning up, compare local detail, silhouette and feature positions
  again; a valid level count does not mean the detail survived.
- Verify Sculpt Base Mesh, reprojection, rebuilding levels, and baking separately on the current asset when needed.

## Report

Per stroke group: object, region, brush, radius, strength, view/side, stroke path, changed vertices and the maximum
change inside protected regions. Say which shapes came from native strokes and which from scripted vertex edits; never
describe a scripted edit as a native brush.
