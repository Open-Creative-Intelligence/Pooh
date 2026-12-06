# Expanded Shared Operations for Object, Scene, and 4D

Use the bundled calls below on a candidate copy and validate their effects in the current Blender environment. The helper scripts carry their licence and provenance in the vendor directory.

## Select the next operation from the error

| Problem | Next operation | Evaluation boundary |
|---|---|---|
| Hard edges or swollen bevels | Check object scale; preserve source and try midpoly Boolean→Bevel→Weighted Normal on a copy, retaining cutters | Compare silhouette, planar shading, and thin walls; bevels cannot fix proportions |
| Curved surface/joint collapse | Use manual loops and protect transitions/bending regions; prefer automatic reduction/retopology only where appropriate for static assets | Check extreme-pose volume and silhouette; automatic quads are not accepted animation topology |
| Stretched or inconsistent texture scale | Establish seams, unwrap, and choose pixel padding from output resolution; `uv_pack.py` supports automatic hard-surface UVs | Check nonzero areas, intentional overlap, checker patterns, and screen-dependent density |
| Gray or missing material after export | Build Principled materials with `build_pbr_material.py`; distinguish color/data textures and bake unsupported nodes on an export copy | Compare Blender/reimported GLB color, roughness, normals, and textures; do not bake reference lighting into albedo |
| Heavy sculpt slows web viewing | Pair high/low meshes, validate cage/ray coverage and UVs, then bake suitable detail | Match triangulation/tangents; retain silhouette detail in geometry |
| Bake contamination, black regions, or seams | Isolate parts, repair ray coverage/normals, check padding/tangent conventions | Repair the specific cause rather than repeatedly raising resolution |
| Repetitive, floating, or heavy vegetation | Keep a fixed layout; scatter against supported terrain using slope, height, and masks; instance repeated assets | Check exclusion areas, support, camera coverage, and export; keep seeds stable across frames |
| Misaligned walls/floors | Construct modules and semantic parents from observed dimensions; check seams/origins | Do not change observations to fit a grid or merge the whole room into one selectable object |
| Slow loading/playback | Measure with `mesh_stats.py`; remove hidden faces, redundant materials, and unnecessary planar loops before decimating a copy | Recheck silhouette, UV, skinning, animation, and semantic hierarchy; preserve the source |
| Slow/noisy rendering | Separate preview/final settings; inspect lights, samples, and denoising before increasing resolution; save frames before encoding | Match cameras/color management; Workbench cannot establish PBR quality |
| Wrong exported orientation, scale, or motion | Static assets may use plain glTF via `export_asset.py`; for animation, bake evaluated transforms and check clip structure after reimport | Verify cameras, roots, joints, units, and timing separately; preserve intentional origins and axis conventions |

## Bundled calls

All tools are in `scripts/vendor/el4cteo/`. Operate on a candidate copy. Pass CLI arguments after Blender's `--`. Mutating tools save only with `--save`; checkers output JSON.

```text
apply_stack.py --objects Body --preset midpoly --width 0.01 --save candidate.blend
uv_pack.py --objects Body --method smart --res 2048 --margin-px 8 --save candidate.blend
build_pbr_material.py --objects Body --name M_Body --preset plastic --save candidate.blend
mesh_stats.py --objects Body --budget web
export_asset.py --objects Body --preset gltf --no-anim --out candidate.glb
```

Dimensions, materials, and budgets are examples, not defaults. Material creation replaces the named material's node graph: copy an existing material first and identify all affected shared users. UV tools re-unwrap/repack; do not use them when existing texture layout must be preserved. The hard-surface tool replaces its own `HS_` modifiers; inspect accepted edits before invoking it.

After a modifier edit, inspect dimensions, topology, and silhouette. After UV or material edits, inspect UV coverage and assignments, then reimport a plain GLB and compare dimensions, textures, color, and roughness. The bundled material helper enables `use_nodes` when `node_tree` is absent; its local patch is recorded in `provenance.json`.

Validate complex Boolean/subdivision presets, seam/Minimum Stretch UVs, texture detection, ORM/DX normals, skeletal animation, compression, and other export formats separately when needed. The `web` preset contains version-dependent compression settings. Start with the plain `gltf` path and report unsupported parameters explicitly. For a hinge or other moving assembly, follow the [transfer checks](general-blender-capabilities.md#transfer-validation) on the current candidate.

## Reviewed methods without integrated executors

Baking, automatic retopology, LOD, terrain/scatter, and batch rendering require a suitable implementation for the current task. Inspect and test the selected implementation on a disposable copy before integrating it. Record actual outputs and limitations. Check Blender API compatibility before transferring compositor, material-socket, or export code between versions.

- **Object:** structural construction → necessary local shaping → UV/materials → optional baking → geometric/visual/export verification.
- **Scene:** observed layout/support → shared per-object operations → instances/budgets → full camera coverage. Procedural terrain does not replace scene evidence.
- **4D:** keep subjects, cameras, and backgrounds on one timeline; recheck deformation/export after topology or material changes. More tools do not replace motion observations or establish acceptance.
