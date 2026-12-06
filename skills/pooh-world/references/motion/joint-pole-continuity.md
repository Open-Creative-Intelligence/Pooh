# Elbow and knee flips: continuity and acceptance of bent planes

Applicable for sudden side-switching and near-straightening of intermediate joints in characters/animals or two mechanical link segments. Use Object for hinged objects and Scene for subjects containing joints; 4D must check the entire timeline; static backgrounds do not apply temporal filtering. Not all joints are suitable for human range of motion.

## Identify the source of errors first

Fixed segment lengths, endpoints and average silhouette overlap alone cannot establish joint stability. For shoulder or hip A, elbow or knee B and wrist or ankle C, measure the endpoints, the chain axis `u=(C-A)/|C-A|`, the step of the middle point relative to A and the perpendicular direction from B to AC. Transport the previous direction by the smallest rotation of the chain axis, then measure the pole change about u. This keeps whole-arm rotation from appearing as an elbow flip.

- End points also jump: check left/right identities, occlusion confidence, camera, PTS, and lens switch. Can't rely on pole smoothing for incorrect inputs.
- Check continuous endpoints but swapped joints: ensure dual-solving selection, polar targets, and their reference spaces; do not reselect depth positive or negative frame-by-frame based on camera direction.
- Approach full extension or fold: bending plane observation is unstable. Temporarily retain established direction; require explicit non-collinear seed on first frame, do not auto-select world axes. Reset continuity for camera/identity switches.
- If the mesh spikes while the skeleton stays stable, consult deformation-vs-motion.md before changing the animation.

## Blender implementation decisions

1. Set the pole target for each chain to the corresponding chain length, check bone local axes, rest pose, Pole Target, and Pole Angle. Place the pole target control cage in a stable parent/character reference space, and verify the actual elbow and knee directions post-rotation.
2. Require rigid length when disabling Stretch and measuring actually. Angle limits use the IK attribute of the Bone. The Limit Rotation constraint in the ordinary constraint stack should not be assumed to be an IK post-processing step. Official documentation states that IK runs after all constraints on the affected bones. Copy the evaluated transform to another chain for post-processing if needed.
3. **Verify pole targets and joint locks on the actual rig.** Blender documents that IK locking on the root bone of the chain has no effect while a Pole Target is present. Test the current Blender version and solver on the real rig. The native Pole Target and locking combination remains untested in this exercise.
4. The angle range for pose decomposition comes from the target species, bone axis convention, and reference pose. Do not apply any fixed angle to all characters, and do not assume joint angles are reasonable based on "small direction change."

## Execute the analysis of two-link chain experiment

Auxiliary script: `scripts/continuous_two_bone.py`, depends on NumPy, entry point:

```python
fixed_joints, audit = stabilize(joints, lengths, times,
                               max_pole_speed_deg_s=chosen_speed,
                               resets=shot_or_identity_starts)
```

This is an improved experiment for local solver parsing, not a Blender native constraint adapter. Input N×3×3 A/B/C, two fixed-length segments with actual seconds time. First, move the previous frame's pole direction to the current plane with chain axis minimum rotation, then constrain changes around the chain axis to recover B; A and C keep their original values. If length/accessibility is not met, report an error and do not silently move the root node or stretch the bone.

Preserve direction near full extension; check for degenerate collinear or reversed-axis cases with explicit seeds/reset. Maximum rotation is caller-specified with no generic default. Speed limits may delay realistic quick turns; automatic capping values are not applied to all actions. Errors in end points, depth, or left-right relationships will be retained if incorrect.

Exclude: joint limit constraints, torso collision, grasp/foot sole contact interval solving, joint orientation truth recovery, full automatic batch processing. Ensure reliable contact points/interval in the same world before solving IK; screen close to a hold point does not equal grabbing it. Avoid modifying endpoints, camera, and mesh simultaneously to hide root causes.

## Reproducible mechanism checks

Run `python scripts/test_continuous_two_bone.py` from this Skill directory. The synthetic cases cover a sudden pole flip, endpoint and length invariants, coordinate rotation and translation, uniform scale, explicit resets, straightening and invalid inputs. Passing these checks does not establish correct action or contact on a real rig. Render the current candidate and inspect the worst transitions separately.

## Acceptance criteria

List the maximum values, 95 percentile, worst frame, and transition interval for the left and right elbows and knees, and check for endpoint drift, length, joint angles, straightening nearby, contour regression, foot sliding, torso interpenetration, and post-export time synchronization. Only when the geometry/numeric checks pass can the action be declared fixed. If direction limiting improves maximum jumps at the expense of realistic motion, re-examine the original observation or keyframe orientation rather than continuously lowering the speed limit.
