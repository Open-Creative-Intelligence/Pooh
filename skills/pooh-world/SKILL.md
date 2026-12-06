---
name: pooh-world
description: Build and edit shot-ready 3D previs sets in the Pooh director workspace from reference images and video. Use for scene layout, editable actors and props, camera matching, blocking new action and shots, and reviewing Blender and GLB exports.
metadata:
  version: "0.3.28"
---

# Pooh World: 3D Director Workspace

Build editable previs sets for the director workspace. Match the layout, camera and action to the source or the director's instructions. Add detail only where it affects a shot, contact or scoped scene edit. Deliver the profile in `evidence/brief.json`. New photo projects default to reference colors and the `renderable_3d` profile. The `white_model` profile uses neutral untextured geometry with actor identity colors and facing marks.

Follow [Renderable delivery and display modes](references/delivery/renderable-delivery.md). Keep agent-facing instructions and new technical documentation in English; communicate with the user in their preferred language.

For a new video previs, use the first round to make three director decisions inspectable.
When the modelling turn includes paired original and labelled tracking views, inspect them before assigning actors. Use the linked frame inventory for the source index, PTS and SAM IDs. Identify each shot's participants from clothing, actions, occlusion and interactions. Cite the decisive frame and track in a saved identity claim. Recheck both sides of each candidate cut on the original; keep ambiguous links and untracked foreground figures explicit. Use the original frames when registered tracking is unavailable.
Before the first Blender save, call `prepare_scene_evidence(frame_index=...)` at a decisive original view and save one named claim with `save_modeling_evidence` (stable `claim_id`, `base_revision=0`). Cite the frame image and the matching mask, depth metadata or region measurement. State how it changes blocking, facing, occlusion, a cut or a visible exit. Use the original image for what is visible outside the inference crop. A missing mask after an occlusion alone cannot establish an exit.

In that first save include the selectable moving subjects and a tagged, perspective video source camera in model coordinates alongside the director camera. Check `work/source-cameras.json` after export. Compare the saved camera view against the original at the decision time, on both sides of a hard cut or exit when relevant. Update the claim with that comparison or explicitly leave it pending. Check each exported person's identity colour and the front marks required by its representation. For close shots inspect which face or limb remains visible, even when overall placement and track IDs agree.

Every independently movable subject, including an animal, needs its own persistent root with
`asset_label` and a unique `asset_id` in the **exported GLB node extras**. Put all articulated
parts beneath it. The white-model export fills a missing ID on an explicitly labelled root.
For a crowd or a partly hidden subject, verify one complete group can be selected in the
director stage and compare its visible silhouette at the beginning, key action and end.
Give the director a readable display label while keeping the person's material and source
identity attached to its carrier. Check the actual body colour and its tier-specific front marks.
Reference panels showing masks, depth or normals are diagnostic views of the same source.
Keep these panels out of the editable set and the list of physical cameras.

For video work in this workbench, use the original video and decoder PTS, SAM 3 instance masks,
and VGGT-Ω cameras, depth and high-confidence world points. Read the raw depth confidence,
the frame-local cutoff and the fraction of each subject it supports. Use those points to fit
layout and depth, and use the original view for composition, motion and missing support.
Set `camera['pooh_source'] = 'video'` on the perspective camera matching the original.
For a filmed display, bind the depicted action to its screen and track the housing in the room.
The current native video pipeline operates without MoGe. Never substitute a binary validity
mask for raw confidence. For every video-to-4D generation and edit, including actor representation changes, apply the
[video delivery review](references/delivery/video-delivery-review.md) and its
[workbench frame and mesh checks](references/evidence/framewise-video-previs.md).

## Where things are

| Folder | Read it for |
| --- | --- |
| [references/evidence/](references/evidence/) | Understanding the inputs: images, video, multi-view, depth/normals, source cameras |
| [references/modeling/](references/modeling/) | Blocking scenes and building editable set pieces |
| [references/repair/](references/repair/) | Edits, user feedback, painted selections, fixing wrong shapes |
| [references/sculpt/](references/sculpt/) | Optional local refinement for an in-scene edit |
| [references/motion/](references/motion/) | Animation, joints, contacts, motion paths, animated layouts |
| [references/delivery/](references/delivery/) | Materials, UVs, export, acceptance and reruns |
| [references/tools/](references/tools/) | Runtime environment and bundled Blender operations |
| [examples/](examples/README.md) | User-approved edits to start from: script, strokes, before/after |
| [scripts/](scripts/) | Actor motion and contact checks, scene review, run records, and optional local edit helpers |

## Furniture layout and source-camera review

First use prepare_scene_evidence to inventory the current reconstruction bundle. Check available,
selected frame/object status, actual source files, coordinate frame and coverage. available=true alone
is not enough if the selected region has no usable points. A raw cloud or photo alone does not meet
measure_scene_layout or overlay_scene_cloud's reconstruction-manifest requirement.

With usable evidence for the requested region, measure the main visible furniture with
measure_scene_layout before building photo or video sets. The following cloud review applies only
to supported source views and usable reconstruction evidence.
Reserve at least one SAM prompt for visible major furniture and cover tables, chairs, screens, cabinets, podiums
or vehicles that determine the layout, within eight prompts. Fit editable geometry to the measured lines, arcs
or rectangles. Use floor-relative residual slices when tracks are missing. Preserve observed gaps in the evidence.
Before delivery run overlay_scene_cloud with the layout report and matching asset labels at three or more distinct
source views showing the set (all available views for fewer than three photos). Inspect each source/model/cloud
triptych and the aligned top view. Repair broad red regions or mismatched contours and repeat the same views.
Document unresolved regions with evidence for occlusion, motion or cloud noise. Report cloud_explained and
model_unsupported with counts, threshold, image paths and visibility limits. Unobserved surfaces are unverified.

If the manifest is missing/invalid or the required points, calibration or matching views are unavailable,
do not call dependent measurement/overlay tools or retry without new evidence. Report the missing input,
affected objects/views and blocked step. Obtain/import 3D evidence only within the user's authorization;
otherwise pause the dependent reconstruction and request it. Do not fabricate a manifest or silently
switch to image-only reconstruction. Continue with an image-based estimate only if the user explicitly
permits it, disclose the method change and mark dimensions/cameras inferred and unverified. Independent
authorized edits may continue without claiming measured reconstruction. Other measurement tools
require their own supported inputs: existing 3D evidence in another format may use its matching tools
within the requested method, with evidence and limits disclosed. It does not make the bundle-specific
measurement and overlay tools available.

## Shared capabilities

For an operation needed by the current shot, consult [Blender capabilities](references/tools/general-blender-capabilities.md). Choose operations that apply to the current scene, contacts, and camera coverage, then validate the candidate.

## Choose the workflow

- For narrative continuations, offscreen events and alternate-angle replays, use [Story extension](references/story/extension.md).

- Images, video, or scans: [Evidence and generation](references/evidence/evidence-and-generation.md). Begin with one coarse model per object; keep static structures fixed and dynamic objects moving continuously as coherent objects.
- Video or several photos with GPU evidence (VGGT-Ω cameras, depth and high-confidence points, SAM 3 masks): read [Multi-frame evidence](references/evidence/multiframe-normals.md).
- For a single photo, read [Single-image evidence](references/evidence/single-image-evidence.md). The native runner uses the configured geometry model and SAM 3 on a shared image grid. The input camera origin and metric scale remain undetermined.
- Complete scene, missing background, or disconnected parts: [Scene understanding](references/modeling/scene-understanding.md) and [Measurement and refinement](references/modeling/measure-model-compare.md). Establish descriptions and relationships, not merely independent planes.
- Existing scene, screenshot feedback, or local refinement: [Editing](references/repair/editing.md). Identify the selected version and object, then modify a new candidate.
- Execution or environment migration: [Runtime and capability status](references/tools/runtime.md). Guidance is not an implemented adapter.
- Acceptance, reruns, or skill improvement: [Validation and learning](references/delivery/validation-and-learning.md). Record versions before execution and evidence/failures afterward; updating instructions does not improve old outputs automatically.
- Render guide to stylized/realistic video: use the video branch in runtime.md only when requested. Generated video is not evidence that 3D reconstruction passed.
- Metric measurements, normals, or new camera views: [Metric evidence and view images](references/evidence/metric-and-view-images.md). Separate measured evidence, geometric guidance, and generated candidates.

For new reconstruction, read [Visual-first modeling](references/evidence/visual-first-instructions.md). Understand the complete image scene → prepare segmentation prompts and an instance plan → use point clouds to help establish layout and relationships → model/refine primarily against images → compare images/masks from the same view → perform local corrections. These instructions do not establish that automatic planning, cross-view identity, or visual quality has passed. Do not use an old white model as the target for a fresh reconstruction. Local edits affect the relevant structures only.

Do not run temporal tracking for static objects or scenes, including static video backgrounds. Use per-image SAM segmentation and establish cross-view correspondence from originals, reprojection, and reliable point clouds, not track IDs. Only genuinely moving subjects use tracking. Preserve old static tracking files as history, not new reconstruction evidence.

## Build and repair set pieces

- For props, architecture and visible subjects, use [scene structure](references/modeling/scene-understanding.md) and [set-piece checks](references/modeling/object-method-selection.md). Confirm scale, support, orientation and occlusion from the shot camera. Keep every independent set piece selectable.
- For scoped shape or connection fixes, choose the smallest appropriate operation from [set-piece repairs](references/modeling/object-operation-recipes.md), [control meshes](references/modeling/control-mesh-editing.md) and [local surface repair](references/repair/local-surface-repair.md). Where the shape is ambiguous, use [multi-view construction](references/modeling/multiview-object-reconstruction.md) to inspect the source from another angle.
- For timing, contacts, camera paths or layout edits, use [animation and layout](references/motion/animation-layout-course-recipes.md), [continuous geometry](references/motion/continuous-geometry.md) and [local changes and continuous scenes](references/motion/animation-layout-advanced-recipes.md).
- For repair checks, materials and export, choose from [bundled Blender tools](references/tools/blender-tools.md) and [advanced Blender operations](references/tools/advanced-blender-operations.md). Apply material workflows when the delivery profile requests them.

## Explicit static-scene completion

When the user asks to imagine missing environment from images and the current scene, use
[Static-scene completion](references/modeling/static-scene-completion.md). This authorizes plausible
unobserved static geometry for that request; preserve image-supported structures, dynamic
subjects, cameras and timing. Keep inferred additions separately editable and deliver a
new candidate. This is an opt-in editing mode, not a default for all reconstruction.

## Motion and deformation

When the director selects a GLB person, bind `motion_beats` to the selected carrier. Each beat specifies `start`, `end`, free-text `action`, `template`, `target`, `body`, `head`, `speed` and `contacts`. Targets can refer to marked points or scene objects. Each contact identifies a hand or foot, a target and the interval of support.

Use `stand`, `walk`, `run`, `jump`, `vault`, `climb`, `sit`, `rise`, `fall`, `get_up`, `turn`, `wave`, `point`, `push` or `take`. For an unfamiliar action, supply timed `poses` directly under its own action name. Choose travel, support, contact and timing from this request and the selected scene. The headless Blender worker measures the set and bakes the articulated person.

For a director-stage review, read the subject, timestamp and value from the stage health check. When it identifies a system fault, stop revising camera parameters and report the observation. Compare projected height and the original video frames when judging action and attention.

Review a shot and profile frame per beat for the line of action, rhythm, speed and weight, storytelling contacts, and body and head direction. Check wall intersections, unsupported stance and sunken feet. Retry once and save the result in `work/motion-check.json`. Continue a failing candidate through Correct using its beat sheet, images and measurements. [Beat format, movement vocabulary and correction procedure](references/motion/director-beats.md)

Use the bundled articulated person and action templates for people in both video reconstruction and photo-directed motion. For video, [measure each person's beats from the original](references/motion/action-and-facing.md#plan-video-beats-from-the-original) using decoder PTS, the per-frame SAM 3 route, independent head and body evidence and observed contacts. For a photo, anchor the starting pose in the image and author subsequent beats to the direction. Apply the [five motion checks](references/motion/action-and-facing.md#five-motion-checks) to each person at each beat from the shot camera, fixing failures first.

For sharp slivers or twisted limb connections, read [Deformation versus motion errors](references/motion/deformation-vs-motion.md). Isolate mesh construction from pose estimation. Animate in the dependency order of [Previs acceptance](references/delivery/previs-acceptance.md#order-of-work) (root and balance, planted feet, opposing limbs, contacts, props, gaze, camera last). Action and framing may inform the director-stage display default described below. Preserve the observed gait, arm swing and foot contacts over the clip. Rigid segments are never a reason to reduce motion.

For elbows, knees, or two-link chains switching bend sides or flinging near extension, read [Joint-pole continuity](references/motion/joint-pole-continuity.md). Check endpoints and poles; distinguish mesh errors, observation jumps, and solver flips. Fixed lengths and average silhouette scores cannot replace temporal evaluation. Do not automatically impose a fixed speed limit.

For jumps at contact transitions, rolling toes penetrating the ground, scale changes along paths, or Blender/GLB timing mismatch, read [Synchronized motion, contacts, and paths](references/motion/synced-motion-contact-recipes.md). Repair control relationships and export before interpolation. Global smoothing must not hide errors.

## Default completion scope: enough for previs

Build what the shots need, then stop and hand in. A previs set is done when, seen from each shot camera at film resolution, someone who never saw the source can tell within a second who is where, what they do and how the camera moves. Make these right:

- Layout and masses: ground, walls, the main objects, their size relative to people (about 10 %), and who occludes whom.
- Anything people touch, stand on, walk into or are hidden by: rails, doors, steps, water surfaces, seats.
- People: place, height, facing, path, timing and pose; contacts (feet on the floor, a hand on a back).

For Scene and 4D work, use [Previs acceptance](references/delivery/previs-acceptance.md). For animated shots, review the exported performance against the original at each change of action and run the [moving-subject clipping check](references/motion/motion-clipping.md) on the saved scene.

Do not spend the round on texture, small hardware (anchor plates, mullions, saddles), surfaces no camera sees, exact metric scale, or far background beyond simple masses. Too many loose parts also make the scene hard to select.

### Human representation in white models and director shots

For every newly generated person, including distant crowds and standing figures, import the bundled [previs_person.py](scripts/previs_person.py) from `evidence/pooh-skill/scripts`. Call `parts = previs_person.build(prefix, height, index, representation='full')`, then `previs_person.stand(parts, height, at, facing_deg)`. Keep the articulated head, chest, hips, arms and legs editable throughout the shot. Preserve an existing custom character during a scoped edit.

Scale only the whole figure uniformly. Never stretch a torso, arm or other individual part to improve silhouette IoU. Convert adult standing height (typically 1.5–2.0 m) to reconstruction units using a visible door or table, and report the reference and its uncertainty. For a close-up, check distance, framing, pose and occlusion. Review `person_proportions` in the common-sense check.

The director can change the display after generation. When the user selects a block count under dynamic structure, set only `parts['carrier']['pooh_representation']` after building the full figure. Keep its geometry tier, animation, identity material and part properties. The director's `one` display shows one identity-coloured pillar and a front bar, `two` shows head and torso with front bars, and `full` shows the articulated performance. Action and framing inform the director's automatic display default (full for a close-up or gesture, two for a supporting walker, one for a distant crowd). Dialogue display changes apply to the selected individual or crowd via `actor_set`, `crowd_set` or `person_representation` for a GLB person. Check the chosen shot display, colour and local +Y facing bars at two headings or times. Export the editable source person's custom properties.

On a full figure, parent every worn mesh to the corresponding part returned by `previs_person.build` in its fitted pose. Hair and ears follow the head, the jacket and collar follow the chest, and the belt and sheathed prop follow the hips as one assembly. Fit each sleeve to the upper arm and forearm on its physical side, and each trouser leg to the thigh and shin. Model overlapping sections at the elbow and knee so the silhouette bends with the joint. A held prop follows the holding hand. Verify the dressed silhouette from the shot and profile cameras during a gesture with the carrier planted.

The set stays neutral (white and greys), so people stand out.

### Following a visible person in source video

1. Call `measure_video_actor_routes` first. Read the returned route, verify the person’s track and use it to place the carrier at original PTS. Only then call `measure_video_actor_poses` on that verified track. It splits long measurements into windows automatically. Start with SAM 3D Body, then use MediaPipe 3D for missing observations. MediaPipe 2D is an image-plane reference only.
2. In the Blender script call `previs_person.follow(parts, '<report path>', track, source_camera)` with the exact file path returned by the tool. Never modify the pose data or the report. Never pass a decoded dictionary or synthesize limb directions for follow(). Inspect SAM projection evidence, including shoulder support when hips are cropped. Keep inferred chest yaw and off-screen limbs explicit.
3. Apply the same procedure to an adopted or keyed scene on every 4D or correction request when 3D observations exist and the carrier has missing or zero `pooh_follow_frames`. Existing keyframes alone do not demonstrate measured poses. After follow(), manually repair only contacts, beats, props and occluded or unobserved parts. A person whose body is unseen in the original (such as the first-person camera wearer) needs no follow record.
4. After follow, call `previs_person.settle(parts, track, source_camera)` for each carrier. It reads registered masks and shot boundaries from the route reports. Pass additional Blender cut frames with `cut_frames` when known. Keep the original follow height on airborne or unclear frames. After moving any actor, scenery or prop, repeat settle, export the blend and GLB, then call `check_actor_environment`. Inspect the original-camera pairs and below-floor view in `work/checks/actor-environment.json`. Repair missing supports, placement, contacts or prop bindings and rerun. For each remaining issue pass its ID and source-based reason (including occlusion or effects) as `explanations` to the checker. Record before and after counts. Preserve observed pose data and limb angles throughout contact repairs.
5. Inspect the exported GLB carrier extras. Report each person's keyed frame count (`pooh_follow_frames`), the counts by source (`pooh_follow_sources`) and any unsupported limbs (`pooh_follow_limb_frames`). Run `check_common_sense` and report whether `pose_not_followed`, `pose_report_modified` and `pose_report_missing` occurred.

### Sculpt refinement only on request

Use native sculpting only when the user explicitly requests a local sculpt edit. General refinement, blocking, camera, pose and timing requests do not require sculpting; choose the edit operation that addresses the requested result. Follow [local sculpt refinement](references/sculpt/per-object-native-sculpt-refinement.md), [native Blender strokes](references/sculpt/native-sculpt-execution.md) and [repair evidence](references/repair/repair-execution.md). Preserve the rest of the scene and recheck its shot framing, contact and timing.

### Rounds

A round has a time budget (about five minutes). Export an editable, continuous version early, then improve it, so there is always something to hand in. The user continues with Refine (more detail, keep what is right) or Correct (fix what is wrong against the source, add no detail); each continuation starts from your previous candidate in `work/`.

## Every run

1. Identify new construction, local edit, rerun, or comparison, and static/dynamic scope. Preserve the user's selected subject and representation; do not inherit a human, skeleton, or replacement subject from an old case.
2. Inventory actual inputs, versions, and environment. Create a new output directory and use `scripts/run_record.py` to record the skill snapshot, input hashes, and scripts. Check code/model/GPU availability rather than assuming it.
3. Establish scene description, objects, connections/support/openings, and same-frame evidence. Build continuous blockout and overall motion before refinement. Perfect static geometry is not a prerequisite for starting a dynamic candidate.
   Put each independently editable person, animal or set piece under a named root with `asset_label` and a stable `asset_id`. Parent its parts to that root so the director stage can select it as one object.
4. Use the current entry point or write a case script. Record accepted/rejected spatial evidence and inferred completions. Do not independently remodel the same object every frame.
5. Compare images, occlusion, layout, motion, and background coverage at matching times/cameras; correct specific discrepancies. After each export run the `check_common_sense` tool (floating, sunk, ground pieces that do not meet) and fix what it lists before handing in; the workbench runs it again on the candidate and gives it to Correct. Show failed candidates with unresolved issues rather than labeling them complete.
6. Place the source cameras for every photo or the video you modelled from: [Source cameras](references/evidence/source-cameras.md). Save the editable scene, preview model, evidence, and run records; make the synchronized comparison MP4 when asked or in a final pass before acceptance, not every round. Verify web playback/download separately. Report queued work as queued or running, not finished.

## Evidence and reporting invariants

Pass the original measure_video_actor_poses report path directly to previs_person.follow. Never rewrite its observed limb directions or substitute procedural movement for measured keys. Preserve the report hash and per-segment counts on export.
For a cropped actor, check each projected joint on the registered mask. Use a supported shoulder pair to check shoulder tilt. Review a shoulder outside the mask individually. A pair of projected shoulders alone leaves chest facing and depth uncertain. Keep inferred limbs for continuity and use the exported `pooh_follow_part_evidence` to distinguish them from segments with mask-supported endpoints.
When correcting an animated figure, preserve its fitted shoulder sockets and use its existing pose for hidden limb directions. The receipt lists these parts under `existing_pose_prior`. A fresh figure can use SAM model completion.

- In a workbench round, list inherited decisions with `read_modeling_evidence` and open the relevant claim IDs. Apply each within its cited subjects, camera and time. Revisit changed or missing sources. Compare the original view and the candidate as described in `check`. Record the outcome and the comparison file in `check_result`. On correction, update the affected ID with `save_modeling_evidence`, its current revision, the reason and the source files. Keep an occluded contact or ambiguous facing marked unknown until a shared view resolves it.
- Distinguish original frame index, PTS, and sample index. Keep cropping/scaling synchronized with intrinsics and preserve explicit pixel mappings among originals, SAM masks, depth, and point clouds.
- Label observations, optical-flow propagation, interpolation, short holds, and generated completion separately. Animated point-cloud transitions are not newly reconstructed frames.
- Maintain stable object identity, coordinate convention, dimensions, and a motion root. Allow evidence-supported leaning, lying down, or rolling; stability does not mean forbidding motion. A silhouette's long axis does not determine front versus back.
- Predicted metric depth is not measured scale. Do not directly mix MoGe camera-space points with VGGT world points. Apply the same scale transformation to camera translations and geometry.
- Constrain backgrounds with evidence across frames. Missing points are not final scene holes and do not justify inventing furniture from another case.
- Record point confidence, mask scores, and cross-frame consistency separately. Raw confidence is not a calibrated probability. Mark unavailable historical data as unavailable. After filtering invalid points, still reconstruct visible structures with sparse support.
- Fresh reconstruction does not use an old white model or animation as a fitting target. Reuse provenance-checked raw evidence when appropriate and state whether prediction models ran again. Preserve the selected original scene for local edits.
- Evaluate subject identity, part detail, and motion authenticity separately. Successful build/export or high mask overlap does not establish visual acceptance.
- Do not describe skill edits, prompt changes, or passing tests as improved reconstruction quality. Report implementation, actual execution, output quality, and remaining work separately.

## Continuous improvement

After a failed director-stage check, apply [transfer and generalization](references/delivery/validation-and-learning.md#transfer-and-generalization) to choose a revised operation. Keep isolated mechanism tests separate from scene acceptance.

This skill guides execution; scripts perform inference, Blender operations, and export. Load detailed references when needed. Keep case records and promote only verified, transferable changes to shared instructions/tools. Preserve the previous skill snapshot and concrete reasons for changes. Read runtime.md before execution; implement missing adapters explicitly rather than silently substituting generated video.
