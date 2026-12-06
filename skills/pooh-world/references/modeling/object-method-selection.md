# Stage Props and Components: Select the representation, then select the operation

When specific modeling operations are needed, select from [Object Operation Recipes](object-operation-recipes.md) and follow the [Object: structure first](#object-structure-first); derive geometry from the current input.
Preserve existing reliable scene assets and structure. Props or components should be chosen as rough models, local retopology, or supplements based on source images and lens requirements, and verify their positions, support, and occlusion.

Create standalone scene components for outline, occlusion, and contact. Configure selectable white models or materials as required. Use [local sculpting](../sculpt/per-object-native-sculpt-refinement.md) only when explicitly requested; general refinement uses the operation suited to the visible defect.

## Write the construction plan first

Record for each part: photo evidence, structural type, proposed representation, dimensions/connection references, unknown areas, validation view. Structure and materials separately: printed patterns cannot have holes, real openings cannot be just black. Check common projection errors before using local deformation to fix all camera issues when camera is uncertain.

| Structure/Observation | prioritize | Next step when this is not suitable |
|---|---|---|
| Rules for hard surface modeling, shells, and furniture | Section, Extrude, Inset, Boolean, Bevel | Add support loops for surface transitions, not global smoothing |
| Revolution body | Extrude/Screw, handle rim and inner wall separately | asymmetric attachments are modeled separately |
| pipeline, pole, handle | Curve centerline and sectional sweep | Check twists, self-intersections, and joints. |
| Continuous organic body | Loft between sections or subdivide a low-poly control cage. | Retopologise or sculpt locally if the cage cannot express the local curvature. |
| dense surface with multiple viewpoints/normal variants | Rebuild Reference Surface → Clean Control Mesh → Constrained Fit → Local Refinement | Automatic retopology will lose details and must be compared carefully. Cannot suck all the noise back |
| thin ears, leaves, fabric pieces | Edge loop and midline control surfaces + Solidify | Check for high curvature thickness and self-intersection. not the default ellipsoid |
| Fine Carving/Natural Irregular Details | Local Carving or Displacement, Retain Rough Shape | Cannot Fix Incorrect Layout, Structural Missing, or Camera Position |
| Pattern, color, roughness | UV/Photo Projection, Materials. Mark as approximate when evidence is insufficient | The photo lighting is not purely albedo, so PBR recovery cannot be claimed based on this. |

## Orientation, dimensions and occlusion before refinement

When object silhouettes or occlusions do not match, check poses and scales first, then add details. Applicable for furniture and props within independent Objects and Scenes. Do not require all objects to be aligned to the axis.

- **First, identify the source of the error**: multiple objects offset in the same direction or perspective mismatches? Check the camera, intrinsic parameters, clipping, and coordinate transformations; if a single object is abnormal, check its orientation, dimensions, position, and support relationships. Do not individually distort geometry to compensate for common camera errors.
- **Determining Semantic Orientation with Images**: Identify front/back, up/down, and left/right relationships based on visible features such as cabinet doors, openings, screens, backs, handles, etc. The principal component axis of the point cloud PCA and the unoriented plane normal both have positive and negative ambiguities and cannot individually determine the front side, and flipping 180° cannot be considered an equivalent result. When symmetry or occlusion leads to ambiguity, retain the ambiguity without making unfounded assertions.
- **Estimate Geometry Orientation with Reliable Points**: Filter out invalid depths, low-confidence, and edge mixed points in the same correspondence area, then perform robust plane/axis fitting; record the region, retained points, residuals, and source. Normals must be in the same coordinate system. Low residuals only indicate local approximate coplanarity, not guaranteed pose correctness; cross-check with another view or visible face when available, and do not generalize fixed angles to other cases.
- **Maintain part connections.** When correcting orientation, transform the whole assembly consistently about a defined object pivot. Preserve the relationships among doors, shelves, handles and other parts. After creating objects, update Blender's dependency graph before reading matrix_world or composing transforms. Inspect evaluated geometry before export, especially curve conversion, parenting and non-uniform scale.
- **When Facing the Correct Direction Still Occludes the Target**: Continue checking depth, dimensions, position, and actual visible boundaries. Don't just rotate to make a single view fit, and don't assume occlusion errors mean missing background objects. Adjust dimensions while maintaining support and part connections; reconstruct details when necessary instead of overall stretching.
- **Updated Comparison**: Ensure the camera and lights are aligned, check the target view and available adjacent/offset views, document improvements or regressions in outline, opening direction, occlusion, and contact. Report conclusions based only on the current view when no other observations are available. Static poses do not change with observation frames; dynamic objects use continuous overall orientation, avoiding frame-by-frame independent selection of normal directions that could cause flips.

Record the semantic orientation, fitting criteria, group members, pivot, transform, and remaining ambiguity in the run log, and save the geometry and render before and after repair execution. This rule guides the Agent's operation but does not indicate that the automatic pose solver is active, nor does it guarantee automatic correction of old projects.

## Structural and placement plausibility

Check the object for reasonable structure beyond the original image and spatial evidence. Use common sense to identify contradictions and complete invisible connections; do not cover special arrangements, damages, or designs clearly visible in the photos, and do not assume your familiar layout is the truth.

- **Internal structure.** Identify the object's semantic front and back, part connections and support chain. A chair back sits behind its seat and is supported by the frame. The seat connects to the legs or base. Cabinet doors belong to their cabinet and a tabletop has legs or another identifiable support. Intentional assembly overlaps are acceptable. Parts can remain separate meshes. Verify physical connection independently of shared parenting.
- **Grounding and Support**: Ensure that the load points are in contact with the correct support surface in the current coordinates and scale. The support surface for objects on the table is the tabletop, and suspended objects must have a reasonable hanging mechanism. Do not directly snap all objects to the floor. Check for floating, embedded, and contact errors caused by a sloping base surface.
- **Scene relationships.** Check chair and table orientation, clearance beneath the table, the actual footprint of beds, cabinets and curtains, and necessary openings. A photograph may show a chair tucked under a table. Check that its back clears the tabletop and that the mattress does not intersect cabinetry. Preserve evidence of a genuinely crowded room and narrow paths.
- **Actual Geometry Check**: Geometry evaluated after applying parent transformations and modifiers. Bounding box intersection is used only for screening. Continue to use local sections, surface distance, rays, or mesh intersection for true penetration detection, excluding normal contact and structural assembly. Tolerance is set based on scale, mesh density, and observation error. When the scale is unknown, millimeter-level precision cannot be reported.
- **Fix Order**: First, exclude common camera/coordinate errors, then fix overall object pose and size, and finally fix part connections. Save before-and-after comparisons, check adjacent objects and other views; do not use deleting objects, changing materials, occlusion, or temporarily rotating the camera to hide issues.

Check these relationships after blocking, before refinement, after changes to pose, size or parenting, and again after export. Clearly contradictory candidates can be shown as unresolved. Review geometry and visual quality even after a successful export or complete material delivery. For moving objects, check contact and intersections at relevant times. Static acceptance is independent of creating a dynamic candidate.

Here is the check requirement that the Agent must execute and leave evidence for, without implying an existing general automatic collision/structure checker or old candidate automatic fix.

## Editable object hierarchy and part selection

- Give every independently meaningful object a stable object_id and a transform parent such as a Blender Empty. Keep the backrest, seat, legs and connectors as child parts and record each part_id, owning object_id, semantic front and pivot. Preserve the world transform when parenting and check the existing transform chain before changing a rig or animated object.
- "Whole chair" should not exist only in the script name prefix. Export with parent-child hierarchy and object-to-part mapping, verify position, rotation, scale, and connections after round-trip loading. Do not use Join for semantic grouping, and do not weld all editable parts together for a whole selection.
- UI/tools default parse hit parts to the semantic object root node and move/rotate the entire object as a whole. Edit subparts only in the explicit component edit mode. If the current executor or web page does not support the mapping, record it as interactive connection not established, and do not claim web page support for overall selection merely because Blender created a parent.
- Group desktop items individually and use support relationships to connect the desktop, but do not automatically become rigid child parts of the table. Preserve hinges/pivots for drawers/gates, so they move with the cabinet as a whole during overall movement; door operations only affect the door.
- Validate a single-object transform: all associated parts maintain relative transforms, other semantic objects remain stationary; reapply and validate individual-part edit ranges. Test candidates must not overwrite the original scene; validate exported actual assets, not just in-memory groups.

## Soft objects should not be baked with rounded cubes as the final mesh

Check for visible volume, outline, and wrinkle errors after positioning/orienting the bed, pillows, cushions, fabrics, and other soft items against the reference images. Correct these errors with real shaping if found, without skipping them just because the objects are not characters/animals.

| Exact error | Next step | Retain for inspection |
| --- | --- | --- |
| The pillow/seat pad resembles chamfered bricks. | Use control cages or sections to form bulging volumes and tighten edges. local inflate/smooth correction for indentation and curvature | Maintain the contact surface, thickness, and side profile, without globally inflating it. |
| The blanket resembles a flat surface or wave noise. | Identify the support plane, hangers, and major creases first, then locally shape the mesh/crease. Test cloth simulation under correct boundary conditions as needed. | Point cloud constrains only reliable surfaces. Simulation is not about observing true values; do not fake wrinkles with random noise. |
| The soft cushion back is stiff. | First, express the curvature with surface sections, then locally shape, inset, edge-loop, and blend the transitions. | Maintain the hard framework and check the contact between the seat and the backrest. |
| organic part discontinuity | Improve control topology/continuous volume first, then locally sculpt. Multires provides layered density when necessary. | Do not use high-frequency textures to conceal low-frequency volume errors. |

Tools and parameters referenced to [Object Errors and Operation Recipes](object-operation-recipes.md). Select error areas based on visible evidence from photos, choose scale-related radius/intensity, vertex groups, and directions, record the geometric differences post-execution, and document the before-and-after white models at the same camera position. The vertex displacement script accurately records the algorithm and must not claim to be an interactive brush. Subdivision, chamfer, Boolean, materials, and adding small objects cannot be considered as sculpting.

Use sections, bevels and structural modelling first for rigid tables, cabinets and metal frames. If a soft object still looks stiff and has not been shaped, label the delivery as a blockout or local structural repair with soft-form refinement pending. Where sculpting is inappropriate or the evidence does not support more detail, record the specific reason. In each white-model review, inspect the silhouette, volume, contact and new intersections. Review materials separately. Finish refinement based on visible results, independent of operation count, face count or script success.

### Closed soft bags (pillows, cushions): Cloth with internal pressure

Use internal pressure for a closed bag; an open sheet uses cloth and contact without enclosing pressure.

1. Build top and bottom surfaces with connected side walls; check that it is closed, normals face out and the signed
   volume is positive. Give it enough resolution to bend (not six faces), but not render-level micro detail.
2. Check scale, the thin initial volume and collision surfaces. With scale, animation or parents present, keep a copy
   rather than blindly applying transforms.
3. Simulate Cloth in frame order with internal pressure and collision with the supporting surface. If it collapses,
   find out why (leak/normals, scale, stiffness, contact distance, too little pressure) before raising pressure.
4. Check inflation, contact, spikes and odd wrinkles. Too inflated: lower pressure. Wrong wrinkles: check mesh, material
   and rest shape rather than smoothing the render.
5. Keep the simulation source; bake to a copy with fixed vertex identity. Shape keys or cache must cover every output
   frame with explicit interpolation; after reopening, test out-of-order and fractional frames, not only playback.
6. A pressure simulation is a plausible shape, not observed motion. In video work, positions and motion still come from
   same-frame images, masks, cameras and reliable points.

## Object: structure first

1. Read silhouettes, joints, openings and material boundaries in the photo, and pick a representation per part: control
   mesh, revolved section, sweep, thin sheet, boolean or local sculpt.
2. Apply real operations from the error table. Generating vertices/edges/faces in a script is modeling too; only brush
   calls are "native sculpt". Do not sculpt every object just to tick a box (sculpting is an optional, explicitly requested edit).
3. Keep control meshes and modifiers; bake into a separate export copy. Physically separate parts may stay separate under
   one editable semantic root.
4. Check form with a neutral material first, then UVs, colour, roughness and texture; materials do not fix holes,
   orientation or missing volume.
5. A normal map changes shading, not the silhouette; displacement needs mesh density. MoGe normals are predicted evidence
   with a coordinate convention, not a tangent-space normal map for materials.
6. If the silhouette does not improve, change the construction method instead of adding subdivision or repeating the same
   brush. Judge completion by the task's errors and visible quality, not by the number of operations.

## From feedback to action

- Subdivision results in overly round tip/end edges: Check control loops and end faces, add support loops or local creases. without relying on infinite subdivision levels.
- For a noisy scan, keep a hidden reference surface and build a control mesh. After subdivision, conform reliable regions and inspect displacement and other views.
- The nearest surface mode of Shrinking Wrapping may suck to wrong adjacent faces; the projection mode can limit direction and distance. Exclude or lower vertex group weights for thin slices and unreliable areas. Alignment is not a proof of accuracy.
- Solidify thickness is affected by scaling, normals, and local curvature; check the evaluated geometry, not just the parameters.
- Carving, retopology, mesh reconstruction, and parametric modeling can be mixed. Select based on current error; do not force all objects to follow a single technical branch.

## Default local shaping and refinement

Default is to prototype: construct base mesh → check with same-viewpoint white model → refine if needed. Only add "local sculpting" when the user explicitly requests it for a specific object or region. Different techniques aren't required for every object.

- For organic forms, correct overall proportions, continuous volume and connections before sculpting visible local errors such as an eye socket, eyelid, nostril, lip, cheekbone or clothing fold. Record the object and selection, source-image evidence, radius, strength, direction, executed script or tool and before-and-after renders. See [object defects and operation recipes](object-operation-recipes.md).
- Hair and Braids: Determine the hair amount and braiding structure with curves/sections; only refine local grooves or strand surfaces after the structure is established, without using fine details to conceal outline errors.
- Hard surface: Refine using sections, extrusions, support rings, chamfers, etc., without compromising the structure in the name of "sculpting".
- Depth and Normals: Participate in shaping only after verifying the actual output, coordinates, and valid domain; running inference does not mean modeling is complete. Backface filling for a single image is inference, not restoring a thickened shell as a full, accurate shape.
- Before sculpting, verify mesh density and topology. Subdivide locally or use Multires where needed while retaining the base mesh. Limit the influence with a local mask or vertex group. Preserve animation, UVs and rigging when reworking topology.
- After each local edit, compare untextured renders from the same camera. In side and oblique views, check for new dents, intersections, tears and silhouette regressions. Without an actual side reference, these views establish geometric plausibility only. Revert regressions and try another operation.

List runs separately for actual parameterized modeling, modifiers, local sculpting, and material operations. Only tool calls/scripts that involve local mesh deformation, with pre- and post-geometry evidence, can be recorded as local sculpting; if vertex displacement is via script, specify the algorithm used and do not claim full Blender brush application. Refinement, Boolean, or material operations alone cannot be recorded as sculpting completion.

List the remaining refinements for items that are candidates but are deferred due to the lack of tools, observation, or available budget. Do not declare detailed modeling approval based solely on GLB export or rendering success. This default rule is an execution requirement and does not represent that historical candidates have been refined, nor does it guarantee that sculpting will necessarily improve similarity.

## Verify and stop

Geometry check with the same-camera white model; appearance check alone; retain angles not used for local tuning. Record outlines, true openings, connections, material misprojections, and unseen areas. Export success does not mean quality approval. If this round is only for editability improvement, clearly state, cannot claim more accurate reconstruction. Preserve reference surface when auto-retopology loses details, do not directly replace all results.
