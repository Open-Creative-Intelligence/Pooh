# Scene components: Observing Blender operations from multiple camera views

New modeling and sculpting for standalone objects. To be used with object-operation-recipes.md: This document selects the construction method and evidence, with the latter detailing the existing execution interface. The following is a work recipe compiled based on official documentation, not for a pre-trained model. All categories of reconstruction approval are not yet complete.

## 1. Explain the photo first, then decide on the styling

Document parts, joints, holes, symmetry, materials, and invisible areas. Select front, side, and angled views that constrain length, width, and height, and define the opening, without requiring the photos to be perfectly orthographic. Leave out an unparameterized view for checking. When there is only one image, do not claim that the backside has been restored.

Identify the input type. A turntable sequence and a truly dynamic object require different treatment. Keep the static background of a turntable sequence out of the rigid reconstruction of the rotating subject. Update the intrinsics when cropping or resizing each image. Preserve the cameras' true pixel mappings instead of fitting separately stretched image boxes.

Use reliable point clouds/deep maps to determine layout, scale, and contact relationships; let images decide which structures exist. Camera errors can make all outlines conflict, so check the camera first rather than sculpting to accommodate distortions.

## 2. Select the construction method by structure

| Object structure | Modeling sequence and actual implementation order | When to switch methods |
| --- | --- | --- |
| bottles, cups, vases, and other near-rotational objects | Estimate axes and radii profiles from different photos using mesh edge loops and Screw modifier. Create internal and external sections or use Solidify to retain the cavity | Asymmetrical side, handle built separately. Do not lose the true structure for rotational symmetry. |
| boxes, furniture, mechanical shells | Parameters Block/Slice → inset/extrude → Support → Boolean Cutout → Bevel Small Radius | Round and soft areas are modeled using surfaces or sculpting. Do not clump all structures into a ball group. |
| handle, grip, railing | centerline of the curve + section sweep (curve bevel/profile), endpoints positioned according to connectivity | Check for twisting and cross-section self-intersection when curvature is high. The discontinuity in the photo cannot be automatically repaired to become connected. |
| Approximately bilateral organic shape | Build the main form from sections or a control cage and check proportions. Mirror only genuinely symmetrical regions. Control curvature with Subdivision and support loops. Sculpt only where the local form requires it. | Preserve asymmetric poses and wear. Use evidence for parts added to either side. |
| Reliable dense surface | Keep the scan as a reference. Build a clean low-poly mesh, apply local Shrinkwrap, then refine in layers if needed. | Avoid global snapping across holes, noise, thin sheets or incorrect surfaces. Build local surfaces only where scattered points support them. |
| Only multi-view silhouettes | Use a visual hull as an optional coarse form or spatial bound. Use the images to guide the parts and recessed features. | Silhouettes omit concavities. Review sculpted detail separately from silhouette IoU. |

Mirror works around local origin/specified object; check symmetry plane, merge, and clipping. Boolean checks for closedness, normals, and overlap. Solidify thickness is affected by non-uniform object scaling. Preserve original parameters and modifiers; apply only to exported copies when necessary.

## 3. Organic Sculpting: From Large Forms to Local Structures

1. **Main form.** Check the body's length, volume, main axis and attachment positions. Shape a control cage with local vertex moves or Grab-like tools. Use only the mesh density needed to express the form.
2. **Connection**: Structures with distinct contours such as ears, legs, and noses should be individually constructed and verified before deciding whether to merge or keep them as separate objects. Must save a copy when merging, and check after voxel remeshing whether thin parts and gaps are swallowed up.
3. **Secondary Geometry**: Local volume additions using Draw/Clay/Inflate operations. Lack of muscle mass cannot be smoothed. Large misalignments cannot be fixed with fine brushes.
4. **Depressions and Openings**: Soft tissue folds are handled using local crease. Coin slot/hole rules prioritize solid cutting bodies with thickness Boolean. You must view it from another angle to distinguish the black pattern from the actual opening.
5. **Surface Smoothing**: Smooth only addresses confirmed noise, limits to parts and influence radius; simultaneously check volume, thin edges, and contact. Repeated smoothing cannot recover lost structure.
6. **Details Layer**: Bake the mesh before adding editable details with Multiresolution. Do not modify topology randomly on it; revert to the preserved base version when retopology is needed.

Voxel remesh processes volume and can merge intersecting voxels. Dyntopo locally rearranges surfaces, cannot fuse disconnected faces, and increased polygon count raises computation cost.

Local prebuilt `sculpt_mesh` only has inflate/smooth/crease, no standalone Grab/Clay tool. For other operations, write_script + execute_modeling_step to implement with real bpy/bmesh/modifiers, check installation version and execution context; custom approximations must be marked, do not pass off as native brushes. Don't treat a UI shortcut as a background-callable tool.

## 4. Surface normal how to become a geometry reference

First, check the actual model version, output fields, normal coordinate conventions, and valid regions. MoGe documentation's MoGe-2 normal head does not automatically prove that the current MoGe3 checkpoint produces the same output. Differently sourced normals from deep export and independent prediction should be clearly labeled, and related evidence cannot be treated as two separate ground truths.

- Compare the geometry normals at the same pixel of visible mesh with the predicted normals; ignore background, occlusion, invalid values, depth discontinuities, and unreliable reflection areas. When prediction uncertainty is not output, mark it as explicitly unknown; do not fabricate confidence.
- Convert them to the same camera axis convention and normalize. Use rigid camera rotation with n_camera = R_world_to_camera n_world; when non-uniform model transformations are involved, pre-transpose the geometry normals. Do not compare RGB normal colors from different camera positions.
- angle difference θ = acos(clamp(dot(n_pred, n_mesh), -1, 1)). Report effective coverage and corner error distribution; do not hide flips using abs(dot).
- Depth D and K can back-project P(u,v) = D K^-1[u,v,1]^T; local cross-product ∂uP × ∂vP gets the normal, but depth edges, noise, and coordinate orientation must be handled separately.
- normal specifies local orientation but does not uniquely determine surface position, scale, or topology. Together with outline, depth, and original image, it determines corrections, not by moving the object solely based on normal.
- Fix surfaces only when multiple reliable views support the same defect. Textures, highlights, or shadows may cause incorrect predictions; retain original candidates and check evidence when in conflict.
- Material Normal Map node only alters shading; it cannot be used for geometry improvement. Geometry checks use geometry normals unaffected by the normal map; final appearance requires additional material.

This is the normal drive feedback recipe to be implemented/verified, and does not represent that an automatic normal fitting solver is already available.

## 5. After reviewing the comparison, the next action must be generated

Select one main issue at a time and save the operation record (values based on the current object's units, no universal fixed weight):

```
object_id / part_id:
source_views / image_region:
observed_error:
alternative_cause: camera | segmentation | geometry | lighting
operation: mesh edit | modifier | local sculpt | material
actual_entrypoint / parameters / units:
protected_parts:
expected_change:
validation_views: fitted + held-out
rollback_if:
result: improved | regressed | inconclusive
```

The priority order is determined by the error: common offset before camera. Structural deficiencies should be addressed by adding components first. Retopology of local surface errors. Check the materials only if the shapes are correct but the lighting is different. Render from the original camera position and check at least one other visible viewpoint after a single operation. When there is no improvement, switch the error assumption or construction method, and do not repeatedly refine or smooth.

Document outlines, part counts/connections, slots/openings, depths, normals, editability, and unobserved areas separately; don't claim accuracy without corresponding truth values. Clay renders under the same lighting can help observe wrinkles but are not equivalent to true geometric validation. Finally, save the mesh, Blender parameters/scripts, before-and-after comparisons, failure reasons, and Skill snapshots.

## 6. Validation limits

Silhouette overlap alone cannot validate local openings, part connections, thickness or surface quality. Review fitted and held-out views separately, and record camera or mask uncertainty. Choose tolerances from the current input; a high aggregate score must not hide visible structural defects.
