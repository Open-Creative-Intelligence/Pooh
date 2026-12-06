# General Blender Capabilities: Selection, Execution, and Transfer

Use this reference when the director-stage task needs a Blender operation outside basic scene layout or motion.

## Three layers

1. **Operations:** control meshes, vertices/edge loops, connections/booleans, local shaping, retopology, UV/PBR, rigs/deformation, motion constraints, lighting/rendering, optimization/export. Select from structure and error. An image input does not imply sculpt-only construction; point clouds do not justify merely closing a surface and delivering it.
2. **Task organization:** Build a shared set with reliable support and spatial relationships. Keep actors and props selectable, and use a common camera and timeline for animation.
3. **Cases and validation:** store each case's inputs, parameters, observations/inferences, failures, and outputs separately. Promote mechanisms to shared guidance only after explaining and testing their applicability.

## Select from input and structure

| Input/problem | Establish first | Shared capabilities |
|---|---|---|
| Single-image object | Visible silhouette, camera assumptions, unknown backside | Sections/control mesh or organic shaping, hierarchy, materials/export |
| Multi-view/scanned object | Correspondence, scale, normal coordinates, valid regions | Registration-supported construction, topology repair, UV/textures, local editing |
| Indoor/outdoor scene | Global layout, support, occlusion, visible coverage | Modular construction, per-object detail, instances, lighting/budgets |
| Rigid/mechanical video | World/local motion, hinges/contacts, camera changes | Transforms/constraints, stable background, baking/synchronized export |
| Human/animal/deforming video | Structure/joints, observation reliability, occlusion | Appropriate rig, controls/skinning, pole continuity, contact/deformation checks |
| Cloth or other nonrigid content | Whether the evidence supports observation-based reconstruction or simulation | Deformation/simulation; simulation is a candidate, not observed motion |

## Operation references

- Vertices, loops, bridges, and local edits: `control-mesh-editing.md`, `object-operation-recipes.md`.
- Shape and representation for visible set pieces: [set-piece checks](../modeling/object-method-selection.md) and [local surface repair](../repair/local-surface-repair.md).
- Bundled third-party tools and topology/UV/PBR/export choices: [advanced Blender operations](advanced-blender-operations.md); QA and procedural shaping: [bundled Blender tools](blender-tools.md).
- Scene structure: `scene-understanding.md`, `measure-model-compare.md`.
- Joints/deformation: `joint-pole-continuity.md`, `deformation-vs-motion.md`; contacts/timing: `synced-motion-contact-recipes.md`.
- Evidence and execution entry points remain in `evidence-and-generation.md` and `runtime.md`. A capability catalog is not a new inference service.

Run the documented call on a disposable candidate using the current Blender version and inputs. Use the delivery checks to confirm the actual result and record the tested scope.

## Transfer validation

When generalizing an operation, vary structure, proportions, or task conditions instead of copying case parameters. Check before/after geometry, semantic hierarchy, and relevant UV/material/motion properties. Reimport exports and compare actual transforms. Reference reconstruction additionally needs comparison with observations; mechanism tests do not establish visual quality.

Curved handles, thin panel assemblies and hinged panels make compact synthetic fixtures for export checks. Compare hierarchy, UVs, materials and world transforms after GLB reimport. For an animated hinge, compare transforms at the start, middle and end of its motion.

When a test fails, isolate the unsupported operation or version and repair it or change methods. Preserve failure records and report the exact operations, inputs, and outputs checked. Passing one operation does not establish support for every Blender workflow.
