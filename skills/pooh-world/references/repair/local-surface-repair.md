# Select the Blender operation from the mesh errors

for organic refinement, local connectivity, and predicting surface fit. Not all objects need to be sculpted, and more subdivision won't fix bad topology.

## Identify the error first, then choose the tool

| Issues observed | Next, we will perform the actual operations. | Review the modifications carefully. |
|---|---|---|
| Multiple sections offset or scaled in the same direction simultaneously | Fix the model and first check the clipping, projection type, camera, and scale. Save projection reference | Do not compensate for common projection errors by stretching the face or pressing the head. |
| The front view and side views of the nose and mouth/occipital shape are incorrect. | Adjust the low-poly control cage and sections. compare in various reference viewpoints | Preserve the volume without adding fine details. |
| eyelids or mouths like detachable independent components | Establish eye/mouth edge loops for continuous skin, match boundaries, and bridge them. Handle the thickness of the inner eyelid/oral cavity | Check edge loops for correspondence, twist, normals, penetration, and side silhouette. The eyeball remains as a separate object and should not be welded into the skin. |
| neck/behind the ear seam or discontinuity | Rebuild control loops at the joints. Components need to be bridged or welded for continuous surfaces. | Join only merges objects, not equal to mesh connectivity. Closure does not equal zero self-intersection. |
| Predicted depth pulls the ear or mouth into a ghost shape | Separate semantic regions and correct registration. Apply constrained Shrinkwrap only where depth is reliable. | Limit direction, distance and weight per region. Check attraction to the wrong neighbouring surface. Keep the full head out of a global fit to a separate depth map. |
| The base volume is sound, but local surfaces lack detail. | Use Multires on the clean base model to shape local areas, then return to the lower level to check proportions. | Subdivision smoothing should not be marked as carved. Actual brushes or vertex deformations should be recorded separately. |
| The materials look great but the white model doesn't match. | Unwrap the textures, fix the camera and lighting to re-examine the silhouette and structure. | Materials, reflectivity, and geometry are separately approved. |

## Common sculpting errors

Choose an operation from the observed error, then verify it on the current candidate.

| Symptom | Next operation | Check afterwards |
| --- | --- | --- |
| Eye socket, ear root or nose–mouth block in the wrong place, though its detail exists | Isolate the region, soften the protection boundary, set a pivot, then move/scale it (bounded local transform on a vertex group) | Stretching of neighbours and other views; never carve more detail to hide a misplacement |
| Surface is messy, but more Smooth would lose the facets | Decide between filling volume, cutting a bump, or flattening a local plane (Flatten/Scrape-like) | Plane projection only on confirmed near-planar areas, never the whole head |
| Uneven density after a big stretch; fine strokes crease | Check edge lengths and the representation; remesh only if needed, chosen by the thinnest structure, openings and attribute loss | Choose voxel size from the current geometry |
| A groove looks like a string of beads, or keeps deepening | Sample the path by arc length with spacing relative to the stroke width; limit the stroke's total displacement | Smaller spacing must not keep stacking the same strength |
| Editing the eye edge drags the back of the head or another thin layer | Restrict vertices by semantic region, connected surface and visibility together, then soft weights (Face Sets / masks) | A SAM pixel mask is not a Blender vertex protection set |
| Cloth folds, hair strands or ear rims look like arbitrary lines | Decide volume, root/attachment and the direction of force or growth first, then local lines | Do not copy a reference's fold pattern onto a different object |
| Right in one view, proportions suddenly wrong in another | Check focal length, crop and camera first (see the first table) | Never deform the model to make up for a wrong camera |

Preserve the identity and visible structure of the user's object.
Global symmetry, exaggerated muscles, pores or random cracks need support in the current input. Looping between low
resolution, detail and proportion checks is fine, but each round must name the error it fixed; adding subdivision,
changing lights or re-rendering is not a sculpt repair.

## The predicted surface is not directly bakeable as a truth value

Independently estimated depth, segmentation regions and camera poses require cross-view alignment checks before fusion. Check more than camera axis alignment or the median depth bias.

First, check the cross-view correspondence, occlusion, scale, clipping, and reprojected residuals for the same object. Transform normals to the same coordinate system for comparison. Only reliable areas affect the control cage; unreliably registered depths are kept as independent references, not forced to fit. Mark symmetric assumption when completing the left side by mirroring from the right.

This threshold only controls whether to merge the evidence, not to prevent displaying the candidate or continue modeling based on the image. Log limitations when evidence is insufficient; do not silently claim that native 3D constraints are effective.

## Local operation loop

1. Save current editable candidate, specify an area, reference view, and specific error.
2. Write down the selected operations and affected range: object/edge ring/vertex group, direction, scale-related displacement limits. Parameters are determined by object scale and observation error, without copying experimental values.
3. Perform a purposeful modification and save the script and pre- and post-geometry.
4. Render side-by-side comparison without textures and check at least one other reference camera angle. Without a real side, only evaluate reasonableness and cannot validate authenticity.
5. If new mesh intersections, collapses, or other viewable degradations occur, revert the change and try another method. When no benefit is gained, re-diagnose the camera/pose/proof, and do not mechanically add more strokes.

Record suggestions: `region / observed_error / evidence / operation / parameters / before / after / cross_view_regression / keep_or_revert / next_operation`. Do not fictionalize quality scores if there is no data.

## Changing local volume along normals

When a region is too thin or too full (a shoe toe, a cushion edge, a cheek).

- Thicker/thinner along the surface as a whole: `bpy.ops.transform.shrink_fatten` (moves along vertex normals, unlike
  scaling from the origin).
- Local fullness: a selection with smooth falloff weights, or explicitly `p_new = p + weight * distance * normal`. That
  is a scripted vertex edit; do not call it a native brush or proportional editing.
- Grounded or mating areas (soles, joints, edges) get weight 0, and the edge of the affected area falls off
  continuously. Check normal direction first; with non-uniform scale, say whether distances are local or world.
- Try one small step and check the section, protected-point displacement and self-intersection before going further.
  Normal offsets do not fix bad topology, and pushing out both sides of a narrow groove can make them intersect.

## Check local repair operations on a candidate

- For Project Shrinkwrap, verify that the direction, distance limit and vertex group move only the intended vertices.
- After bridging edge loops, check their correspondence, face winding and remaining boundary edges.
- Inspect the base control cage and the highest Multires level separately. Record whether any sculpt edits were applied.

Check silhouettes and intersections in the reference views separately from these operation checks.

## Mask holes and surface orientation

Check holes in a segmentation mask against the source image before turning them into geometry. A gap in the mask can be a segmentation error over a continuous surface.

- First, compare with the original image to determine if the hole is a real opening, occlusion, or mesh intersection. Do not fill holes in all objects: cup openings, handles, and open mouths must retain their supported structure.
- Repair a working mask when the original clearly shows a continuous surface omitted by segmentation. Keep the original mask, the repair difference and the reason. Verify depth validity independently in the filled area.
- Verify that the mesh is closed, at the same coordinates and scale, and a single connected shell before using signed volume to diagnose reversed normals. Inspect openings, cavities and disconnected shells separately.
- Optimize steps, different geometric candidates, render checks, and report actual visual improvements separately. Do not count a valid fix if the same result is reached after numerical convergence. Reject overall quality if contour IoU improves but the side view gets worse, and replace the representation or target.

Record numerical attempts, distinct candidates and independent visual corrections separately. An improvement in the front silhouette still needs review against the other reference views.

## Extraneous faces after Boolean refinement

Inspect non-manifold edges and unexpected openings after a Boolean. Repair the underlying intersections or cutter geometry when the defects persist after correcting face orientation.

- Save Boolean before and after candidates, check cutter closure, face orientation, tangency/co-planarity, and thin regions. Prefer fixing the cut structure when possible.
- If the target is solid and the intersection is localized to a single object, bake it separately and apply mild relaxation. Keep adjacent parts separate.
- Voxel size is chosen based on the thinnest wall, narrowest gap, and scratch scale, and at least compares the openings, engravings, contours, and volumes before and after repair. Closing the mesh does not prove the absence of self-intersections, correct shape, or printability.
- UVs, material slots, vertex groups, shape keys, and other properties cannot be assumed to fully retain after remeshing; backup and verify properties that need to be rebuilt or transferred before proceeding. Assets requiring Multires should first address base mesh topology, then enter multi-level subdivision; do not remesh existing high-level details without checking.

Compare the repaired mesh in material and white-model views. Check that small features such as lettering remain visible, and verify surface error and self-intersections separately.
