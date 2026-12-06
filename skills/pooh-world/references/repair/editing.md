# Editing and screenshot feedback

## When the user explicitly asks to sculpt a part

This optional workflow applies to an explicit local sculpt request on an existing mesh. General refinement, retopology, camera, blocking, pose and timing edits use the appropriate operation under [Select the modification layer](#select-the-modification-layer); they do not require brush strokes. For a requested sculpt edit:

1. **Edit the existing mesh in place with native brushes.** Use `scripts/sculpt_strokes.py`
   (`exec(open('evidence/pooh-skill/scripts/sculpt_strokes.py').read())`, then `stroke(object, points, brush=...,
   radius=..., strength=...)`). It handles the 3D-view context, brush settings and orientation, and reports what moved.
   Follow the order in [organic forms](../sculpt/per-object-native-sculpt-refinement.md#organic-forms-order-of-work):
   large form first, then volume, then lines and local smoothing, checking after each stroke group.
2. **Never delete and rebuild the mesh to "sculpt" it** (no `mesh.from_pydata` replacement of `obj.data`, no new tubes
   or primitives in its place). If the part's topology truly cannot express the target, say so, propose rebuilding it
   as a separate step, and keep the original.
3. The detail level the user picked (e.g. Structure 50/100) sets how far to take the whole scene; it is not a reason to skip
   sculpting when the user explicitly asks for it.
4. Take stroke positions from the painted triangles ([Painted selections](#painted-selections-surface-brush)) and the
   linked photo boxes (`visual_annotations` items with `for_selection`). If `mark` is empty but annotations carry
   `for_selection`, treat those objects as the intended scope and say so.
5. A record with `ok: false` is a failed stroke: adjust radius/strength/points and retry; do not report it as done. In
   the report, list per object the strokes, brushes, vertices moved and the largest change.
6. **The workbench checks the result.** After the job it measures each selected object's real mesh change since its
   first stroke; anything under 2 % of the object's size (a token stroke, or a stroke blended back afterwards) is sent
   back to you, and fails the job if it stays that way. Objects painted by accident that should stay as they are:
   `skip(name, reason)`; the reason is shown to the user.
7. Before the first stroke, look for a close [example](../../examples/README.md) and start from its order and strengths.

## Evidence priorities for edits

Treat the user's selected source images, video frames and boxed details as the primary visual evidence. Match visible outlines, proportions, layout and detail first. Use point clouds, depth and cameras to assess positions, ground contact and occlusion. Resolve conflicts by checking time, camera and registration. Use reliable spatial evidence without imposing a fixed weighting. Label unseen surfaces as inferred. Preserve objects and continuous animation outside the authorised edit scope.

## Confirm the edit object

Read the current project and version, selected object IDs, time or interval, and the user's description. Use the screenshot area to locate the work. Derive world measurements from spatial evidence. Proceed if the scene and context identify the target, and ask for clarification if ambiguity could lead to editing the wrong object.

First, record the hashes of the base scene.blend/GLB, scene script, input evidence, and timeline. Prioritize modifying parameters/local geometry for the generation script and retain independent candidates; use the existing version management API to save new versions without overwriting user edits.

For a whole-object edit, resolve the [semantic object hierarchy](../modeling/object-method-selection.md#editable-object-hierarchy-and-part-selection) first. A click on a part identifies the parent assembly. Move the root for a whole-object request and preserve the other parts during an explicitly scoped part edit. Describe any missing UI mapping.

## Select the modification layer

- Static shape or position: Modify local object shape/transform, and correct contact with support surfaces if necessary; check multi-view occlusion, background continuity, and camera projection.
- Dynamic overall trajectory, lying down, or rolling: modify the consecutive position/orientation curves of a single node and specify the time interval. Check continuity at the ends of the interval and the previous and next shots, and do not default to joint-by-joint fitting.
- Detail or Component Combination: Refine/coarse representation while maintaining overall identity, layout, and timeline. Note that the "Combination Preview" page does not re-generate editable assets; make this distinction clear.
- Camera/Synchronization Error: Check PTS, cropping/scale, intrinsic and extrinsic parameter agreements first. Do not rely on moving the model to conceal camera errors.
- Point cloud misalignment: Check coordinates and timing first; do not scale any object individually to fit the screenshot. Shared transforms must be applied to the camera, geometry, and reference layers.

When object orientation or occlusion is incorrect, follow [Object Orientation Check](../modeling/object-method-selection.md#orientation-dimensions-and-occlusion-before-refinement) to first verify semantic orientation, reliable point fitting, and overall dimensions; do not merely add details or randomly rotate components.

## Form a reviewable candidate

Preserve unrelated objects and animation. List the objects, intervals, edit layers, supporting evidence and remaining issues. Compare before-and-after renders at the same time and camera, and inspect areas outside the edit. After a successful export, show the candidate with its actual visual status, including failed or unknown checks.

Check the edit entry points and task adapters in the current installation. Verify that the workbench loads the Skill and has a configured model connection where needed. If the user asked the current assistant to do the work, keep it in that workflow and leave the workbench agent idle.

## Drag in details from the input asset

In the workbench, box an area in an original image or paused video frame and drag the resulting detail card into the 3D view. The feedback is stored in
`mark.reference_regions`, containing `reference_id`, normalized `bbox`, and `placement`.
Original video source and time read from saved reference frames; `placement.scene_time_seconds` is the scene time when placed;
They may differ; first check the timeline. `timestamp_basis=presented_frame_pts` indicates the browser-presented frame time;
`browser_current_time` is the browser playback position and cannot pretend to be an exact original frame number.

`intent=refine` applies the detail to the hit object. With `intent=add`, create a new object and use the hit surface only as a placement reference for the support
position. The support itself stays outside the scope of that action. Compare the selected area with its source image and scene to assess shape, proportions, layout, contact and occlusion.
`surface_hit`'s `point` is in glTF world coordinates, and the service-generated `blender_point` is for `(x,-z,y)`.
This is the position where the user wants to place it, not the 3D structure automatically recovered from the image. `screen_ray` only has the direction, depth unknown.
Resolve it with the camera, reliable depth or point clouds and the support surface. Ask for clarification if necessary and retain unknown depth when evidence is missing.

Multiple selections can be used as references, up to 8. Keep the source frames unchanged and modify in the new candidate within the current project.
List the actual selected areas, target objects, and uncertain positions; become the current version only after user acceptance.

## Measure—Model—Compare Views—Local Adjustments

Render from the same camera position after measuring and shaping based on current project's photos, videos, and spatial evidence. Dimensions, layout, and materials are from the current project.

1. First, check the user-selected details and complete original frame. No 3D hit does not mean no target: use the image to locate corresponding structures, and question only actual ambiguities.
2. Measure support, openings, outlines, and dimensions within the current modification scope; record sources, units, time, and shared coordinate transforms. Distinguish between measurements, visible observations, and invisible completions; do not build holes from point cloud gaps.
3. Write detailed structures: openings and boxes, slots and panels, contact relationships. Coarse blocks are just starting points; refine to match user requirements, preserving editable parts and non-target objects.
4. Reconstruct natively using the actual frame index from prepare_feedback_pair for the source/image pair; simultaneously view them with view_scene_image. compare_reference is only for reference images with compatible depth/calibration. For missing calibration, use render_scene_preview for a clear non-cross-camera check, avoiding repeated calls to the checker without COLMAP and not claiming pixel alignment.
5. Object: None, Image Region/Time: None, Actual Difference: None, Proposed Modification: None, Counterargument: None. Prioritize fixing visible differences that matter to the user, using the point cloud for reliable depth and grounding assistance. Global misalignment should first check the camera; do not use object deformation to compensate for camera errors. Re-render after modifications and check for degradation if there are nearby viewpoints/oracle frames.
6. Single images also support visible structure modifications without forcing the generation to wait for a second image; unseen depths are preserved and inferred. Dynamic objects are additionally checked for identity, fixed size, and temporal continuity; static backgrounds do not deform with frames.
7. Deliver after meeting the detail requirements; if evidence, tools, or task budget are insufficient, retain checkable candidates and specify incomplete parts. Do not equate block placeholders, successful exports, or numerical checks with visual approval.

Actual model rules are injected by agent/visual_edit_workflow.py into the Codex/API path; the comparator only generates evidence, with visual judgment handled by the execution model, and no additional paid review model is added. Retreating without precise camera is still not precise reprojection acceptance.

## Painted selections (surface brush)

When `work/edit-context.json` has `user_surface_selection.painted_faces_path`, the user painted the
exact area on the model. Do not guess it from the screenshot:

```python
exec(open('evidence/pooh-skill/scripts/painted_faces.py').read())
painted = load('evidence/painted-faces.json')   # {object name: {'faces', 'partial', 'max_distance', 'unmatched'}}
```

- `faces`: polygons of that object's own mesh that were painted whole. Edit those, leave the rest.
- `partial`: polygons larger than the brush where only the dabs `[x, y, z, radius]` (Blender world) were
  painted. Cut that region out first (inset, knife or a local loop) and edit only the cut part.
- `unmatched > 0` or a large `max_distance`: the scene no longer matches what was painted; say so and
  fall back to bounds and `mark.samples`. Objects with `exact: false` were cut off by the size limit.
