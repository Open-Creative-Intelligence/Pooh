# Refer to animations, camera paths, and floor plan structure: execute recipe

Use these recipes for hinges, handles and furniture detail in Object work, measurement, walls and openings in Scene work, and timing, contacts and animation export in 4D work. Choose a recipe for the actual issue. Preserve the user's choice of a single piece or multiple parts, and build a skeleton only when needed.

## 1. Map time first, then add keyframes

Trigger: playback misalignment, increased motion speed after changing frame rate, first frame blank, or reference sequence drop frames.

1. Preserve the source PTS, clip start PTS, project `fps/fps_base`, and first frame number. Use `scene_frame = first_frame + (source_pts - clip_start_pts) * scene_fps`. Subframes can be retained; for variable frame rate, use PTS instead of `frame_index / nominal_fps`.
2. Check the zero-based/one-based start against the actual sequence naming; changing the scene fps will not automatically retime existing actions correctly.
3. A zero-based frame index of 45 at 30 fps falls at 1.5 seconds. It corresponds to frame 37 in a 24 fps project that starts at frame 1. Reusing the same zero-based index would shift the timing by 0.375 seconds. Keep 97 samples spanning 4 seconds distinct from a 97-frame video lasting 97/24 seconds. Preserve the original clip duration.
4. Check the start, middle, and end with contact events, then check the intermediate frames. Sparse point clouds are still observed only at their native PTS, and interpolation cannot alter the observed identity.

## 2. Key poses, contact intervals, and curves are three-layered control

Trigger: action drift, hand detaching from prop, shaking during hold phase, smooth out landing/turn.

- Mark events: start, contact, support, lift-off, release, end. Provide key poses and necessary transitions, check outlines/orientations; constant interpolation for key poses is for checking, **not final continuous animation**.
- Place the door's motion root on its actual hinge. Give the handle its own rotation axis and parent it to the door. Key only the moving channels and preserve dimensions. Keep a confirmed static subject still.
- Ensure the endpoint values of the stay interval are the same and check for no overshoot in the internal curve; for release/landing, only adjust the handles and time of relevant channels, no global smoothing. Elastic rebound must come from the source video or explicit animation creation requirements; reconstructing an object's elasticity requires observed evidence or explicit instructions.
- Choose a single driver for each contact phase. The prop can drive the hand's IK target, or the hand can drive the prop. Avoid circular dependencies. Compute the local contact point in world space as `p_world = M_prop @ p_local` and compare it with the evaluated contact. For a character, verify IK, joint limits and release separately.
- Switch to parent space while preserving world transform; compute `M_local_new = inverse(M_parent_new) @ M_world_old`; for real Child Of, handle constraint inverse, influence weights, and bake in switch frames; matrix formula validation does not replace a working dynamic binding plugin.

Check door and handle alignment, size preservation, static wall transforms, and local contact error across the full contact interval. At each parent-space or Child Of switch, compare evaluated world transforms immediately before and after the switch. Inspect grasp and release renders for jumps; numerical transform agreement alone does not establish natural character motion.

## 3. Path, speed, lookat, and export separate

Trigger: path drawn but character does not move, camera tilts while walking, subject size fluctuates, Blender is normal but web synchronization is off.

1. Build a separate path controller, preserve the object's semantic root and original pose. Modify world pose only when explicit offset clearance is needed.
2. Use Follow Path with `use_fixed_location=True` and keyframe `offset_factor`. Disable unexpected Curve Radius scaling for rigid body simulations. Check the forward/up axis for moving objects. The camera uses local `-Z` as the view direction, `Y` as the up axis, and has an independent look-at target. The camera should not be claimed by two conflicting systems simultaneously.
3. Adjust path control points to change the route, and adjust the factor's time curve to change the pacing. Check actual world displacement/velocity, not just parameter curves. Keyframes can have smooth easing but must not alter the timing of the source video. Local curve retraction is allowed only when evidence exists in the trajectory.
4. Constraints may not be exportable: first collect the evaluated world matrix for each frame, then remove the constraints and bake the position/quaternion/scale. Do not remove constraints while resampling. Preserve the editable constraint version `.blend`.
5. Check the GLB clip structure during full-scene synchronized playback. For a single scene animation, check whether the installed exporter supports `export_animation_mode='SCENE', export_anim_scene_split_object=False`, then verify the resulting clip structure. If the product intends to use independent clips, explicitly synchronize all actions instead of blindly merging them.
6. Reimport into an empty scene and compare dynamic roots, children, and cameras at matching source PTS across the clip. Record transform errors and verify browser playback separately; file existence or movement of one object is insufficient.

## 4. Floorplan/Scene Structure: Measure first, then close, and finally cut

Trigger: background holes, wall slices not joined, doors and windows as separate patches, inconsistent units or thickness.

- Calibrate using known dimensions with sources, `scale = real_length / pixel_length`, and calibrate end points with scaling as the pivot point. Use the second independent length check again. Oblique shots cannot be directly proportioned using planar orthogonal projections. Maintain scale uncertainty when unmarked or reliable measurements are not available, and the dimensions must be derived from the current project.
- First, get the closed boundary and inward/outward normals, define wall thickness, floor elevation, and window/door boundaries. Segment the wall bands for extrusion or use Boolean on the closed wall. Windows/doors must have thickness side walls and sills.
- Give the floor entity thickness; distinguish between structural slabs, finished surfaces, and ceilings. Check the slab thickness direction to avoid burying thresholds/furniture feet after paving.
- Check closed edges, nonzero face areas, penetration and test rays through both the opening and the surrounding solid wall. A count of 0 non-manifold edges still leaves degenerate faces and self-intersections to check.
- Record the opening and lintel raycast results alongside topology checks and comparison renders. Validate each floor plan against its own dimensional evidence.

## 5. Furniture detailing starts from faces and edge loops

Trigger: The cabinet is still a cube, the doors have no gaps, the countertop intersects with the threshold, and the handle direction/shape is incorrect.

1. Select the functional face on a coarse solid of verified dimensions. Use Inset to create the frame or seam, then move along the normal to shape the recess and return. Build the recess in geometry so it works beyond the first view.
2. Extrude with continuous sections for the countertop and splashboard; give the thin edges a moderate chamfer, limited by the thinnest structure.
3. Adjust the cross-section orientation along the edge loop or extrude a closed U-shaped boundary into a solid. Check face areas, normals, and volume for degenerate sections. Do not approve based solely on "mesh closure".
4. Cabinets of the same design can share mesh data while keeping their own object roots, poses and identities. Shape updates propagate across instances. Use separate geometry for furniture whose actual shapes differ.
5. Inspect the front recess, side thickness, back and ground contact together. In a single-object preview you may temporarily hide an obstructing wall and label the preview accordingly. Review the full scene with its actual occlusion when verifying the result.

## 6. Move contact: Check reachable range first, then handle the curve

Establish initial poses, verify hand, prop, and support foot contacts, then proceed to curve interpolation and refinement. Constant interpolation is suitable for rough placement, but final checks for continuous motion are necessary.

Applicable: Users select multi-part/joint representation, and hand-to-prop contact has observational support. A single object is not forced to add bones as a result.

- Fix the mesh, bone lengths, and object identities. First, set the body's main pose, the foot's support phase, and the prop trajectory, then let IK reach the hand and foot targets. When the prop drives the grip target, prevent the hand from driving the same prop backward to avoid cycles.
- Check the distance from shoulder to grip point against the sum of upper and lower arm lengths before solving; reserve bend allowance near full extension. When the target is unreachable, verify camera/coordinates, contact points, body root, and pose evidence; do not frame-by-frame stretch arms to conceal errors. Body adjustments must be supported by the current input.
- Set up a stable bend plane for elbows/knees. Pole vector depends on the bone axis and left-right conventions. Calibrate in the representative pose and then validate across the entire segment. Avoid selecting the closest bent solution frame by frame to prevent sudden switches between left/right or front/back branches. Check joint limits and complex turns on the actual rig.
- Contact is enabled only in the specified phase; ensure continuous position for entry/exit, then check velocity, rotation, and slip on the contact surface. The foot should be fixed only during confirmed support, not locked to the ground throughout the walk.
- First, check the end error, bone length, bending plane changes, and static object drift for each frame and sub-keyframe. Then, bake the evaluated results. Only remove constraints from the final output copy, keeping the editable IK rig.

Validate reachable and unreachable targets on a disposable rig copy so that failures remain visible instead of being hidden by bone stretching. On the candidate, measure grip and support-foot error, bone length changes, and bending-plane continuity at frames and subframes. Reimport the GLB and compare evaluated transforms at matching times. Assess naturalness, force balance, and source-video alignment separately from numerical rig consistency.

## 7. Floor Texture: Adjust the geometry outline and texture scale separately

Adhere the native Blender mesh to the room outline, boundary-snap and planar extrude, then project UVs from top view and check texture repeat ratio.

- Construct the floor surface based on the actual room's continuous outline; assign areas or objects when different room materials are needed. Do not mistakenly write "one object per room" as Blender cannot assign different materials to different faces of the same mesh.
- For coplanar floors, map UVs with the same reference, direction, and physical proportions. When the scale is known, `uv=((p-origin)·u_axis, (p-origin)·v_axis)/texture_period_m`. `u_axis/v_axis` for tangent vectors in units. How many repeated units in the image need to be counted in the period? First, handle non-uniform object scaling; pretending uniform texture size by normalizing each face's bounding box individually will not work.
- Top-view projection is suitable for flat floors and should not be directly applied to curved objects, wall corners, or any sloping surfaces; additional unfolding directions/joints are needed for these areas. Without reliable dimensions, scale relatively but do not claim to measure actual tile sizes.
- Check UV continuity and direction at the common boundary of adjacent faces. Use the diagnostic grid to identify stretching, then switch to the real material. Seams/profiles still require modeling when there are gaps in the floor, as normal UV mapping cannot fix these gaps.
- Check Solidify thickness and offset against the measured slab and finished-surface elevation. Preserve furniture and threshold contacts after thickening. Reimport the GLB to check that UVs, image textures, and material assignments survive export.

Measure UV density and shared-boundary continuity before and after mapping. Inspect a diagnostic grid for stretching and orientation, then check topology after thickening. Compare the real material in Blender, the reimported GLB, and the browser before claiming material consistency.

## Validation scope

For asset library updates, curve contact, wall connections, and local selection, see [Advanced Recipe](animation-layout-advanced-recipes.md). Validate the operations used on each current candidate.

### Candidate-specific checks

Check character naturalness, multi-contact motion, long-form blocking, add-on dependencies, frame-by-frame source-video alignment, cross-file asset updates, and browser camera synchronisation where applicable. Record checks that were not performed as unverified; these recipes do not supply validation evidence for a candidate.

Camera creation adjusts composition, decoration, and post-processing. Reconstruction requires following input photos, reliable spatial evidence, and per-camera position checks.
