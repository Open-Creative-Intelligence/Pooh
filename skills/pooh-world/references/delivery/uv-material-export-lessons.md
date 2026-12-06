# UV, materials, and continuous animation delivery

Applicable: Blender has materials but GLB is lost, textures are stretched, animations are off by one frame, or high-poly holes are still harsh.

## Keyframe operations

- Colors, AO, roughness, and normals carry different material information. Use Normal Map and Bump with correct input types and intensities. Data textures like normals use Non-Color.
- Check the target face and UV islands for connectivity; Smart UV Project is useful for quick unwrapping. Ensure island boundaries and texture density are correct for continuous textures.
- Select the boundary loop from the perimeter of the existing hole surfaces and handle the hole edges separately.

Validate UVs, material baking, continuous shape keys, and hole boundaries on the current candidate. Check native Texture Paint strokes separately when used.

## Decide whether to retopologize or retouch the appearance first

| Review | Next step | Check |
|---|---|---|
| Outlines, openings, or thicknesses are incorrect | Modify control mesh, edge loop, section, or local vertices | White model and section. Normal maps cannot be used to add geometry. |
| Checkerboard stretched or size distortion | Adjust seams and unwraps, island scale, pack spacing | Checkerboard and UV Triangular Distortion. Check for overlapping. |
| Blender is normal, GLB has no textures | Bake unsupported shader nodes to images and reapply materials | Parse GLB images/meshes and re-import for reference. |
| The surface appears melted and grayish in color. | Verify color space, Normal/Bump connection, and intensity | Compared to lighting, it doesn't rely on increasing subdivision to hide details. |
| The animation and video are off by one frame. | Check the export time origin and do not modify the pose first. | Read serialized sampling times and first and last frames |

### Steps for portable materials

1. Perform necessary topology changes before unwrapping. Choose Smart UV or explicit longitudinal seams and endcap boundaries according to the shape and intended texture continuity. Inspect stretching and island boundaries.
2. Color map uses sRGB; roughness and tangent space normals use Non-Color. Predicted camera/world space normal is not a tangent space normal map directly accessible by the Normal Map node.
3. For relightable base color, disable direct and indirect light when baking and retain the Color contribution. Decide separately whether the delivery needs AO, metalness, or displacement.
4. Bake the required color, roughness, and tangent-space normal maps at a resolution chosen for the asset. Use image-based materials for export and connect the Normal Map node to the material's Normal input. Verify that the GLB embeds the required images.
5. Source file, baked result, re-import GLB with same camera and lights, separately check colors, outlines, textures, and file portability. UVs within 0–1 range and no degradation do not prove no overlap; non-zero alpha pixels in images do not equal UV valid coverage.

### Continuous animation must have a clear time origin

Define physical time from the authored frame origin and effective frame rate: `t = (source_frame - first_frame) / (fps / fps_base)`. Inspect the serialized animation start and end times. Check the installed exporter settings, including `export_anim_slide_to_zero` when supported, then reimport and compare matching physical times.

- Sample integer frames, subframes, and out-of-order times. Confirm that static objects and UVs remain unchanged where intended and that animated meshes follow their authored motion.
- Compare source and reimported geometry at matching times using vertex correspondence where preserved, or a documented surface-distance method otherwise. Record units, sampling intervals, and actual errors.
- Inspect embedded image count, dimensions, color spaces, and material assignments. Compare source, baked, and reimported renders with the same camera and lighting. Record appearance differences separately from reconstruction accuracy.
- Verify browser playback separately from Blender reimport. Check source-video alignment independently of animation transfer.

## Hole-edge densification, smoothing and local shaping

Build actual openings with connected sections and inspect their boundary loops. Select the required rim edges before beveling; choose segment count and width from the shape and scale. Confirm the opening in section and with a ray through its center.

1. Define the affected surface, protected boundaries, falloff, and displacement limits before local vertex edits. Derive the mask from the current object and its coordinates.
2. Simple Subdivision adds resolution while retaining the existing faceting. Inspect the surface shape after increasing density instead of assuming that more faces improve the outline.
3. Catmull-Clark can smooth a surface while shrinking protected features. Compare the silhouette and use support loops or local creases where needed. Check the result before further shaping.
4. Measure subdivision changes separately from subsequent local shaping. Compare protected areas against the appropriate saved mesh; unchanged vertices in a refined mesh do not establish invariance relative to the original control cage.
5. Check connected components, non-manifold edges, positive volumes, actual holes, and export positions; also examine cross-sections and geometry. A closed solid can have a real hole, but not all holes need to be sealed.
6. Record the local operation as direct vertex sculpting. Verify improvement on the current candidate using its own references.

## Export check

Record connected components, manifold boundaries, face areas, volume where applicable, and opening raycasts before and after export. Inspect intersections and the rendered silhouette as well; these structural checks alone do not establish similarity to the reference.

Re-import the GLB, verify independent selectable components, materials, true openings, and timing of actions. Check the results with camera frames and keep the editable Blender scene.
