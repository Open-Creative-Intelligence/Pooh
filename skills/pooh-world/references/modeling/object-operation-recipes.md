# Error in shot components and local correction

Locally modify stage props for static assets. Maintain topology, rigging, and temporal continuity for dynamic props. Track only objects that actually move.

Multiview reconstruction, component construction, and normal auxiliary geometric correction; refer to [Multiview Object Reconstruction Methods](multiview-object-reconstruction.md). This reference supplements construction strategies without expanding existing tool capabilities.

## Identify the cause of the error first

- Check the camera, coordinates, clipping, and scale first; don't individually sculpt to accommodate.
- Single object misaligned/sized incorrectly: Adjust the object's parameters/transformation, check the support surface and other camera positions.
- Position correct but part of the outline is too thin/thick: consider local deformation; front view cannot determine depth, must find side view.
- Outline matching but highlights/shadows are off: first resolve normals, chamfers, materials, and lighting; don't blindly add geometry.
- mask is unreliable, occluded, or defective: replace with the original image/selection, do not treat unobserved areas as model holes.

Each action log: object ID, source frame, visible error, alternative explanation, operation, parameters and units, expected improvement, check view, rollback conditions. Do not use "insufficient details" as a complete operation instruction.

## Select the operation

| Identify issues | Operations and Blender Implementation | Parameter settings and failure checks |
| --- | --- | --- |
| Furniture dimensions (length, width, height) are incorrect. | Modify parameterized section parameters, object transforms, or bmesh vertices | Multi-angle capture and reliable point cloud measurement. Do not scale through the support surface |
| Tabletop/walls are thickness-less sheets. | Solidify modifier | Estimate thickness from edge visibility. Unknown thickness marked as inferred. Check offsets, normals, and openings. |
| edges too sharp, silhouette stiff | Bevel modifier, limit edges/angles | Width based on actual rounding. Enable overlap clamp. Check for non-uniform scale and chamfer eating into fine legs |
| Missing doorway or recess | Prefer a parametric opening. For Boolean DIFFERENCE, use a closed cutter. | Check that the cutter passes all the way through where required. Inspect coplanarity and self-intersections, and preserve unrelated structures. |
| Railing, bend pipe, and chair back surface are incorrect. | curve/profile sweep or section-by-section loft | Use multi-view to determine the centerline and section, with endpoints sharing connectivity parameters with adjacent components. |
| A soft region lacks volume or a hollow | Use sculpt_mesh inflate with positive or negative strength. | Ensure adequate vertex density. Choose the centre and radius in world space, limit the operation to one object and inspect the side view. |
| local noise/spikes | sculpt_mesh smooth | minor local manipulation. Smoothing will reduce volume and cannot remove true edges. |
| A visible groove in a soft form | Use sculpt_mesh crease. | This tool depresses vertices inside a sphere and draws them together tangentially. To create a seam with sharp edges, model the section first. |
| Too few vertices or a blocky deformation | Subdivide. Use voxel remesh when an organic fusion requires it. | Remeshing changes topology and can erase thin sheets or small holes. Preserve the topology of finished assets with animation, rigging or UVs. |
| A clean base mesh is ready, with layered sculpting to be applied. | Multiresolution | First, determine the low-frequency mass. Do not perform voxel remesh at the same time; keep the base layer and the high-detail layer. |
| Fit to a reliable continuous surface | Shrinkwrap a local vertex group to the reference mesh. | Derive a reliable surface before fitting sparse points. Limit region, projection distance, direction and offset. Prevent snapping across holes. |
| Cup/container reads as a solid cylinder, opening painted black | Revolve a continuous section; or Inset the top face, Extrude inward, keep wall and base thickness | Section shows inner wall, rim, base; a closed shell has no non-manifold edges. On internal faces, remove duplicates and rebuild instead of subdividing |
| Repeated structure uneven, count hard to change | One correct source part + Array with explicit local axis, spacing, count and origin | First/last part and total span match the image; do not repeat one copy's error dozens of times |
| Mirror seam opens or edits cross the centre | Mirror with merge/clip; control points exactly on the local symmetry plane | Evaluated seam and symmetry; only for objects with evidence of symmetry, keep the photo's asymmetry |
| Whole body/head proportion wrong while details exist | Low cage, Lattice or a low Multires level for the large form | Protected detail, back side, silhouette; on local folding lower the amount or retopologize, do not carve more |
| Handle, lamp pole or rope kinks or bulges at bends | Bézier centreline + profile sweep; adjust tangents, radius, segments | Self-intersection at bends, joints, section thickness; extend or weld joints that only nearly touch |
| Browser load must drop | Decimate a preview copy only; keep the modeling source and needed structural edges | Compare silhouette, openings, joints; never treat the decimated preview as the source |
| Only the surface color/roughness is incorrect. | material or UV/mapping and texturing editing | geometrically invariant. The image shadows cannot be used as inherent colors; textures must be packable. |

Not every object needs sculpting. Walls, doors, windows, and furniture prioritize editable structure; soft objects use local sculpting. Increasing subdivision won't automatically recover missing shapes.

## Modifier order is chosen, not memorised

Compare results; these operation orders fit the stated error conditions only.

- Mirror → form control / support loops → Subdivision for symmetric curved surfaces; check the centre seam.
- Boolean → Bevel for cut edges; a large bevel can eat thin walls.
- Array → Bend to lay out, then bend; swapping changes the result. State bend axis, local axes and origin.
- Weld → Solidify for adjacent sheets that need continuous thickness; thickening first can leave internal overlaps.
- Cloth → moderate Subdivision → Solidify for simulated cloth; the simulation mesh must bend, but not at micro-texture
  resolution.
- Do not blindly Apply Transform on objects with animation, parents or world-space evidence; keep the world matrix and
  semantic origin, test one object before a batch.

## Available toolchain (verified against local API)

1. Run `prepare_scene_evidence`, then inspect the actual image with `view_scene_image`. For measurements, use `measure_scene_region` with the exact frame_index and a polygon drawn on that image.
2. Declare objects with `plan_scene_build` for object id, parts, reference_ids, construction, parameters, and criteria; set sculpt=true for objects that need sculpting. First, complete the layout and all blockout.
3. Hard surface/modifier: `write_script` write work/*.py; `execute_modeling_step(asset_id, stage, script, observations)` execute. Bevel/Solidify/Boolean/Shrinkwrap are not independent MCP tools, do not invent tool names.
4. Use the actual interface `sculpt_mesh(asset_id, object_name, center, radius, strength, operation='inflate'|'smooth'|'crease', iterations=1, observations=...)` for simple local sculpting. Ensure modeling is complete and a sculpt stage exists; center/radius/strength are in world coordinates. Radius is not in screen pixels.
5. Check the stage and object range before existing plans, and do not overwrite plans. Adhere to existing edit context for local edits. Tools manage save, render, and export; do not save/render in scripts.
6. `prepare_feedback_pair` use valid native camera/source frame; check generated reference with render. Use `render_scene_preview` and mark uncalibrated if calibration is missing. Compare to choose next action.

## Formulas for choosing operation parameters

Here is the mathematical convention for local code and workflow.

- Projection: Xc = R*Xw + t; u = fx*Xc.x/Xc.z + cx, v = fy*Xc.y/Xc.z + cy. Use consistent camera axes with positive depth. In camera coordinates, small depth displacement approximates Δx ≈ Δu*z/fx, Δy ≈ Δv*z/fy; cannot be directly treated as world displacement or determined from a single image Δz.
- Local inflate: d = ||p - c||, when d < r, w = ( 1 - ( d/r )^ 2 )^ 2, Δp = s * w * n. Normals are transformed to world space via inverse-transpose. Tools Required |s|≤ r/4. This is the upper limit for safety, not a suggestion to use the maximum value each time. Multiple displacement moves will accumulate.
- Local smoothing: Δp_local = α * w * (neighbor vertex average - p_local), α = min( 1, |s|/r). This is Laplacian smoothing, which will contract. Negative strength will not reverse smooth in this tool.
- Initial radius and step size are derived from the actual error area and scale. Do not write fixed meters across objects. Check coordinates/topology first if no valid vertices are hit, do not continuously increase the strength.
- Use 1-IoU contour error, normalized contour distance, local depth residuals, and normal angle for diagnosis. Compute visible regions separately, without fixed 70/30 weights for images and point clouds; large lighting differences make pixel RGB error unsuitable for shape error.

## A round of actual correction

For example, if the photo shows a curved backrest while the current model is straight-backed: first, check the side view to determine the arc → measure a reliable range of positions → use a section or curve to replace the backrest while keeping the legs and base → render the front and side views → check to ensure there is room for camera movement. Do not use global smoothing or merely increase the polygon count. If the side looks better but the front silhouette is worse, adjust the section parameters or revert instead of concluding with "execution successful".

Fix one major error reason at a time; render in small steps and compare to at least another visible view. Repeat until no improvement; then change error assumption or operation and add observation. Actions, parameters, scripts, before-and-after images, and unresolved items are retained for reproducibility.
