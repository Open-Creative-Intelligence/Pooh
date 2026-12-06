# Evidence and generation

When specific modeling operations are needed, select objects with [Object Error → Modeling Operations](../modeling/object-operation-recipes.md), scenes with [Building the scene](../modeling/scene-understanding.md#building-the-scene-structure-before-props), and dynamics with [4D: continuous geometry](../motion/continuous-geometry.md) and verify. Derive the scene from the current input.
## Create a unified evidence package

Complete the new build by organizing the visible range, objects, and relationships according to [Scene Understanding and Spatial Structure](../modeling/scene-understanding.md). A list of independent plane objects is insufficient to represent a continuous background.

Record source file hash, source frame number and PTS, sample number, image size, and crop/scale matrix for each shot. Log mask object ID, source method, and valid region; ID is for tracking association, not automatically equal to semantic identity, nor does it represent point-to-point correspondence. Establish new spatiotemporal associations at shot cuts.

- Static objects use SAM image-by-image segmentation, do not run video tracking, and do not use static track IDs. Cross-frame correspondence is verified by appearance, camera, and reliable point cloud; do not merge by array index. Only dynamic subjects use SAM video tracking; handle in/out of frame, occlusion, and ID switches; visibility loss does not mean model size becomes zero.
- VGGT-Ω supplies the cameras, camera-axis depth and common-world geometry for both photos and video. Use the raw depth-confidence map, cutoff and its coverage of the very region being measured. Retain the original view and SAM 3 mask when a subject has little depth support.
- Existing metric imports have their own camera, units and source hash. Read [Single-image evidence](single-image-evidence.md) when identifying these historical records.
- RGB original provides categories, outlines, orientations, actions, and background coverage clues. Invisible areas in single frames are checked with other frames; always invisible areas can only be marked as assumptions.
- Pure video is in explicit comparison mode. Report missing data or calculate it when the native space workflow lacks data, and do not silently switch to this mode.

Suggest evidence object fields: `object_id`, `static_or_dynamic`, `visible_intervals`, `frame_refs`, `mask_refs`, `geometry_refs`, `position_support`, `orientation_support`, `uncertainties`. This is the recommended structure, not pretending to be an existing unified schema. The current native package and commands are seen in runtime.md.

## Static branch

Recover the support surfaces, floor, boundaries, openings and overall layout before blocking individual objects. Combine visibility across frames. Check floor continuity, railing connections and evidence for doors and windows frame by frame. Render all frames from the same static geometry so the background stays independent of camera error.

Scan packages should retain scale and coordinate descriptions for RoomPlan walls/dimensions, LiDAR meshes, and photo cameras; assume not all inputs contain these data. Prioritize white models for shape, structure, and position over texture creation unless required by the user.

Static objects start with a coarse proxy. Group walls, floors, railings, and other elements by meaningful structures rather than compressing the entire background into a single box. Refinement can be achieved using parametric modeling techniques such as section extrusion, curve paths, and repetitive components, and editable parameters can be saved per object.

## Dynamic branch

Default one-object proxy: fixed local scale, continuous root node position, and overall direction supported by evidence. Orientation and facing direction are separated. Stopping should not be forced towards the direction of the velocity vector. The unsigned mask principal axis may suddenly flip 180° and cannot rely on the unfolding angle to become "true rolling". Real lying down/rolling must be supplemented with directional video evidence.

Use mask to check projection bounds at the same time, relying on reliable depth/point cloud for spatial relationships and grounding; each source frame renders the same model, GPU reconstruction allows sparse keyframes, but intermediate estimates must be marked. Maintain action category and rhythm; smoothing cannot eliminate running, jumping, or rolling.

## From coarse to fine

Keep the same object ID and motion root node, refining the geometry in local coordinates. Add necessary parts/deformations only when required; do not default-subdivide human joints to fit all animals or objects. Apply parent transforms only once, fixing dimensions and connections across frames. Compare the refined version simultaneously with the coarse and original video, retaining coarse fallback.

This phased refinement is a work guide. Check which representation and operations the current tool supports, then validate geometry, motion, and export on the candidate before accepting the result.

## Complete modeling loop

Measure from the original evidence, build the Blender scene and render from the same camera for comparison. Retain editable objects and continuous motion.

See the measurement and detailing tools for individual objects in [General Measurement and Detailing](../modeling/measure-model-compare.md).

1. Count the actual evidence and first determine if it's a new build or local modification. Predicted Camera/Depth cannot be automatically assumed to be measured LiDAR. Check for consistency in time, scale, coordinate transformation, and crop parameters.
2. Set up the full scene layout: ground/support plane, boundaries, openings, top/distant views, pathways, and object occupancy. Use multi-view and reliable spatial data for measurements, marking measurements, image observations, and inferences. Orthographic overview checks structure, same-view checks projections; global error first checks cameras and scale.
3. Output fully editable low-poly model. The gaps in the point cloud cannot become gaps in the final background. The visible range is filled with images, while truly invisible parts are left as assumptions. All objects should be named consistently and static geometry should remain unchanged across frames.
4. Refine outlines, openings, recesses, thickness, connections, and duplicates for each object. Bounding boxes are just a starting point; do not hard-code the generic process with furniture, dimensions, or thresholds from this case.
5. Dynamic objects use the same node and timeline; move them globally first, then refine as required by the user. No need to wait for all static metrics to pass before generating animation candidates.
6. Render actually, view original and candidate, record maximum specific difference, locally adjust and re-render. Check static multi-views and video representative moments; no true calibration, clearly non-coincident views, cannot fake pixel alignment.
7. Save input hash, transforms, object evidence, scripts, comparison images with limits, candidates to be accepted by the user. This loop has entered Codex/API's shared execution command, and automatic quality and cross-case effects still need to be practically verified.

## View and Edit

Pooh Studio defaults to displaying the scene in a full 3D viewport. Orbit, wander, object selection, and box selection reuse the same scene; original image comparison, scene/version, and edit panels expand on demand. Any visible area can initiate local reconstruction requests; current view, markers, time, and reference clipping enter existing feedback packages. Areas with no surface hits only provide sightlines/regions, no faked depth. Edits generate new candidates without baking models due to browsing or opening panels.
