# Contributing

Read the [code map](docs/architecture.md) before editing. Use Python 3.12, Node.js and FFmpeg as described in the [installation guide](docs/INSTALL.md).

```sh
python3.12 -m venv .venv
.venv/bin/python -m pip install -e . -c constraints-py312.txt
npm ci
.venv/bin/python -m spatial_harness.workbench --root runs/workbench --allow-agent-execution
```

Use `BLENDER_BIN` to select an installed Blender, `NODE_BIN` for Node and `CODEX_BIN` for Codex when they are not on PATH. Enter account credentials in your own workbench, never in source, screenshots or test records. Each developer needs a separate project-storage root.

Before submitting, run:

```sh
.venv/bin/python scripts/check.py
```

This runs offline Python and frontend checks without paid model calls. For Blender geometry or execution changes, also run the relevant `tests/blender_*_smoke.py` checks. For rendering and playback, follow the [browser validation guide](docs/browser-validation.md).

Keep changes scoped and preserve unrelated work. Update callers and tests when changing a tool contract. A candidate must not overwrite an accepted scene before review. Report unknown validation as unknown, and keep provenance and required third-party notices with bundled code.

Do not commit user projects, media, private paths, credentials, runtime downloads, dependency directories or validation reports. Keep new code, comments and technical documentation in English. UI strings use the existing localization mechanism; README and UI retain both languages. Describe changed behavior, tests and any data migration in the review summary.
