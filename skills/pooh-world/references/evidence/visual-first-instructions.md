# Visual-first modelling

Used for new scene creation and full reconstruction. Local edits still retain the accepted scene and unselected objects. The current Coding Agent can directly generate a segmentation plan from the image without calling another LLM.

## Execution order and evidence responsibility

1. Review the original images first, covering main viewpoints, occlusions, and structural changes. Write the object list, shapes, continuous background, support/connections/occlusions, and source images. The list does not rely on point clouds or SAM detections.
2. Generate concise SAM noun prompts, clear seed frames, a modelling use and a reason from the current footage. Record which frames were actually reviewed. Choose categories for this source. Batch segmentation if needed, and keep unsegmented structures on the modelling list.
3. Static scenes (with sequential photos) and static objects within videos do not run temporal tracking; use SAM image per-frame segmentation, ID limited to this frame. Cross-view instance correspondence by original appearance, camera reproject, and reliable spatial overlap, not merged by array index or track ID. Only subjects with actual motion use video tracking, and check occlusion, reentry, and ID switching. Existing static tracking files are not evidence for new modeling.
4. Use point clouds and depth for layout, relative size, depth order, contact and support. Use cameras to match views. Add components visible in the images to the modelling list even when points are missing. Label unobserved surfaces as inferred.
5. Generate a single editable coarse model, then refine its outline, thickness, openings, and connections based on the reference images. Parameterize the box as a coarse model, not replacing the furniture with a dense point cloud mesh or bounding box.
6. Render RGB and visible object silhouettes from the same cameras and compare with the originals and reliable same-frame masks. Judge only visible regions behind occluders and fix track associations first. Record differences, evidence, local changes and any regression in nearby views. Use mask IoU for diagnosis and review acceptance across the evidence.

## Position corrections across views

Occluded point cloud centroids aren't always object centroids, especially for long columns or legs. Don't directly use point cloud centroids as final positions if projection is offset: keep reliable camera and shared structural relationships, and use multi-view visible outlines/axes to correct shared parameters, leaving some views for checking degradation. Update associated parts together to avoid beams staying in place while columns move. Outline axes improvement can't replace thickness, openings, and full shape validation.

## System commands, Skill, and task data

Keep responsibilities, ordering, coordinates, timing and candid delivery requirements in the system or developer instructions. Put interfaces, formats and operating methods in the Skill. Record case-specific prompts, seeds, dimensions, thresholds and relationships for the run. Derive case names, furniture counts and room layouts from the input.

Current page shares the generation rules for `visual_edit_workflow.py` on the Codex/API, with the Codex additionally loading Skill snapshots. Independent execution is performed by the current Agent reading Skills, saving plans, and actual scripts. This rule does not trigger re-running of historical projects and is not equivalent to the runner achieving every step.
