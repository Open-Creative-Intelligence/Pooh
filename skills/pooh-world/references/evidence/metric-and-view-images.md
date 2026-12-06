# Metric evidence, normals, and new view angle images

## Read imported MoGe evidence from historical projects

Native GPU import uses the configured geometry model and SAM 3. Existing MoGe evidence is a separate compatibility input. Inspect imported metadata rather than assuming how the evidence was produced. Reading an existing package does not require a MoGe environment or weights; do not rerun extraction as part of ordinary measurement or director edits.

Existing frames can contain `depth_m.npy`, `points_camera_m.npy`, `valid.npy`, intrinsics and `metadata.json`. Check the declared files and hashes. Model normals are available only when `normals_camera.npy` and its valid-domain metadata are present and `normal_source=model_prediction`; otherwise report them as unavailable. Do not substitute depth-derived normals while calling them model predictions.

New metric extraction requires a separate, explicitly configured environment and a matching local checkpoint. It is outside this historical-reading workflow; setup and sources are documented in the source repository's `docs/single-image-evidence.md`. Preserve registered image hashes and pixel mapping if that advanced path is deliberately selected.

- Depth is from the OpenCV camera Z; Euclidean distance between two points is calculated from in-frame 3D points, not pixel depth difference.
- Predicted metres do not establish measured scale; check the project calibration before making metric claims. Transparent/reflective/occlusion edges should be reselected.
- Original valid mask is not a confidence probability. Invalid points are not interpolated from neighboring points, and averaging does not automatically cross object boundaries.
- For normal vectors in camera space, use this for wall and floor orientation, fold faces, and opening boundaries. Only compare across frames after registering their camera frames.
  Do not apply translation or treat its three components as world coordinates for camera rotation.
- Camera points should be separated from VGGT world points. Full-scene scale fusion requires a common scale fit for static overlapping areas.
  Record view validation, fit residuals and rejection conditions; scene and camera translation must transform together. Current measurement interface does not do fusion.

The project registers its immutable original images, frame directories and previews through `evidence/metric/index.json`.
Coding Agent can call `inspect_metric_evidence` and `measure_metric_distance`.
View the original/normal preview and provide sourced modifications based on it. Measurement success does not equate to structural approval.

## AI image review from a staged camera

Open **AI Out** after changing the set or camera. The workbench freezes the current view and renders the selected base version at the same time and projection. Inspect the numbered changes against the source. Positions use scene units unless the stage scale has been calibrated.

- **Edit original** selects the closest registered source camera and uses its photograph or video frame as image 1. The current white render, previous white render and annotated original follow it. Identity references follow the annotation.
- **New Perspective** uses the current white model as image 1. Each subsequent photograph has an appearance, identity, or setting role. Newly visible surfaces require inference.

Review the chosen images, the camera differences, the changed instances and the bilingual plan before confirming. The task folder under `evidence/view-images/` contains `scene-info.json`, the English `scene-info.txt`, the canonical `plan.json` and the exact prompt. `confirmed_plan_sha256` in `task.json` identifies the approved plan bytes. The workbench submits the ordered, hash-checked images through its connected Codex App Server and records the native `imageGeneration` result and usage.

The downloadable package includes mesh normals, log camera depth and the camera matrix for external tools. For original edits, review the mean change inside the marks and similarity outside. For new views, inspect the edge alignment score together with the images. Generation can change faces, details and pixels even in protected regions. Preserve generated candidates separately from reconstruction evidence.

## Validate

Check depth, normals, invalid samples and evidence hashes. Review frozen projection, time and scene version before generation. Inspect composition, geometry and appearance after downloading a candidate. Coordinate consistency alone does not establish correct depth or appearance.
