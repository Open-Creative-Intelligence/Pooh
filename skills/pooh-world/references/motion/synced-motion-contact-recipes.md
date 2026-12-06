# Sync animation, contact, and path

For hinge, grab, scene camera paths, and continuous motion. Low-dimensional controllers can be used. Reconstruction judges contact, scale, and motion by source material.

## First, determine which type of error it is

| Observed phenomena | Next step | Verify |
|---|---|---|
| Overall motion is mistimed or running looks like sliding | At a fixed output camera, mark ground contact, lift-off, grasp and release. Keep the source video PTS and correct root displacement and event timing first. | Compare the same-frame silhouette, screen displacement and contact points as well as the curves. |
| foot sliding when lifting and lowering the foot | Set the rotation pivot to the current toe contact point. Use local coordinates of the support surface for inclined ground | Evaluate the signed distance of the mesh to the support plane and check subframes. |
| A frame that suddenly jumps position when grabbing or releasing it | Save the world transform before the switch, compensate for the inverse matrix of the parent/constraint, and switch the weights. | difference between pre- and post-world matrices and grasp phase relative transforms |
| Moving along the path with sudden size changes | Check the Curve Radius of Follow Path, parent scaling, and deformations. Rigid body does not scale with path radius | Measure the intrinsic edge length of the mesh, not using the world AABB size after rotation to judge deformation. |
| Blender is correct, GLB playback only moves a part of it. | Check if the action has been exported as multiple separate clips. Bake evaluated transforms, unify clips | Re-import the empty scene and compare each frame's world transform at the same frame rate. |

## Continuous control, not keyframing each frame individually

First, establish movement, rotation, center of mass, and key outlines for overall blocking; then add necessary local degrees of freedom. Constant blocking can check main poses, but switching to Bezier doesn't mean animation is done. Contact zones should have stable world positions; swing zones adjust curves, spacing, and transitions. Curves that look "smoother" may still overshoot, penetrate, or change event timing.

Check the IK pole and controller local axes after mirroring and pasting the pose. The bone Y-axis is not aligned with the world Y-axis. Loop closure keys for cyclic actions can be placed outside the playback range to avoid redundant pauses at the beginning and end. Non-cyclic videos cannot be forcibly made into cyclic ones. Secondary motion such as hair should be added after the main action is established.

Running can be phased to check the leg and torso cycles, arm swing, and chest movement. Compare the front and side silhouettes. After converting the in-place loop into a move action, recheck the speed of the supporting foot in world space.

## Foot tip pivot and space switch

Rotation around the world-space contact point p can be expressed as `T(p) R T(-p)`. Establish the reference space and transform order. On a slope, convert the pivot and axis into support-surface coordinates before calculating the rotation. Keep the point on the support until contact is released. This recipe checks kinematic contact. Verify balance and forces separately.

Select the unidirectional dependency first: prop drives hand, or hand drives prop; avoid mutual constraints. Save the evaluated world matrix before switching to Child Of, set the corresponding inverse/local transform, and then activate the constraint; release by returning the final world pose to free control. Switch influence at discrete moments for clear motion channels. `inverse_matrix` cannot be mechanically applied out of parent/owner/target space or existing constraint order. Validate the switch on the actual rig and preserve a copy of the original animation for comparison.

## Paths and lenses

Follow Path first check the curve for path, forward/up axes, and controller origin. Set controllers for the trajectory separately, clear controller offsets; do not directly Clear Location for existing models to avoid losing scene layout.

Fixed Position's offset factor and curve Evaluation Time are different timing control entries; choose a set for traceable time mapping. Path position and orientation towards a target can be controlled separately; avoid having Follow Curve and Track To compete for orientation. Hand-drawn preview paths can be speeded up, but reconstructed paths from original videos should maintain original timing first.

Linear parameter interpolation does not guarantee constant world speed. Measure world-space displacement over time; if uniform speed is required, measure arc length and establish a mapping. Retain acceleration and deceleration observed in the original video.

## GLB delivery

Keep the editable constraint source `.blend` and bake a separate export copy. For a single scene animation, check whether the installed exporter supports `export_animation_mode='SCENE', export_anim_scene_split_object=False`, then inspect the exported clip structure. Define an explicit synchronization strategy for webpages with multiple animations.

Set the fps to match the source file before importing validation; ensure positions, rotations, scales, and cameras share time mapping. Matrices only prove animation transfer consistency, not visual action or camera-to-video alignment.

## Mechanism validation for contact and path

Run these checks on the current candidate and record the sampling interval, units, tolerances, and actual results:

- Toe pivot: sample signed distance to the support surface and pivot drift through lift-off, including subframes. Use the actual support plane for slopes.
- Child Of grasp and release: compare the relative holding transform and the world transform across each switch. Reimport the GLB and compare matching frames; inspect renders before, during, and after contact.
- Path Radius: measure intrinsic edge lengths while following the path to detect unintended scaling. Compare with Curve Radius disabled when the asset must remain rigid.

Report contact, path, and export checks separately from character naturalness, source-video alignment, and browser interaction. Passing one category does not establish the others.

## Continuous running: first diagnose the reference space, then refine the action

Looping in place and overall translation may cause sliding. Define each foot strike in world space: keep contact points fixed during the support phase, and transfer to the next foot strike in the air phase. The sign of the forward axis must be verified with actual motion; do not assume "forward is +Y" as a universal rule.

Check landing points within limb reach and IK pole suitability before interpolating or smoothing. Verify the sign and reference space of foot displacement before reducing stride length to resolve an unreachable target. Realign poles when changing actions, but avoid frame-by-frame reselection of bend sides due to noise.

Sample support-foot drift, bone lengths, and bending-plane changes across the current stride and duration, including subframes around contact transitions. Compare exported and reimported transforms at matching times. Choose tolerances from the scene scale and task requirements, and retain the measured results with the candidate.

Inspect front and side renders for arm rhythm, heel-to-toe roll, and balance. Check against the source video when reconstructing motion; numerical stability alone does not establish natural running.

## Scene coverage and final camera position

Maintain the final camera position and allow free editing of views. Lock the proven camera positions, subject paths, and contact areas first, then add the background and check along the timeline.

- Check background coverage using the union of cones from multiple moments in time. Check occlusion, corners, boundaries, and camera passage frames individually; do not rely solely on the first frame.
- Mark contact and traversal areas before shaping the terrain. If local shaping after Subdivision or Multires raises the support surface, recheck subject contact.
- Duplicate assets can be instantiated, but the positions and orientations of each instance in the source asset need to be verified separately. Confirm the spatial layout of the duplicate assets against the source asset.
- Render geometry diagnostics and materials/lights separately. HDRI, material curves, volume fog, and LUTs can enhance the display but cannot fix incorrect outlines, missing backgrounds, or object orientations.

## Path offset: Control layer separate from asset local layout

Check object location, path transformation, and constraints after rebinding. Use Alt-G to clear location only if there are incorrect offsets.

Resolve path misalignment by distinguishing between path transform, follow controller transform, and local offset of the asset. Prioritize letting independent controllers handle Follow Path; keep intentional installation offsets and component layouts for children. Only clear the controller's position offset when confirmed as the error source. Verify with parent inverse matrix, animation channels, or other constraints as needed; do not mechanically apply a solution.

Before rebinding, save each part's local matrix and the asset root world trajectory. After correcting the controller, compare both at multiple path positions, including a translated and rotated path. Confirm that intentional component offsets remain intact and review existing animation and browser interaction separately.

## Path binding is not equal to path animation

Fixed Position use Offset Factor to select the position. Insert a keyframe for this parameter to control positional changes over time. Set the keyframe after mapping the source frame to Blender's timeline.

Define the physical time first, then map `frame = start_frame + seconds * fps / fps_base`; constrain progress and object motion to map according to this time. To fit the input video, determine the progress keyframes from observation, not assuming linear start and end for motion interpolation. Linear progress does not guarantee strict uniform velocity for any curve; measure world space displacement instead.

Check the first and last event times, intermediate progress, and total clip duration. Bake evaluated constraints to a separate export object and reimport the GLB for transform comparisons at matching times. Preserve the editable source `.blend` and assess source-video action and camera alignment separately.

## Automatic path timing and asset forward axis

When using Animate Path, inspect the generated `eval_time` F-Curve and Generator modifiers on curve data. Check animation consistency by separately verifying curve data animations and object Actions.

Follow Curve enabled may still cause side movement. Confirm the local forward axis of the model first, then set the Forward Axis with different Up Axes. The forward and up axes must be chosen based on the actual local coordinates of the asset. Check the forward and tangent angle using multiple path positions and separately verify the roll.

Evaluate the path before estimating its tangent. At multiple positions, compare the transformed local forward vector with the tangent and inspect roll continuity. If the follower remains stationary, check path activation, progress animation, and constraint evaluation before changing the axis. Validate source-video alignment separately.

## Path retime, pause, and share control

Set the duration using Path Animation's Frames, or manually keyframe Evaluation Time after clearing its automatic animation. Choose linear interpolation based on observation.

First, determine if the change affects the entire path's time curve or a specific object's progress. Shared followers using the same `eval_time` curve will be affected together; use separate Fixed Position/Offset Factor animations for independent movements, or copy path data if necessary. Avoid globally modifying path duration to sync a single object.

Manually set progress after checking and handling automatic generators with existing keyframes to avoid overlapping timelines; keep old actions for rollback. Use observation points to establish pauses, arrivals, and accelerations, then interpolate. Linear only means linear parameters, not strictly uniform speed for any curve; Bezier easing does not automatically equal real motion. Select interpolation by channel and time segment separately.

After retiming, compare each required arrival and hold at its new frame. Check that shared followers change together and independent followers retain their own timing. Sample intermediate progress as well as endpoints: easing can change the motion between otherwise matching keys.

## Curve handles and unexpected backward progression

Graph Editor x-axis is time, y-axis is channel value. Moving keypoints and rotating Bezier handles will change interval velocity; check for backward motion between keyframes.

For intervals of continuous forward observation, subdivide sampling progress and check for negative increments; if backward movement is detected, first check for free handle overshoot. Try Auto Clamped, then recheck speed and intermediate events. True backward or oscillatory motion must be preserved and not globally forced to be monotonically increasing. Do not confuse position channels with path progress.

For a synthetic check, set three increasing X position keys, then distort the middle key's free handle to introduce backward motion. Sample the curve at quarter-frame intervals before and after applying Auto Clamped. Verify that the negative increments disappear and the key positions stay fixed.

## The path direction is not the object's orientation

In Edit Mode, use Segments → Switch Direction to reverse the spline. It preserves control point geometry but changes the interpolation position and tangent direction. Adjust the follow axis or correct local orientation if the model's forward axis is locally incorrect.

After reversing a spline, compare positions, forward vectors, and event times across the full clip. A compensating progress mapping such as `1-u` may restore positions while leaving orientation reversed. Verify both and control orientation separately when necessary.

## Control camera path and composition goals separately

Add Follow Path to the camera, then use Follow Curve or manually set rotation keyframes. Alt-G only clears location offset.

Apply: First clarify "where the shot goes" and "where the shot looks". When orbiting an object, use the path to determine position and independent targets or evidence-based rotation curves to determine orientation; do not use the path tangent as the original video's gaze direction. Blender camera optical axis is local -Z, with Y above, selecting the wrong axis will cause correct position but wrong orientation. Keep necessary camera offsets, do not blindly zero out the entire hierarchy. Also check pole, flip, and occlusion for target constraints.

Sample camera positions on a non-planar curve before and after adding a Track To constraint. Verify that the constraint changes the aim while preserving the path. Check speed in world space over time, since evenly spaced curve parameters can produce uneven motion.

## NURBS control points do not equal the camera's position

Add Path to create NurbsPath. Edit its control points to form a route, then set Follow Path on the camera.

Apply: After dragging path control points, check the start, end, and intermediate camera world coordinates using evaluated values, not the control polygon. If open NURBS need to pass through end points, check Endpoint U; it doesn't guarantee passing through intermediate points. For specified intermediate positions, adjust the path and measure errors, or use a curve suitable for interpolating positions. Validate route, line of sight, and time parameters separately; changing the curve alters intermediate positions even if start and end progressions remain unchanged.

Sample the evaluated path at endpoints and required intermediate positions after changing NURBS order or endpoint settings. Record positional errors against the intended route; the control polygon alone is insufficient evidence.

## Convert dolly practice to a checkable full shot

Use Track To to make the camera observe the target along its local -Z axis, with Y as the up direction. Camera position can be controlled by the Curve Data's Path Animation and Evaluation Time.

Control path, look target and timing separately. Use Follow Path for position and a later Track To constraint for the look direction. Key the path progress to schedule movement and holds. Check evaluated world transforms and then the output frames. Inspect the entire subject boundary for cropping. Verify background visibility, horizon stability, matching the source camera and camera intrinsics independently of the look target.

Render the complete shot at the intended frame rate. Check subject framing, target alignment, and position drift during each hold. Keep the editable `.blend`, sampled transforms, and comparison frames with the candidate validation record.

Segmented Linear progress can produce speed jumps at starts and stops. If soft starts and stops are needed, adjust the progress curve while retaining event times, then recheck speed and overshoot between keys. Switching to Bezier alone does not establish smoothness. Verify GLB round-trip behaviour and source-video alignment separately.

## Keep event times, check start and stop speeds

Set the start, mid, and end keyframes for Offset Factor under Fixed Position. Play in camera view and check at event times.

Pin required arrivals in both position and time before tuning speed between them. Use two equal keys for a hold and inspect the entire hold. For soft starts and stops, try Bezier with Auto Clamped and check evaluated world-space speed, reverse movement, hold drift and the actual pictures. Preserve the timing of the already aligned video. Soft starts and stops can raise peak speed in the middle of a fixed duration, so compare it with the shot's intent.

Compare Linear and Bezier/Auto Clamped on a disposable copy with the same path and event times. Sample frames and subframes for hold drift, reverse progress, boundary speed, and peak speed. Review matching renders and record actual measurements. Finite sampling does not prove continuous-time acceleration bounds, source-video alignment, or GLB playback quality.

## Character proportions, controllers, and skinning

- Use reliable scene dimensions or full-res references to judge character proportions. Maintain consistent coordinates, support positions, and camera angles. Proportion reference boxes are for comparison; export only the characters and set objects to deliver.
- Separately handle object overall transformations, local forms, and actions when props or body parts require local adjustments. Determine local axes and pivots before modifying dimensions, and verify adjacent joints, protected areas, and front and side views.
- Existing animations should retain current bindings and rest bone lengths. To check the skinning, separately validate the controllers, deform bones, weights, and evaluated meshes. Exported, recheck contacts, joint outlines, and mesh intersections using the same timeline.
