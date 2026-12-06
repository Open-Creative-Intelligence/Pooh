# Bundled Blender Tools and Motion-Repair Boundaries

The tools below are included in this Skill. Their licence and source revision are recorded in the vendor directory. Check each operation on a disposable candidate with the current Blender version and preserve its validation evidence.

## Integrated tools

Paths below are relative to the skill root:

```text
blender -b candidate.blend -P scripts/vendor/el4cteo/qa_check.py -- --objects Body Leg --profile render --no-uv
blender -b unrigged-copy.blend -P scripts/vendor/el4cteo/sculpt_ops.py -- --objects Body --ops remesh=0.02 smooth=2 --save candidate.blend
```

Example dimensions illustrate the interface only. Choose values from asset units, minimum thickness, and volume. QA checks the supplied geometry group. Use `--no-uv` only for proxies with no texture requirement, not textured delivery. Check direction arrows, paths, and debug markers separately; never exclude genuine detached geometry to improve a score. Nonzero world height does not imply moving the asset to z=0: preserve the scene ground and reconstruction coordinates.

For a synthetic QA check, compare a clean cube with an overlapping duplicate. For inflation, compare the mean radius of a sphere before and after the operation. Verify remesh, smoothing, modifier application and Multires separately on disposable meshes. Character sculpting, topology, texture and motion quality need their own checks.

`sculpt_ops` performs object/modifier operations, not native interactive strokes. Remesh first applies modifiers and changes topology: use an unrigged copy or a target explicitly permitting topology reconstruction. Do not apply it directly to accepted assets with rigs, shape keys, UVs, or validated animation. `apply` applies all modifiers except Multires. Noise detail is not recovered reference detail.

## Shared workflow decisions

- **Animation:** establish key events and paths before transitions and polish. Use the root for overall motion and the body for relative bob/sway. Repair loop seams only for genuinely looping inputs. Do not force real video endpoints to match or invent a fixed rhythm.
- **Rigging:** place joints at rotation centers and constrain IK with pole direction and initial bend. Validate shape/skinning separately from motion recovery. Human T/A poses, -Y forward, and feet at z=0 are not universal quadruped or reconstruction rules. Preserve the task's declared axes/camera transform; establish them explicitly for a new task.
- **Object/Scene:** establish silhouettes and part relationships, then remesh/shape locally as needed, followed by UV/material work. Check geometry in meaningful groups and interpret floating parts through support relationships.
- **4D:** inspect evaluated transforms after baking constraints. Reimport to verify timing, roots, and joints. Replace 4.5 action handling with 5.x channelbags only after compatibility testing.

## Motion depth ambiguity under image constraints

Identical 2D endpoint tracks can still produce unstable 3D depths. Choosing each depth greedily from the previous frame may be insufficient. Jointly optimize depths along camera rays over a short window, regularizing second differences in body-local and world space while enforcing fixed-limb reach and ground nonpenetration. Optimized depth remains inferred; an occluded continuation is not a direct observation.

Preserve before/after trajectories, acceleration metrics, projection errors, and original-speed synchronized video. Fitting error is not independent accuracy validation. Smoother motion is not automatically correct, and smoothing must not erase genuine turns, contacts, or releases. World-lock a planted foot only over supported contact intervals. Record unknown contact as unknown.

Keep measurements and unresolved depth ambiguity with their source shot. Recheck them when the actor, camera or scene changes.
