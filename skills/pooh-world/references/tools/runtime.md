# Runtime entry points and capability boundaries

Use the current workbench project and its job workspace. Discover installed tools and evidence before planning execution; a copied Skill does not install Blender, GPU models or their weights.

## Workbench execution

- Start the application through `python -m spatial_harness.workbench`. The source entry point is `src/spatial_harness/app/workbench.py`; installation and launch options are in the repository's `docs/INSTALL.md`.
- Submit generation and edits through the workbench job system. A job stages this Skill under `evidence/pooh-skill` and works on a separate candidate. Read `evidence/feedback.json` for the selected objects, request, screenshot and animation time.
- Resolve the bundled Skill with `spatial_harness.paths.skill_root()`. Do not select a different installation merely because it has an older familiar name.
- Use the workbench's Blender tools and session. Check the configured executable (`BLENDER_BIN`) and version. Report unsupported APIs and missing dependencies; do not silently substitute a different Blender process or rebuild the whole scene for a local edit.
- Project storage is the configured workbench root. `work/` holds current artifacts, `jobs/` candidate branches, `versions/` accepted history and `evidence/` imported or derived observations. Inspect the project's actual paths and version before reading them.
- Keep the connected account inside the workbench runtime. Do not read credentials or convert a login into an API key. Report the model and usage actually returned by the job.

## Spatial evidence

The GPU worker is `spatial_harness.reconstruction.worker`. Its configuration and available weights determine which perception steps can run. Inspect the current evidence manifest for the model, source hashes, decoder timestamps, masks, camera conventions and depth confidence. Missing observations remain unknown; neither an interpolated pose nor a generated image is a new source observation.

VGGT-Ω and SAM 3 support the current native image/video evidence workflow. Inference requires the configured GPU environment. Evidence can be imported and inspected on other machines; do not infer GPU availability from a manifest or download models just because this reference is read.

For imported metric bundles, use [single-image evidence](../evidence/single-image-evidence.md) and [metric and view images](../evidence/metric-and-view-images.md). The distributed optional exporter is `python -m spatial_harness.reconstruction.moge_export --help`. Its weights and model environment are separate dependencies. Predicted metric scale is not a real-world measurement.

`measure_scene_region` and the module `spatial_harness.reconstruction.region_measurement` inspect supported source regions. See [measurement and comparison](../modeling/measure-model-compare.md). Successful measurement is not approval of an entire reconstructed scene.

## Scene and shot checks

Preserve source cameras, actor identities, source timestamps and existing accepted versions. Review the saved Blender and exported GLB at the requested times. Source animation duration and director edit duration are separate quantities; use loaded animation metadata rather than clip names.

After adding or changing a shot, follow the actual-frame review instructions linked from the main Skill. Use a separate preview environment and the requested camera ID. Report created, saved and rendered states separately. A tool return or valid camera matrix does not establish that the shot shows the intended action.

For image or video generation, submit only the requested task through the connected workbench service. Keep generated candidates separate from source evidence. Record input version, controls, seed and model parameters when available. Review first/last frames, occlusions, missing subjects and motion continuity; do not automatically accept results or launch example batches.

## Remote access

Check the HTTP listener and scheduler state before diagnosing a browser connection failure. Forwarding ports belong to the client machine and may differ from the server's port. Do not restart a healthy or busy site to repair a client tunnel. Distinguish server API access from actually inspecting a rendered browser frame.
