# Animation stability — Agent runtime contract

The coding agent produces a playable candidate early. Stability diagnostics are
feedback for local edits, not a requirement to suppress the candidate or stop at
a static model. Fast legitimate action must not be capped to pass a check.

## Authoring

Use persistent object identity and topology, fixed identity-specific dimensions,
and a shared hierarchy for linked parts. Child endpoints follow the parent;
do not reconstruct independently sized/oriented body pieces on every frame.
Humans, animals, props and mechanical objects may use different graphs.

`stable_animation_blender.create_rig(name, points, bones, frames,
reference_index=0, break_before=())` is available in Blender scripts. Points use
Blender world coordinates. Bone definitions are parent-first tuples
`(name, start_joint, end_joint, parent_name_or_None)`. Frame numbers use
`1 + (source_seconds - first_manifest_time) * fps`. It creates a new rig only;
the coding agent still authors the mesh, skin weights and any contact constraints.

The helper fixes each segment to its median observed length, transports roll,
keeps quaternion signs continuous, and uses connected bones when endpoints are
shared. It preserves root trajectories and observed segment directions without
a global speed cap. Shot boundaries reset transport and use a held transition;
they must be supplied explicitly, not guessed from a large motion.

Returned endpoint residuals are real discrepancies against observations, not an
acceptance score. Review them with same-time source frames/masks and calibrated
rendering. Bad depth branches, mistaken identities or bad source joints remain
unresolved; fixed bone lengths cannot recover them.

## Feedback loop

1. Execute the authored candidate and retain it as unaccepted.
2. Call `inspect_animation_stability` on its meshes/rigs. This also works when
   there is no point-cloud binding plan. Final task checks automatically inspect
   authored animation, so video-only tasks cannot silently bypass the check.
3. Inspect named parts at returned source times, plus neighboring original frames,
   masks and candidate renders. Request denser motion observations only locally.
4. Fix the diagnosed representation, attachment, identity or observation problem.
   Do not average away a fast gesture, freeze an occluded actor, loosen tolerance,
   change source timing, or replace motion with an undisclosed stock cycle.
5. Recheck the candidate and compare silhouette, action amplitude, contact and
   source alignment with the previous version. Preserve regressions and uncertain
   intervals in the report. Structural success never marks motion verified.

The checker evaluates frames and half frames (up to 1201 samples; larger ranges
are explicitly reported as incomplete), including ancestors and deforming rigs.
It reports scale changes, large rotations, invalid transforms, declared connected
joint gaps and fixed-rig length changes. Rotation and scale warnings require
source review and do not impose a hard angular-speed limit. It restores the
original frame/subframe and never modifies the animation. It does not measure
skin-surface gaps, collisions, contact, or source silhouette by itself.

## Validation and scope

`tests/test_stable_articulation.py` covers rapid actions, fixed dimensions,
attachment offsets, transport through the reference antipode and invalid inputs.
`tests/blender_stability_smoke.py` tests evaluated keyframes and half frames,
explicit cuts, scale-spike detection and restoration of the current subframe.
The existing temporal smoke covers actual skinning, animated GLB export and
the product-facing tools. Use `scripts/check.py` and the white batch smoke too.

Validate each candidate against its source frames after an animation edit. Runtime diagnostics do not establish visual acceptance or source-video alignment.
