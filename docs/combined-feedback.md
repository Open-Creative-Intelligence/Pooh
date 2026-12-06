# Evidence and feedback for editable 3D scenes

The director workbench produces editable scenes and video previs. Build the visible set, actors and props as a coherent candidate, then refine them against the source. White-model output is an optional profile, not a requirement for every project. A complete candidate is not an accepted result.

## Workflow

1. Inspect representative source frames and changing intervals. Identify the requested scene, actions, camera and edit scope.
2. Measure before reconstruction when suitable evidence exists. Check the source image, masks, coordinate frame, scale and local point reliability before using measurements to place or size objects. Reuse unchanged evidence. Label image-derived estimates and hidden structure as inferred; never invent a measurement to fill a missing input.
3. Build continuous, editable geometry for visible surfaces. Missing scan samples do not imply holes. Keep provisional hidden parts easy to replace.
4. For an early animation candidate, `begin_scene_animation(candidate_only=True)` retains unresolved static diagnostics. The strict default path still requires its declared checks to pass. Neither path accepts the scene for the user.
5. Compare at matching times: source views for composition and action, free views for thickness and intersections, and reliable same-object/same-frame points for spatial diagnostics. Correct bounded issues rather than enlarging geometry to absorb points.
6. Retain observations, changes, rejected evidence and unresolved checks with the candidate. Review against the source before acceptance.

## Region evidence

`organize_combined_feedback` accepts 1–8 bounded observations. Keep observation, interpretation, proposed edit and counterevidence separate. Record these fields when relevant:

| Field | Meaning |
| --- | --- |
| `object_name`, `reference_bbox`, `pair_ids` | Object, normalized image region and actual comparison pairs |
| `region_status` | `observed_surface`, `occluded`, `unobserved`, `reconstruction_failed`, `confirmed_opening` or `unknown` |
| `visual_support` | `visible_surface`, `visible_opening`, `visible_absence`, `not_visible` or `unknown` |
| `point_reliability`, `point_reliability_reason` | Local reliability assessment and its reason |
| `proposed_action`, `completion_basis` | Intended correction and any assumptions behind completion |

Unknown reliability remains unknown. `visible_absence` requires positive image evidence that the target is absent; it does not mean that no points were detected. Opening/removal proposals need image support. Unseen completion needs an explicit hypothesis and remains provisional. Image-supported openings must not be filled just to make a closed model.

## Ranking and review contract

`prepare_feedback_pair` uses reconstruction cameras and timestamps. Inspect both returned images with `view_scene_image` before submitting observations. The combined-feedback tool checks current scene, image and calibration hashes and rejects stale or unread pairs.

The implementation in `src/spatial_harness/agent/combined_feedback.py` uses:

```text
priority_score = (severity / 3) * confidence
sort descending by (priority_score, eligible point_deviation)
```

`severity` is 1–3 and `confidence` is the model's self-reported value in [0, 1]. The visual score is the primary key. Reliable point deviation is only a tie-breaker for equal visual scores; it is not added to the visual score. An unavailable tie-breaker sorts below an eligible one at the same visual score.

Point deviation is the mean of `1 - observed_surface_coverage` over eligible measurements. Eligibility requires current-scene, same-track, matching-frame measurements, finite coverage in [0, 1], and an explicit `reliable` assessment with a local reason. Partial, unreliable, unknown or invalid measurements remain diagnostic and do not contribute to ordering. Reliability is model-assessed, not ground truth.

Low confidence, unresolved camera alignment, counterevidence or a single comparison time lead to `inspect_before_edit`. Otherwise the tool can return a bounded or provisional completion proposal. Every proposal has `auto_execute=false`; `quality_verified` remains false. Self-review and temporal corroboration are not independent visual acceptance.

## Missing reconstruction evidence

Without the required reconstruction manifest/camera, report the blocked measurement or comparison and obtain the missing evidence within the user's authorization. Do not call dependent tools or silently change the reconstruction method. Only if the user explicitly permits image-based estimation, use source frames and `render_scene_preview` with an explicitly estimated camera instead of `prepare_feedback_pair`. Keep the visual diagnosis with the candidate; it does not pass through the manifest-dependent combined-feedback tool. Missing inputs do not authorize fabricated evidence or establish failure of the whole director task.

`evidence/feedback-policy.json` with `mode=visual_primary_soft` controls diagnostic candidate retention in callers that read this policy. It does not turn failed checks into passes. See [grounded controls](grounded-reconstruction.md) for runtime and output-profile boundaries.

## Reproducible checks

Run `python scripts/check.py` in the configured development environment. `tests/test_combined_feedback.py` covers stale/unread pairs, missing or invalid point evidence, visual-first ordering, reliable-point tie-breaking, provisional completion and protection of real openings. These are offline contract tests; they do not prove generated scene quality or a Blender render. Record the revision, command and actual outcome when reporting a run.
