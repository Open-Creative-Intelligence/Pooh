# Scene understanding, confidence, and continuous structure

Need to perform specific modeling operations? Select and validate as directed in [Building the scene: structure before props](#building-the-scene-structure-before-props); derive the scene from the current input.
First, determine shared coordinates, continuous background, and scene relationships. Preserve existing assets that match the original image; add supports, openings, and contact areas as needed for the shot.

For complete new builds or repairs with blank backgrounds and disconnected modules, have the current executing Agent describe the original image without needing another paid model. Applies to outdoor, animal, and anime scenes; no preset inputs are rooms.

## First establish a description that guides modeling

Check the camera shots, rotations, and occlusion reveals. Write the scene description: space type, visible boundaries, major static objects, dynamic subjects, pathways, and camera coverage. Bind each judgment to source frames, distinguishing observation, inference, and unknown; do not add furniture from the movie name or common room layouts.

Text must be applied to objects and relationships:

- Stabilize object ID, category, static/dynamic, visible interval, source image.
- Floor/wall/top/distant views etc. continuous structures, window and door openings, and actual breaks.
- `must_connect` (continuous boundary), `supported_by` (support), `attached_to` (attached), `opening_in` (opening), `occludes` (occlusion) relationships and evidence.
- Record the geometry status as missing, blocked out, refined or pending review. A part visible in the image remains a modelling task even when absent from the point cloud.
- Modeling Actions: Which faces share boundaries, which components extend to seams, where openings should be retained, and which assumptions need verification from a new perspective.

Use shared world coordinates and camera positions and orientations for layout. Screen-left is local to the current frame. Check metric scale and gravity alignment separately from predicted cameras, which supply no geographic orientation.

## What each kind of evidence supports

| evidence | Purpose | Limitations |
| --- | --- | --- |
| Original video/image | semantic, shape, existence, coverage, action category | A single image cannot determine all depths and hidden structures. |
| SAM mask / track | visible areas, occlusion cues, frame-to-frame associations | ID is not automatically semantic identity, and unseparated regions do not equal static background. |
| Point clouds, depth and confidence | Supported positions, planes, depth and relative measurements | High confidence still needs verification. Missing low-confidence points do not prove a hole. |
| Predict camera pose | same-frame projection, line of sight, and multi-frame shared space | Possible drift; do not move objects to cover global camera errors. |
| Structural relationships | Organize connections, supports, continuous backgrounds, and openings | Rational assumptions should not be labeled as observed facts |

Existing SAM cases primarily segment dynamic subjects and are not yet full-scene semantic maps. When static segmentation is missing, the Agent can build records using original image regions and explicit labels; for complex boundaries, additional SAM targets can be added as needed, without claiming to have all object frame masks.

## Separate filtering and completion

1. Check the actual output files, pixel grids, hashes and filtering rules. Raw `depth_confidence` values are not probabilities of correctness in [0,1]. Choose a threshold from the actual confidence data instead of a universal 0.8 cutoff.
2. Default to the original `valid_depth`, exclude non-finite fractions/deepths and invalid projections; additional percentile filtering must record percentiles, original thresholds, retention rates, and area coverage changes. Do not cleanely remove fine poles or distant walls for point clouds.
3. mask scores, depth discretization, and cross-view consistency are recorded separately. When high scores with geometric conflicts, check time, camera, occlusion, and dynamic pollution first.
4. Areas with visible flaws in the reference image enter the retopology task. True door and window openings, as well as outdoor boundaries, are not unconditionally sealed. Retain inferred tags for invisible areas.

## Coarse models precede detailed decorations

Do not treat individually fitted planes as complete rooms. Establish shared boundaries, supports, and openings based on observed relationships; resolve fitting conflicts by referencing images and camera poses. Static structures remain fixed across time steps.

Render a free overview and source camera view, check for missed visible objects, wall/floor/ledge/joist connections, door/window sealing, supports, and occlusions. Show dynamic candidates if relationships are unresolved, but display incomplete items. After layout and continuity, add frames and borders.

## Building the scene: structure before props

1. Describe the whole space from this case's photos, then use cameras/points for shared coordinates, scale and
   relations. Add props only when supported by the current input or direction.
2. Floors, walls and real connections share boundaries or are explicitly assembled; doors and windows have real openings.
   Continuous does not mean filling every visible passage.
3. Recalculate Normals on an open surface does not guarantee the side you need. In one run, a floor's Solidify grew into
   the room and covered the floorboards and rug; the fix was to set the floor normal from the room's inside and grow
   thickness outward. Check floor bounds, wall thickness and window openings, not just that objects exist.
4. Repeated parts: one correct source, then Array. Give beds, tables, chairs, shelves their own roots; moving parts
   (doors, drawers) get their own pivots.
5. Cushions and sheets: simulate or shape locally when needed, with collision objects, scale and contact distance; check
   penetration and floating. Random noise or uniform sine waves are not observed wrinkles.
6. Keep materials, cameras and lights separate. Judge geometry with a fixed camera and neutral light; depth of field and
   lighting must not hide defects.
7. Check what the browser export supports (modifiers, curves, UVs, materials). Procedural materials do not go into glTF
   as-is: bake them or show a stated simplified material.

## Save observations in the current project

Use the workbench's modeling-evidence tools to save object claims, source frame IDs, observed relationships and the checks that would resolve an uncertainty. Read the tool's current schema before writing. Bind dynamic components to a source track only when the images support that identity.

The distributed workbench does not automatically turn a prose scene description into a jointly optimized architectural model. Inspect shared boundaries, support, openings and rendered camera coverage. Missing confidence remains unknown; do not invent it from an RGB point cloud or claim an old candidate improved without checking the new export.
