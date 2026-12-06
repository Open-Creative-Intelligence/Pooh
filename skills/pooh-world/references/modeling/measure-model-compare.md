# General measurement, modeling, and reference

For images, videos, and scan inputs, create and refine. Pooh measures, models, and compares each project's space and image evidence, outputting Blender scenes and GLB.

## Evidence precondition

Inventory the current inputs with prepare_scene_evidence before requesting measurements. Its
available flag is a bundle inventory result, not proof that the selected frame or region has usable
depth/points, calibration or coverage. Check those inputs before calling measure_scene_region,
measure_scene_layout, overlay_scene_cloud or a calibrated comparison. With usable evidence, measure
before reconstruction and retain the reports. If required evidence is absent or invalid, report the
blocked step and obtain it within the user's authorization; otherwise pause that dependent work.
Do not fabricate evidence or silently switch methods. Image-only estimates require explicit user
permission and disclosure of inferred dimensions, unmatched cameras and unverified scale. Other
supported 3D inputs can use their matching measurement tools within the requested method; report
their evidence and limits rather than fabricating a reconstruction manifest.

## Agent handles semantics, tools handle measurement

First, get the actual source frames and object directories via prepare_scene_evidence, then use view_scene_image to review the current images. The agent determines the structure, objects, relationships, the visible range that needs to be filled, and the current region. No additional evidence model required. Do not force room creation if there are no walls outdoors, and do not parent animals/dprops to a character body.

call measure_scene_region:
- frame_index: the actual frame index from the source manifest, not a list index or arbitrary time.
- polygon: original image normalized [x,y] polygon, 0/1 corresponds to first/last pixel center. Due to this image selection, old case values cannot be reused.
- object_id: optional, intersects with the same-frame SAM mask and region; exclude_object_ids: exclude identified occlusion/dynamic objects. Fails if same-frame mask is missing, no silent frame change.
- confidence_quantile: optional, used only if original confidence is available; filter valid points in this region by quantile. Scores are not correct probabilities. Do not strongly filter thin poles by default.
- plane_tolerance: Optional, input scene units. Defaults to 1% of the observed area's diagonal in 2-98% of the scene, just a numerical fit tolerance, not a quality standard.

Return the visible range, center, robust plane candidates, available normals, coverage, pre- and post-filter counts, source file hash, and selection/coverage images in shared world coordinates. Check the images to verify the selection; covered areas are green with samples, red areas lack samples.

Prioritize reading same-pixel depth/valid/confidence; single image supports PNG encoding for depth/normal. Old packages only projected point clouds and did nearest depth filtering, explicitly sparse projection rounded to pixels, not restoring original per-pixel correspondence. Missing confidence keeps unknown. Current tools do not fuse MoGe and VGGT scales, nor cross-frame motion points.

Mix regions, sparse areas, or conflicting normals; adjust the selection, check another view to judge. The plane itself has no ground, gravity, or object semantics; AABB is not a furniture final or complete size. Small fitting residuals only indicate predictive point consistency, not accurate real-world scale.

## From measurement to editable scene

Save the selection and explanation in the scene-understanding/modeling evidence, recording the source frame, measurement report, and observed/inferred/unknown. The area data and specific parameters belong to this project. Reused scripts must not include case-name branches, fixed object IDs, fixed room dimensions, or coordinates from the previous scene.

First, ensure continuous background, boundaries, openings, supports, and main occupancy. Extend proven adjacent faces to shared boundaries, preserving real openings; model structures where point cloud is missing but visible. Treat unknown backs as editable assumptions, not committing to an unseen full view.

Refine each object's outline and construction: thickness, recesses, connections, duplicates. Write parameterized Blender code by the current Agent, and tools do not automatically declare mask boxes as finished. Dynamic objects maintain stable identities, sizes, and continuity over time; animations can be delivered as candidates without all static details being completed first.

When the required reconstruction camera and frame evidence are available, use prepare_feedback_pair to obtain a reference/render of the native frame camera for comparison/rendering, actually viewing both images. Simultaneously review the free overview. Record the maximum specific error, evidence, local modifications, and whether adjacent viewpoints degrade. Camera issues cannot be masked by independently moving furniture. Match source pixel projection, rendering success, file existence does not equal visual quality.

## Local executable entrypoint

Agent's MCP tool name is measure_scene_region. It can also be run from the command line:

```sh
python -m spatial_harness.reconstruction.region_measurement WORKSPACE \
  --frame-index SOURCE_INDEX --polygon '[[0.1,0.2],[0.3,0.2],[0.3,0.4],[0.1,0.4]]'
```

WORKSPACE must contain evidence/reconstruction/manifest.json and the referenced files. The polygons are merely a format demonstration; select from the current image when executing. Results write to work/measurements/unique-directory, preserving original data and old results.

## Validation boundaries

Check same-frame masks, coordinate transforms, incomplete coverage, outliers and unavailable confidence. Measurements support local modeling decisions; they do not establish the quality of an entire reconstructed scene. A new candidate requires its own saved-camera renders and review.
