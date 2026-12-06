# Renderable assets and display mode

Use `output_profile` in `evidence/brief.json`. New photo projects use `renderable_3d` with reference colors enabled. The `white_model` profile delivers a neutral, untextured, editable model with thickness. Give each white-model person an identity color and forward-facing bars on the head and chest. Use the photo for appearance and form, reliable points for layout, SAM for semantic regions, and normals for orientation. Label inferred completions.

## Photo projects

Use `reference_materials.photo` from `evidence/brief.json` as the authority for colors. Keep clothing, ground, buildings, doors and vegetation on separate editable parts or material slots. Register a perspective camera tagged `pooh_source = "image"` with `pooh_source_image` set to the primary photo or a listed registered alias. When registration does not reliably locate a visible surface, give the mesh a `pooh_reference_regions` property such as `{"0": [0.32, 0.41, 0.35, 0.47]}`. Each key is a material slot number and each rectangle is a tight interior sample in normalized top-left photo coordinates. Use interior pixels for small subjects as well as large surfaces.

The Blender worker samples the original colors, writes per-slot PBR base colors and saves `work/reference-materials.json` with bindings and unmatched surfaces. Check it after exporting. Treat existing textures with linked base colors as authored materials. For unseen surfaces, record any chosen appearance as inferred. Copy the source parts and their materials when duplicating the same character. For local edits use a single-user material and change the selected color only. Check the material view and compare the same part in the saved Blender file and exported GLB. Use white view to check geometry independently.

## Multiple displays for the same asset

- Materials (only renderable_3d): Use original asset colors, textures, and roughness.
- White model: Temporarily covers material for shape check, without altering original material or mesh.
- Wireframe: view the same mesh topology; point cloud is a separate layer that can be independently toggled.
- Switch modes while preserving object ID, selection, camera, and time. Do not generate different geometries to mimic mode switching.
- Export the full scene and the sliced preview separately, clearly identifying which walls to hide. Do not accidentally delete the background from the complete asset.

## Actual construction and export

Build rigid forms with operations such as sections, Booleans and bevels. For padding and fabric, fix volume and connections before locally shaping the mesh from evidence. Repair geometric defects in geometry. Keep stable semantic roots and part IDs. Tabletop objects stay independently selectable and separate from the table's rigid assembly.

Generate UVs and pack portable mipmaps. Ensure procedural textures are baked or converted to exported format; otherwise, GLB is incomplete. Distinguish photo-restored colors, inferred materials, and artistic lighting; procedural wood textures are not scanned, and parameter roughness is not physical.

Deliver .blend, material GLB, geometry preview, source/inference logs. Parse export results to check materials, textures, object groups, then re-render original camera positions and other views. Review shapes, layouts, and appearances separately. Validate web switches and overall selections independently; file grouping success does not guarantee UI support. Display unapproved candidates to clearly identify remaining errors.

Material baking, UV stretching, or animating one frame off? Read [UV and Material Actual Delivery](uv-material-export-lessons.md), then re-import and check for explicit time mapping.
