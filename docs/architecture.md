# Code map

Pooh separates browser interaction, project storage, agent execution, source evidence and Blender operations. The default workbench connects to Codex through its App Server. MiniMax Code and DeepSeek Harness account adapters connect through ACP; optional API adapters use the same project and candidate boundaries.

## Modules

| Location | Responsibility |
| --- | --- |
| `src/spatial_harness/app/` | HTTP routes, project versions, job lifecycle, imports and exports |
| `src/spatial_harness/app/web/` | Director stage, source-animation playback, image canvas, selection and bilingual UI |
| `src/spatial_harness/agent/` | Codex and optional runtime adapters, request context, tool wiring and review prompts |
| `src/spatial_harness/blender/` | Blender installation, sessions, geometry operations and material persistence |
| `src/spatial_harness/scene/` | Editable objects, source registration, evidence checks and scene constraints |
| `src/spatial_harness/previs/` | Actors, motion, contacts and timeline checks |
| `src/spatial_harness/reconstruction/` | Video cuts, tracking, depth, cameras and GPU evidence |
| `src/spatial_harness/models/` | Provider configuration and reported usage |
| `src/spatial_harness/integrations/` | Service adapters; `codex/` contains the Node bridge |
| `src/spatial_harness/assets/` | Scripts used inside Blender |
| `src/spatial_harness/_compat/` | Import aliases for older generated scripts |
| `skills/pooh-world/` | Bundled director-stage modeling instructions and reusable checks |
| `tests/` | Offline Python/JavaScript tests and opt-in browser/Blender fixtures |
| `scripts/` | Launch, validation and deployment clients |

Public entry points remain `spatial-workbench`, `spatial-harness` and the corresponding Python modules. Compatibility aliases resolve to the same implementations; do not duplicate state in old module paths.

## Request and candidate flow

The browser submits a request with its project and scene version. The server checks the version and active jobs, creates a separate job branch, stages the Skill and evidence, then invokes the selected runtime. Shared tools execute edits in Blender and check the artifacts. A candidate remains separate until the user accepts it. Failed or unknown checks must stay visible; successful file export does not establish visual quality.

`agent/codex_runtime.py` owns the connected Codex execution. `agent/director_runtime.py` supplies director rules and context. `tools.py` and `cc_mcp.py` expose the shared operations. Keep provider credentials and model loops out of browser code. See [Codex connection](codex-local-connection.md) and [optional runtime configuration](../integrations/opencode/README.md).

`agent/acp_connection.py` adapts official account-backed ACP agents to these shared
scene/director events. Only ACP messages are sent to their subprocesses; no Codex
process is needed. Requests capture the selected account/model, and account routes
remain separate from API-key routes. See [account setup and feature scope](agent-accounts.md).

## Timing, views and materials

Runtime source-animation duration comes from loaded animation clips. The director's play length describes an edit and may be shorter. Do not substitute one for the other or infer a duration from an animation name. Refresh metadata on acceptance, version switches and reload; a failed load remains unknown and retryable.

The director samples model animation before applying the selected camera at that time. Image tasks freeze the scene version, camera, time and ordered control images. Generated appearance references constrain design, while layout controls constrain placement. Review actual frames after a camera edit.

New photo projects use the primary reference for per-object materials. Saved colors belong to the project and exported assets, not a camera. The white-model display remains available for geometry inspection. Actor name sprites help editing and are suppressed only during export rendering, then restored.

## Storage and packaging

User data lives under the configured workbench root: current artifacts in `work/`, observations in `evidence/`, candidates in `jobs/` and accepted snapshots in `versions/`. These paths are not source fixtures. Keep projects, media, credentials, downloads and validation reports outside the release checkout.

`paths.py` resolves the installed frontend and bundled Skill, including wheel layouts. Python package data includes frontend assets, Codex bridge files, Skill references and the licenses of bundled helpers. Check both wheel and source archive after a packaging change. The repository's `LICENSE` applies to original code; `NOTICE` and component notices retain the terms for dependencies.

## Validation

Run `python scripts/check.py` for offline Python and Node tests. Run the relevant Blender checks after changing geometry/execution and [isolated browser validation](browser-validation.md) after changing playback or rendering. Use `scripts/platform_run.py` for platform acceptance; live account calls require the user's task authorization. Do not restart a busy site or alter a user's project for a test.

The reusable `scripts/validation/contact_sheet.py` compares a saved candidate branch against its source video. Run it on a disposable copy because timeline audits write reports in that branch. A passing synthetic test checks the covered mechanism, not every real scene.
