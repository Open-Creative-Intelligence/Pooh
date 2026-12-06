# Temporal evidence and editable animation

The director workbench builds editable scenes and video previs. This page describes the optional tracked-evidence animation tools. It is not a requirement to run GPU reconstruction before every animation or director edit.

## Tracked-evidence workflow

```text
Source video → optional segmentation / geometry / pose evidence → imported bundle
  → inspect_reconstructed_objects → analyze_object_motion
  → measured layout → editable canonical asset
  → begin_scene_animation → animate_scene_object → validate_scene_motion
  → compare source and rendered frames → revise candidate → user acceptance
```

Measure suitable spatial evidence before reconstructing the asset. Check original images as well as points; points do not define final topology or hidden surfaces. For video-only authored animation, retain image-derived estimates and use stability and visual checks without claiming tracked-cloud validation.

The default workbench runtime is Codex App Server (`agent/codex_runtime.py`). OpenCode is an optional adapter, described in [runtime configuration](../integrations/opencode/README.md).

| Module under `src/spatial_harness/` | Role |
| --- | --- |
| `reconstruction/motion.py` | Estimate motion from tracked geometry |
| `reconstruction/pose.py` | Read optional pose evidence |
| `previs/temporal_workflow.py` | Expose analysis, binding and validation tools |
| `blender/temporal_blender.py` | Bind and inspect animation in Blender |
| `app/web/scene-animation.js` | Play exported GLB animation |

## Contracts and limits

- Tracked assets share the source time origin and FPS. Do not independently reset each object's first observation to zero. Director clip time and source time need an explicit mapping.
- `rigid` estimates motion without changing size; `deform` transfers bounded displacement to fixed topology; `skeleton` uses optional pose observations. None establishes complete motion capture or identity.
- Missing frames/joints, degenerate geometry and failed registration remain unresolved. Do not invent observed motion through occlusion.
- `begin_scene_animation()` is strict: active static constraints must pass before archiving the contract. `candidate_only=True` permits an explicitly unaccepted candidate while retaining failed static diagnostics for final checks.
- `animate_scene_object` refuses to overwrite existing animation. Use a new candidate or an explicit authored edit.
- Point-to-vertex checks are sampled diagnostics, not full mesh-surface accuracy. Low-resolution meshes can produce misleading residuals. Motion remains unverified until reviewed against actual source frames.
- `previs/temporal_workflow.validate_all` reevaluates registered motion plans and animation stability when called. The `dispatch_coding_agent` path in `tools.py` invokes it at completion. Strict failures reject the result; `visual_primary_soft` preserves diagnostics with an unaccepted candidate. Do not assume every runtime or export performs this gate automatically.

Canvas feedback pauses playback and records the clip time. Check source-time mapping before comparing poses or camera motion.

## Reproducible checks

Run `python scripts/check.py` for offline tests, including `tests/test_temporal.py`. With a configured `BLENDER_BIN`, run `python tests/blender_temporal_smoke.py` for synthetic Blender binding/validation checks. These commands do not call paid models; their existence is not a claim that a particular revision or real video has passed. Inspect exported animation at matching source times before reporting quality.
