# Pooh Workbench

Pooh is a director's workbench for creating and reviewing editable 3D scenes and video previs. The Python package is named `spatial_harness`.

## Running Pooh

When a user asks to “run this with Pooh” (用 Pooh 跑一下), use the workbench's generation workflow.

1. Open the intended workbench project, or create one for a new input. Attach the original media. Keep edits in the project that owns the selected scene and version.
2. Submit the generation request in the workbench. For a request already saved in the project, the [project client](docs/shared-project-client.md) submits it to the same job system. Check for an existing job before retrying. Importing an externally built GLB only registers that asset. If generation is blocked, report the job status and the step that failed.
3. Use the [bundled modeling skill](skills/pooh-world/SKILL.md) when building or editing the job's candidate. For video with moving people, apply the skill's pose workflow where observations support it. In the [video delivery review](skills/pooh-world/references/delivery/video-delivery-review.md), compare the visible head, torso and limb movements in the exported animation with the original at matching times. Check camera motion and foot contact separately.
4. Return the project and candidate version with the checks actually performed. If a visible action is missing or could not be verified, identify the actor and the affected part of the clip. Leave acceptance to the workbench review step.

## Development

Read CONTRIBUTING.md and docs/architecture.md before changing this project.

- Keep UI, agent orchestration, model access and Blender execution responsibilities separate.
- Do not read or expose credentials. Do not edit user data under runs for a source refactor.
- Keep the existing workbench and comparison CLI entry points compatible.
- Preserve bundled third-party licenses and provenance; keep product changes in the relevant adapter or module.
- Validate changes with scripts/check.py; use the relevant Blender smoke tests for geometry or execution changes.
- Preserve unknown or failed validation as such; tool success is not proof of reconstruction accuracy.
- Check `git status` first, change only the files your task needs, never revert or overwrite unrelated edits, and do not commit unless asked.

## Validating a change on the platform

Use `scripts/platform_run.py` on a disposable workbench with its own project storage. Follow the [browser validation guide](docs/browser-validation.md) for fixture and runtime setup. Include the path to each `run-record.json` when reporting the results, including failed or interrupted runs.

1. Start the test workbench with the code under review. The skill is copied into each job when it starts. See the [deployment example](deploy/example/README.md) for Slurm setup and the optional `SPATIAL_SOFT_BUDGET` and `SPATIAL_ROUND_SAVES` settings.
2. Run `python scripts/platform_run.py VIDEO --title TITLE --out DIR` with Pillow and Node.js. Set `POOH_PLATFORM_URL` to the test workbench URL. On Slurm the driver can locate the workbench by `POOH_SITE_JOB` when the URL is unset. Set `SPATIAL_NEW_PROJECT_STORAGE` to the test project root when the driver needs local project files. For sequential runs pass `--batch list.json --out DIR` with entries like `[{"video":"walk.mp4","title":"Walk"}]`. Relative video paths resolve beside the list. Use a fresh output directory for each invocation.
3. Report the tools Codex called, tool errors in the job events, issues observed in the result, and relevant evidence in the exported GLB. Check whether the run exercised the workflow under review. Keep candidates available for review.
4. Let the driver wait for a busy workbench. After an interruption, check the original task's status before starting another run.

## Notes for compute clusters

- Blender and MediaPipe need a display-capable environment (libSM, libGLES); on clusters run them on compute nodes.
- Follow the [GPU setup guide](docs/INSTALL.md#2-gpu-analysis-optional-experimental) for optional model repositories and configuration.
- Route, pose and timeline checks over hundreds of frames are slow; use short windows for paired renders (for example `[i, i+1)`).
- When waiting on background work, check the job's status file or scheduler state. Do not detect it with `pgrep -f` on a pattern that also appears in your own waiting command.

## Skills in this repository

- `skills/pooh-world/SKILL.md`: building and editing white models; the workbench gives this one to Codex.

## 浏览器验收 / Browser validation

浏览器验收用独立项目和输出目录。Use the [browser validation guide](docs/browser-validation.md)
for the required tools, fixture inputs and platform commands.
