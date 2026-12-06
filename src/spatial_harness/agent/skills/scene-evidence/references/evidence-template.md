# Modeling evidence for static scenes and motion

Hand off the evidence a modeler needs for the requested editable scene. Use the photo or view identity for stills and independent camera views. For video, also record the source frame or time. The decision format below applies to both. Use later sections selectively for additional scene context, measurements or temporal evidence.

## 0. Authoring and revisions

Use `read_modeling_evidence()` to see the current decisions and any earlier free-form summary. For each modeling decision choose a stable `claim_id`. Use stable scene-object IDs or consistent physical labels, with the source track IDs in the finding if correspondence matters. Cite the actual photo or video frame in `source_paths` and add any supporting measurement file. Reconstruction images retain their sample index and available source timing. Use a shared frame for interactions and keep invisible contact or orientation as `unknown`. For a cloud-only decision, cite the cloud or measurement and describe the unavailable image in `missing_view`.

```python
# Example only. Substitute the stable subjects and source image from the current workspace.
save_modeling_evidence(
    claim_id="door-floor-junction", base_revision=0,
    packet={
        "objects": ["door", "floor"], "kind": "observation",
        "finding": "The lower edge of the door meets the visible floor line.",
        "use": "Place the bottom of the door in the blockout.",
        "check": "Compare the door bottom and floor junction in the source-camera preview."
    },
    source_paths=["evidence/reconstruction/frames/0000.jpg"]
)
```

Read `read_modeling_evidence(claim_id=...)` for the cited views and current revision. To correct it, use the same ID, that `base_revision`, a `reason` and the complete revised packet and citations for this decision. Previous revisions are available with `include_history=True`. Older free-form summaries remain available as context. New claims and their corrections belong to the current candidate. Record reusable methods separately in project skill memory after reviewing the outcome.

Leave the check pending until someone performs the comparison. Then optionally include `check_result` with `outcome` (`consistent`, `discrepancy` or `inconclusive`), `detail` and `evidence_path` to the comparison artifact. Include that file in `source_paths`. Keep comparison files under a distinct name in `work/` so the next round can reopen them. Reading a claim lists any missing or changed citations in `source_issues`. Recheck a result when the relevant geometry, camera or source has changed.

- Use `save_modeling_evidence` to save a structured packet, citing files that exist. Store large arrays, matrices and per-frame measurements in files, then refer to their paths and indexes.
- Start with the smallest usable version and add details where needed. Classify each finding as `observation` (directly seen), `measurement` (tool output), `inference` (interpretation), `hypothesis` (to be tested) or `unknown`.
- Treat citations and automated checks as evidence with limits. Record subjective confidence separately from measured probability.
- Use `not_applicable` with a reason and `null` or `unknown` for unknowns. Reserve zero for measured zero values. Preserve conflicting evidence.
- Omit sections outside the task. Record a missing input when it limits a modeling decision.
- Put case-specific facts in the evidence packet, reusable methods in the project skill and execution history in the separate review.

## 1. `packet_meta` — Identity and scope

Record `packet_id`, `schema_version`, `revision`, `parent_revision`, `project_id`, `source_manifest_path`, `source_manifest_hash`, `scene_version` and the recorded `author_model`. Use `unknown` if the model cannot be confirmed.
Record `source_video_path`, the video content hash, whether earlier evidence was reused and which inputs changed. State the supported time range, objects and tasks. Check affected measurements again when inputs change.

## 2. `delivery_contract` — Requested deliverables

- `user_goal` — A short statement of what the user asked for.
- `environment_scope` — Visible environment, major static objects and parts that need to stay independently editable.
- `dynamic_scope` — Objects that need to move. Choose the representation based on the evidence, including whether those objects are people and whether they need a rig.
- `output_requirements` — Actual deliverables, such as an editable `.blend`, a playable `.glb`, a source-video and point-cloud comparison, previews and check reports.
- `time_range` — Requested start and end times. If the request covers a clip, account for its entire duration.
- `completion_conditions` — The requirements for geometry, motion, editability, export and user review.
- `permitted_estimation` — Which estimates may be used in a candidate and how to mark them. Leave unsupported or unauthorized estimates pending and stay within the user's scope.
- `current_completion` — `not_started`, `partial`, `candidate`, `checked` or `accepted`. Record acceptance only after the user's decision.

## 3. `source_catalog` — Traceable inputs

For native VGGT-Ω inputs, record the source hash and frame index, the decoder PTS, the inference grid's footprint in the original, the raw-score map and the frame-wide threshold. For a claim about one subject, cite its mask and the supported/total pixels in that mask. A call to `measure_scene_region(..., use_frame_high_confidence=True)` records the cutoff actually used. Use null when the source lacks raw scores. Carry the same identities and times forward into the candidate comparison.

For each source, record `source_id`, `kind` (`video`, `image`, `cloud`, `mask`, `camera`, `track` or `measurement`), `path`, hash or upstream manifest reference, `frame_index`, `source_timestamp_seconds`, related objects, the tool or model version when known, and the source's current use.

Record these details as applicable.
- Whether preprocessed images differ from the original video, and which tool handled cropping, scaling and intrinsics updates.
- The `source_index`, requested sample time and decoded presentation timestamp as separate values. Use the decoded timestamp for the actual frame time.
- Whether an automatic segmentation track ID has been matched to a physical object.
- Whether an image is a diagnostic render of the generated blockout. Use the original sources as evidence of the recorded scene.
- Which images were actually inspected. A path alone does not establish a visual observation.

## 4. `coordinate_time_contract` — Coordinates and time

### Space

Record `source_world_convention`, `Blender_world_convention`, `source_to_blender_transform_reference`, `camera_convention`, `units`, `metric_scale_status`, `gravity_status` and any display-only transforms.

For each coordinate check, include its method, result path and limitations. Possible checks include finite values, rotation orthogonality, positive depth, projection bounds, correspondence to source images and point-to-surface or depth error.

Use separate checks for coordinate round trips and reconstruction accuracy. Keep objects in the same coordinate frame and scale when comparing overlap. Mark manual browser alignment `unknown` until it has been read.

### Time

Record `source_time_origin_seconds`, `clip_time_origin_seconds`, `timeline_fps`, the per-frame mapping file, the sampling rule and its limits.

A typical keyframe mapping is `frame = 1 + (source_seconds - source_origin) × timeline_fps`. Record the mapping actually used.

Use a shared time origin for all objects, including tracks that appear later. Keep static objects in the dynamic scene and support source-video and point-cloud comparison playback even when there is no model animation.

## 5. `object_catalog` — One evidence record per object

### 5.1 Identity and role

Record `object_id`, `source_track_ids`, `label`, `label_basis`, `identity_status`, `role` (`environment`, `rigid_object`, `deformable_object` or `unknown`), `required_deliverable` and whether the record mixes multiple instances.

Treat the role as an evidence-based hypothesis. Confirm expected motion from observations even when a label suggests it.

### 5.2 Visibility and per-frame correspondence

Refer to the per-frame table in `observations_file`. Each row includes at least `frame_index`, `source_seconds`, `image_ref`, `mask_ref`, `cloud_ref`, `camera_ref`, `visibility` (`visible`, `partial`, `occluded`, `out_of_frame`, `missing` or `unknown`), `identity_consistency`, valid measurements and reasons for missing data.

Record occlusion separately from disappearance and missed detections separately from stillness. Treat an empty cloud as missing extent evidence.

### 5.3 Space and shape

Record representative times and why they were selected. Cite same-frame evidence for visible bounds, centers, spans, outlines, planes or axes.

Record `visible_extent` separately from `full_object_extent` and require evidence for the full extent. Note whether parts, connectivity, thickness, openings and the back surface were observed.

For each interpretation, record the `claim`, `classification`, `source_refs`, `alternative_explanations` and affected modeling decision. Check contact or support separately from AABB overlap.

### 5.4 Motion

Record `observed_changes`, `candidate_motion_type`, `source_time_range`, track coverage, quality of correspondence across frames, intervals of occlusion and ambiguities between camera and object motion.

Explain the choices among `translation`, `rotation`, `deformation`, `skeleton` and `unknown`. Treat ICP as an estimate and independently verify rigidity and identity even when its residual is low.

For interpolation, record supported anchors, intervals, method, boundary handling, the longest gap and unobserved regions. Consider non-skeletal motion when joints are unavailable. Label any inferred motion as a candidate and identify the evidence behind it.

### 5.5 Modeling and validation handoff

Record the Blender object name or planned ID, independently editable parts, a suggested method with its evidence, the next concrete coding step, check times, comparison sources, expected observations and how to diagnose a failed check.

A modeling agent can change the suggested method in response to execution feedback and should record why.

## 6. `environment_and_relations` — Environment and object relationships

- `static_candidates` — Cross-frame evidence for static behavior, camera error and stability measures. Verify static behavior independently of residual points.
- `background_fusion` — If used, record which points were kept or removed, the number of supporting frames, coordinate transforms and coverage gaps. Identify any single-frame background explicitly.
- `pairwise_relations` — Compare objects at the same time. Record the evidence type for spacing, contact, support, occlusion and relative motion.
- `scope_exclusions` — Structures omitted from reconstruction and the reason. Account explicitly for unsegmented areas.
- `background_stability_checks` — Check static objects for unintended animation in renders and verify whether fixed background points stay in place across frames.

## 7. `decision_queue` — Actionable modeling steps

For each decision, include `decision_id`, `object_ids`, `question`, `evidence_refs`, `measured_facts`, `interpretations`, `unknowns`, `recommended_next_action`, `alternative_action`, `expected_artifact`, `validation_refs` and `priority_reason`.

Give a concrete action, for example, adjust the object's width using the recorded camera and outline at a known time, leave the depth uncertain and compare the projection at that time. Cite measurements and paths that exist.

Prioritize consequential decisions with testable evidence. Reuse inspected images where possible and begin the first candidate when the relevant evidence is sufficient.

## 8. `joint_validation_plan` — Shape and motion checks

Organize checks by object and time. Try dynamic candidates while outstanding static geometry checks are still documented.

For each check, record `check_id`, its goal, `source_time`, `source_ref`, `candidate_ref`, method, threshold and rationale, result units, `status` (`not_run`, `pass`, `fail`, `unknown` or `not_applicable`), result path and limitations.

Cover the following checks.
- Outline, position and visible depth using a matching camera and time. Measure point-to-surface error using the actual surface.
- Timing correspondence, pose and shape changes, continuity and identity through motion.
- Stability of static backgrounds, independent object editing, valid topology and animation data, and playback of the exported result.
- The observed patch when only part of a surface is visible. Report metric accuracy only when the metric scale is known.

A failed dynamic candidate can be kept for diagnosis. Record acceptance separately. Retain existing static constraints, reassess which objects and times they apply to, and keep failures visible.

## 9. `gaps_and_conflicts` — Gaps and conflicts

For each gap, record `affected_objects`, `time_range`, `missing_or_conflicting_evidence`, `effect_on_output`, `whether_candidate_can_continue`, `requested_next_evidence`, and the fallback with its expected error.

Distinguish adapter and execution failures, geometry errors, missing observations and ambiguous track identity. Rerun old checks after the checker is repaired.

## 10. `handoff_summary` — Summary for the modeler

Briefly state what to build, which evidence can be used directly, which findings are inferred, up to three priority actions, coordinate and time constraints to retain, and what is still missing for motion delivery.

## 11. `execution_review` — Separate post-run review

Keep source facts intact. In the execution review record the `run_id`, input evidence versions, scripts and artifacts, actions, check results, evidence for failures, remaining unknowns and the next step.

For `skill_revision`, record `base_revision`, `change_needed`, `rule_change`, when it applies, paths to supporting results, counterexamples or limitations, and its effect on existing evidence. Record `unchanged` when the run yields no new rule.

## Optional free-form summary for video projects

Older projects may contain this summary alongside their individual decisions.
```json
{
  "packet_meta": {"schema_version": "dynamic-evidence-v1", "revision": 1},
  "delivery_contract": {"user_goal": "", "current_completion": "not_started"},
  "source_catalog": [],
  "coordinate_time_contract": {"units": "unknown", "transform_ref": null, "timeline_ref": null},
  "object_catalog": [],
  "environment_and_relations": {"static_candidates": [], "pairwise_relations": []},
  "decision_queue": [],
  "joint_validation_plan": [],
  "gaps_and_conflicts": [],
  "handoff_summary": ""
}
```

Use the versioned claim format above for decisions that later rounds may correct individually.
