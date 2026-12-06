# Enter the editable control cage from the primitive

Use this when an object still looks assembled from spheres and cubes, the silhouette or connections remain inaccurate, or subdivision only makes the shape rounder. Phones, stone slabs, thin shells and organic forms need different construction methods. Keep primitives for genuinely cubical or spherical parts. Choose sculpting where the form calls for it.

## Choose a representation that supports the shape

Before local refinement, indicate on the original image the outlines, sections, or connections to change, as well as boundaries to preserve. Choose a control cage that expresses this difference: e.g., surface edges and midlines, height-changing cross-sectional rings, and orbits with inner walls. Do not just write "sculpt more finely."

| Visible issues | Select Operations | Protection and Failure Checks |
|---|---|---|
| The top, side, or edge profile is incorrect. | Control vertices/side profile loops. Local move or scale by connected edge distance attenuation | Fix the other side, contact points, and contour transitions. First calibrate the camera and then retopologize the mesh. |
| The two blocks, which should be continuous, appear disconnected like glued-on spheres. | Remove seam caps, establish boundary loops, bridge and adjust transition sections. | Join without welding. Merge is only used for seams that are definitely overlapping. The bridge cannot span actual gaps. Check as per the [Bridging two sections](#bridging-two-sections) instructions. |
| Eye sockets, cups, or shells have dark blocks on flat surfaces | Build the opening edge loops from photos, extrude/interpolate to form inner walls and lip thickness | Do not SAM carve holes; do not smooth across front and back walls, do not use materials instead of depth |
| Smooth the phone and the circular edge of the monument. | support edge, local chamfer, or crease. Adjust the low-poly faces and edge loops | Control the chamfer width and corners. Subdivision levels do not resolve the incorrect control cage. |
| Thin wings, cloth folds or the skull surface look stiff | Build a continuous surface first, shape vertices within a bounded region supported by the reference and use local Multires refinement where needed. | Protect the silhouette, hole rims and tips separately. Resolve low-resolution errors before adding detail. |
| local noise/bumps, with another layer of surface nearby | Restrict semantic and connected regions, protect boundaries, and then relax | Smooth may reduce volume. Check thickness, silhouette, gaps, and perspective steps without repeatedly globally smoothing. |

## Executable area selection and vertex modification

Use `scripts/local_patch_ops.py`. Operate on candidate copies; inputs are object local coordinates of the current mesh, not evaluated subdivision surfaces. First, check shared mesh data, morph keys, modifiers, and current resolution. After topology changes, rebuild vertex regions; do not reuse old indices.

1. Select `seeds` based on the current base model, visibility, and connected faces, and specify the `allowed` vertex set. `allowed` are the Agent's explicitly selected work surface vertices, and SAM's pixel mask cannot be directly used as a vertex set.
2. `connected_weights(mesh, seeds, allowed, inner, outer)` propagates along allowed mesh edges, cumulatively approximating surface distance by edge length. It does not cross unconnected neighboring surfaces, but rough/narrow edges affect the distance; it is not an exact geodesic solver and cannot automatically identify objects.
3. Use `masked_transform` to modify the outline/section, or `polish_plane` to correct planar areas. Deformations have local displacement limits. Do not pull the back of the eye socket or nearby wings together with the same Euclidean radius.
4. To remove local noise in the mesh cage, use `relax_patch(mesh, weights, protected, strength, iterations, max_step)`. It automatically fixes open/non-manifold edge endpoints, where `protected` includes outlines, edges, contacts, and thickness anchors. Using synchronous neighbor averaging, the displacement limit is relative to the call start rather than each iteration, preventing iteration counts from secretly amplifying changes.

Mathematical meaning: Local transform for `v' = v + w·clamp(Tv-v, max_step)`. Relaxation moves each position to the average of its neighboring positions on the same ring, then further by `strength·w`, and limits the total displacement from the initial position to max_step. Multiple calls may still accumulate displacement, requiring case-by-case budgeting and pre-post comparisons.

These functions directly modify vertices, not native sculpt brushes. Relaxation does not guarantee volume preservation, self-intersection prevention, or topology repair. Predicted normals can only serve as directional references in known coordinate systems, visible areas, and reliable ranges; infinite detail derivation solely along normals is invalid. High-level sculpting requires retaining correct base models and corresponding operation records, and not including tool names in reports counts as execution.

Additional constraints for these helpers:

- `weights` has one value per vertex, 0–1: 0 = does not move, 1 = fully affected. That is the opposite of some protection
  masks. Select by semantic/connected region first, then soften the edge; plain spatial distance picks up back faces.
  After a remesh old weights are invalid: map them again.
- `feather(distance, inner, outer)` gives the soft falloff; distances are in the object's local units, never a fixed
  global brush radius.
- `masked_transform` caps each vertex's move at `max_step` before weighting, which distorts a rigid move; check the
  deformation. A truly separate rigid part should get an object transform instead.
- `polish_plane` only reduces deviation along the plane normal (no tangential movement). Use it only on a plane confirmed
  by image and geometry; never across a curvature turn, a cavity wall, both sides of a thin sheet, a silhouette or a
  contact edge. Convert predicted normals into the object's local space first.
- None of these fix topology, self-intersection or a wrong camera, or decide the target shape. Record execution evidence
  as in [repair execution](../repair/repair-execution.md).

## Continuous extrusion: handles, brackets, bent joints

For a part that follows a curve between two attachments (cup handle, bracket, bent arm, pipe).

1. Define the part's local centreline, cross-section and both attachment points. Protect the wall thickness, inner
   openings and the joint area of the parts it attaches to.
2. Start from one end face and extrude step by step (`bmesh.ops.extrude_face_region`), transforming only the newly
   extruded vertices. Rotate the end section to follow the centreline; do not scale along world axes per step, which
   twists the section.
3. Keep a continuous quad band; check the inside of sharp bends for folding. Use only the new end as the next input, so
   side walls are not extruded again.
4. Fix the silhouette on the low cage first; Subdivision only smooths. Tighten edge loops near the joints so the
   subdivided part does not shrink away from what it attaches to.
5. Join into one solid only when the object really is one piece: make sure both roots overlap enough without piercing
   the inner wall, then Exact Boolean Union on a copy. Assemblies stay separate parts under one semantic root.
6. Check connected components, non-manifold edges, leftover internal faces, openings and seams in a render. Closed
   topology is one check; the shape still has to match the reference.

## Bridging two sections

When two parts should be one continuous surface but read as separate pieces stuck together.

- First check the photo: is the connection really there? Then pick the two boundary loops. In a script:
  `bmesh.ops.bridge_loops(bm, edges=boundary_edges, use_pairs=True)`. Joining objects is not bridging, and a bridge
  is an open side wall, not a closed solid.
- Inputs: both ends, both sections, which openings stay open; state assumptions where the view is occluded.
- Before: remove end caps that must not remain at the joint and check for overlapping internal faces. Equal vertex
  counts are not required, but automatic scripts should build sections whose correspondence is clear; order loops and
  their direction explicitly, and add intermediate sections where the shape needs them.
- After: check connected components, boundary edges, normals, twisting and self-intersection; cap only where the real
  object is closed.
- Twisted like a rope: fix the correspondence. Bulging: adjust the intermediate sections, do not smooth globally first.

## Convert each cycle into a specific fix

Minimum recorded: `object / region / observed error / control cage or edge loops / operation / parameters and protected points / actual displacement or topology change / same-camera before and after / other views / keep or revert`.

For a handheld prop with an incorrect contour width and tilt, adjust its overall transform and outline before building the frame and thickness. For an eye socket with an incorrect opening, adjust its cross-section, inner wall and edge-loop thickness before refining the transition.

If the target area has errors but this round only adds spheres, scales overall, increases polygons, or changes shading, re-evaluate whether the target error was actually handled. Don't fail based on operation type; decide based on actual outline, volume, openings, and connections. Mark inference when insufficient observations are available; don't fabricate back details.

## Verify mesh isolation

On a synthetic mesh, place two disconnected patches close together. Apply the deformation and relaxation to one patch with an opening boundary and protected points. Verify that the other patch, the opening boundary and the protected points stay fixed. Check that topology remains intact and invalid inputs are rejected.

If subdivision shrinks the silhouette, add support edges near the boundary whose curvature must be maintained. Bevel just the relevant edges when a local crease needs shaping. Verify Bend's reference axis and evaluated form, and measure thickness in an actual section.

When the hole edges still have hard folds, read [Edge Loop Remeshing, Smoothing, and Boundary Protection](../delivery/uv-material-export-lessons.md#hole-edge-densification-smoothing-and-local-shaping). First, distinguish between control cage issues and surface resolution issues; simple remeshing does not remove old folds, and smoothing subdivision may reduce the protected area.
