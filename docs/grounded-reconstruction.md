# Grounded reconstruction controls

Pooh uses calibrated scene evidence to initialize layouts, constrain edits and validate the result.

## Integrated workflow

The shared tool interface provides:

1. `prepare_grounded_initialization`: summarizes available PLY bounds and matched calibrated image/depth camera metadata. It writes `work/grounded-initialization.json`. Raw PLY coordinates are not silently assumed to be registered Blender coordinates.
2. `begin_grounded_edit`: declares exact editable objects, reference-derived requirements, tolerances and hard/soft constraints. Once configured, the Blender worker checks subsequent coding/asset/sculpt operations, including staged modeling. Existing object changes outside the declared scope and global camera/render/world changes are rejected.
3. `validate_grounded_scene`: remeasures the current scene and records scene + contract hashes. Callers that enforce a grounded completion check remeasure it; failed/unknown requirements cannot be presented as passed.

Supported measurements: object existence, evaluated world AABB, camera-projected AABB (normalized top-left XYXY), AABB-based support gap, camera-space depth order. Requirements require an evidence description. Soft requirements allow incremental improvement, hard requirements must pass. Increasing mean normalized residual or losing known measurements rejects an edit. This is not a learned visual-quality score.

Each contract allows 8 attempts and 2 rejections. Reopening identical contracts does not reset the budget. Failures restore the pre-edit blend and exported files. Logs retain rejected measurements and reasons. Failed end-to-end jobs archive the last retained work under `logs/grounded-best-candidate` before restoring the job baseline; this is best only with respect to declared constraints within a contract, not globally optimal visual quality.

Files: `work/grounded-contract.json`, `grounded-validation.json`, `grounded-candidate.json`; `logs/grounded-edits.jsonl`, `grounded-budget.json`.

## Evidence and runtime boundaries

Measure usable evidence before reconstructing or changing measured geometry. Validate its coordinate frame, calibration and scale first. When required measurements are unavailable, report the missing inputs and pause the dependent reconstruction until they are supplied or the user explicitly permits image-derived estimates. Label any authorized estimates explicitly and keep uncertainty visible in the candidate. Do not call a manifest-dependent tool with missing evidence just to satisfy a generic workflow.

GPU providers are optional and separately configured; see [installation](INSTALL.md#2-gpu-analysis-optional-experimental) and [model sources](MODELS.md). Inspect each project's manifest and provider status to establish what actually ran. Installation or export success does not establish geometric accuracy.

The calibrated camera adapter requires matched image/depth/calibration triplets. AABB projection does not measure silhouette, occlusion or pixel fidelity, and support gap is not a physics simulation. Scope checks cover selected Blender object/global state, not every animation or geometry-node dependency. Scripts execute as trusted local code, not in a security sandbox.

Contracts apply after `begin_grounded_edit` configures them. Initial blockout without a contract retains its execution checks. Targets still depend on the agent and evidence; a passing contract can have poor targets.

## Geometry diagnostics and candidate retention

The `dispatch_coding_agent` implementation in `src/spatial_harness/tools.py` records `logs/geometry-before.json`, `logs/geometry-after.json` and `geometry_validation`. When required multi-view calibration is absent it reports `verified=false`, `applicable=false`; it does not invent a measurement or block initial scene construction solely for that absence.

For calibrated inputs, `scene/geometry_gate.py` compares sampled depth in the original world frame. It does not fit the scene by bounding box. Regional regression is a diagnostic against the previous scene, not a full-scene quality score.

In this dispatch path, strict geometry or temporal failures reject the result. With `evidence/feedback-policy.json` set to `mode=visual_primary_soft`, diagnostics can remain with an unaccepted candidate for further editing. Failed or unknown checks never become passes. The default workbench's Codex path stages this soft policy; it must not be described as every provider running the same automatic geometry gate. Tool execution, runtime completion and user acceptance are separate steps.

## Output profiles

The director workbench supports editable scenes with materials as well as a `white_model` profile. `scene/white_model.py` applies material normalization only when `evidence/brief.json` explicitly selects `output_profile=white_model`; `renderable_3d` does not enable that normalization.

In the white-model profile, scene surfaces are generally normalized to neutral material, but recognized previs people retain their identity colours and facing marks. Source point clouds remain reference evidence. White-model plans omit a materials stage; sculpting is an optional geometry operation, not the purpose of the director workbench.

`execute_scene_blockout` batches initial structure. A blockout does not itself pass completeness or quality checks. `measure_scene` runs diagnostic Python under a temporary Blender checkpoint and restores scene state and primary artifacts while retaining work measurements. This is not a filesystem sandbox.

## Reproducible checks

Run `python scripts/check.py` for offline contracts, including `tests/test_grounded_checks.py`, `tests/test_geometry_gate.py` and `tests/test_white_model.py`.

With `BLENDER_BIN` configured, the following opt-in fixtures exercise synthetic scenes without paid model calls:

```sh
python tests/blender_grounded_smoke.py
python tests/blender_geometry_gate_smoke.py
python tests/blender_white_model_smoke.py
python tests/blender_white_batch_smoke.py
```

The fixtures cover declared constraints, rollback, sampled camera/depth checks, material rules and blockout checkpoints. Report the revision, environment and actual results when running them. They do not establish real-scene reconstruction accuracy, generated visual quality or a comparison between models.
