# Local modifications, asset updates, and continuous scenes

Select the operation based on the current error. These recipes describe Blender native workflows; validate them with the current assets and Blender version. For basic timing, IK, UV, and export, see [Reference Animation and Layout](animation-layout-course-recipes.md).

## 1. After modifying the asset, the object in the shot should still be in its original position

- **Link** is used for instances that need to update with the source asset; place the scene location in an independent instance root. **Append** creates a standalone copy that does not automatically receive source updates. Evaluate **Library Override** for local edit levels; do not directly modify linked assets into untraceable orphaned pieces.
- Save the source asset version, instance semantic ID, and local placement transform. Reopen the shot file before and after the update to compare geometry and root node world matrix; avoid having the source asset and override visible at the same time to prevent ghosting.
- Geometry sharing does not equal pose sharing. Chairs, cabinet doors, etc., still have their own identities; component selection cannot replace operations on the entire object.
- Check add-on availability, asset refresh behaviour, and browser updates in the current environment. Validate complex rig overrides separately.

On a disposable copy, change one identifiable source feature and reload the linked and overridden instances. Confirm the intended geometry update and compare each instance root world matrix before and after. Confirm that appended copies remain independent. Save comparison renders and record which asset versions were checked.

## 2. Continuous walls and curve structures: Closing does not mean defect-free

1. Prioritize shared boundaries for continuous structures; explicitly handle seams or Boolean unions for independent entities. After Boolean operations, check for degenerate faces, duplicate vertices, normals, and volume; do not approve with "non-manifold edges zero."
2. Choose a cleanup tolerance appropriate to the object's current scale. On a copy, run Merge by Distance, Dissolve Degenerate and Recalculate Normals. Check opening width, wall thickness and protected details before and after cleanup. Avoid welding at a large tolerance without a scale basis.
3. Open doors and windows through the full wall thickness while preserving the sides of the opening and the lintel. Cast test rays through the centre of the opening and through the adjoining solid wall. Give the frame, door leaf and cutter a traceable semantic root and a common coordinate convention.
4. Array + Curve clearly define axis repetition, segment length, object origin, and scaling. The integer segments of the Fit Curve may leave a trailing gap. Adjust the truncation, unit length, or quantity based on the actual curve length and end requirements, not just the modifier name.
5. evaluate geometry for end points, seams, zero-area faces, and collisions. Checking vertex-to-wall distance alone does not guarantee no penetration; side/view and proper face collision checks are needed.

Record wall volume and opening dimensions before and after cutting. Inspect the evaluated pipe endpoints, wall intersections, and opening raycasts, then render side and oblique views. Passing topology checks on individual meshes does not establish that separate objects are free of intersections.

## 3. Curve correction only affects the correct time period and channel

- Check values first for contact segment, then decide on interpolation. If adjacent keyframes have the same value, AUTO handle may still cause the curve to clamp. AUTO_CLAMPED is a candidate, while CONSTANT clearly maintains segments; the latter should not be used indiscriminately for the entire animation.
- Check subframe positions, velocities, and outlines at contact start/end sides. Do not use global smoothing to eliminate jitter while losing turns, landings, or release events.
- Loops require position/orientation closure and speed continuity. The cycle end closure key should be placed after the last frame of playback to avoid pauses from repeatedly displaying the same pose. The video should not be forced to close if it is not cyclic.
- **Pose Breakdown** only mixes poses for selected controllers and specified channels before and after. Record protected translation, scaling, and matrices of unselected controllers first, validate the protected range after, then insert necessary keyframes. Mixing ratio is not “body accuracy”.
- Mirroring poses requires clear left-right naming, rest pose of the bones, and alignment of local axes with the mirror plane. Simple symmetric bone chain passing does not mean that any IK, constraints, or asymmetric characters can be directly flipped. Check hand and foot directions, elbow and knee bends, and contact points.

Sample contact intervals and loop seams at frames and subframes. Compare overshoot, hold drift, and velocity on both sides of each boundary before and after editing handles. Record the sampling interval and scene-specific tolerances with the result.

After Pose Breakdown or mirrored paste, compare protected channels and unselected bone transforms with the saved values. Check the resulting pose on the actual rig, including IK constraints and asymmetric geometry.

## 4. Local mesh modifications: Ensure the selected area is indeed local first

- Proportional editing may displace connected parts together on the same object. Use Connected range or explicit vertex groups/masks when protecting other parts; topological connectivity does not imply semantic identity, so protect areas as needed.
- Enter Edit Mode, clear the actual selection, then set the vertex/edge/face selection mode and target selection, and assert the selected element set. Writing `vertex.select` only in Object Mode may be re-expanded by previous face/edge selections.
- Record vertex positions and boundaries before, quantize target displacement, protect area maximum displacement, face flips, thickness, and mesh intersections after, then re-render. Proportional editing is not a native sculpt brush and does not replace subsequent topology retopology.

On a disposable copy, compare the selected element set and protected-region displacement with Connected enabled and disabled. Confirm that the target patch changes while protected parts remain within the declared tolerance. Inspect thickness, topology, and comparison renders after the edit.

## 5. Preview creation and reconstruction evidence separately

Create shots that adjust character position, prop scale, action rhythm, camera shake, and dwell time as needed. When rebuilding, record camera orientation, source PTS, object scale, static background, and identity. Distinguish between preview dropped frames and actual output dropped frames.

Only animate the subjects that require it; don't add bones to all individual subjects just because you've done IK on a human. The naturalness of the existing animation and the completeness of the background must still be verified with the current image and spatial evidence.

## 6. Walking Carry: Hand follows prop, supporting foot stays in world space

- Separate the body root motion, hand grip target, and foot support/swing phases. When the box drives the hand, the grip point is written in the box's local space; no longer drive the box inversely with the hand. The world anchor of the supporting foot does not move with the body root.
- save `p_world = p_contact` for each support segment and update only when off the ground; swing segment moves from one anchor to the next, retaining lift-off and touchdown events. Check the difference between the **actual solved foot** and the anchor within the contact interval, not just whether the IK target is stationary.
- Smooth interpolation can use a fifth-order transition `s(u)=10u³−15u⁴+6u⁵` with zero velocity at endpoints, but the specific duration, foot movement, and lift height must come from input evidence or creative intent. This is a candidate interpolation method, not for altering any real action to a uniform gait.
- When tilting the body, the head and shoulders use the same torso constraint; the pole can follow the stable body coordinates, but the relationship with the straightening singularity still needs frame-by-frame checking. Fix bone length, foot sole height, grip point, bent branches, and static ground separately.
- World transform not sliding only indicates correct contact constraint; it does not prove natural center of mass, inertia, foot sliding, or motion rhythm. After numerical validation, check full body and close-up; do not apply mechanical walking to user video.

Across the current clip, sample grip error, solved support-foot drift, bone length changes, bending-plane continuity, and static ground transforms. Include subframes around contact transitions. Reimport the exported GLB, compare the same transforms at matching times, and inspect full-body and contact close-up renders. Record actual measurements; numerical contact stability alone does not establish realistic motion or source-video alignment.

## 7. Combine the operations into a complete scene and check the mesh intersections

Combine the required walls, floors, openings, furniture, hinges, and camera paths under traceable semantic roots. Preserve constraints and drivers in the editable source; bake a separate export copy. Across the full clip, check static-object drift, hinge positions, dependent handle motion, and camera synchronisation, then repeat the comparison after GLB reimport.

**Fix defects found in the render.** Inspect frame corners, opening coverage, and front-to-back depth for overlapping or coplanar faces. If separate frame strips leave seams, consider a closed ring while preserving the measured opening. Compare renders after each repair. Closed-mesh and zero-area checks on individual objects cannot replace visual review of intersecting assets.

Label sectional previews explicitly and restore required walls for reconstruction review. Check material appearance and collision geometry separately from structural completeness.

## Validate and deliver

Record input hashes, script versions, and validation evidence using the bundled [run-record workflow](../delivery/validation-and-learning.md). Check the frames before and after the changes for the same camera position, contact objects, and protected objects in the independent candidate. Review export timing for changes that occur while the camera plays.

Report only checks performed on the current candidate. Identify untested add-ons, rigs, environment interactions, and browser playback as unverified.
