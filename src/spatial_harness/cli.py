from __future__ import annotations

import argparse
import asyncio
import json
import os
import shutil
from pathlib import Path

from .core import Workspace
from spatial_harness.models.providers import (BACKENDS, MODEL_BACKENDS, PROVIDERS, ConfigurationError,
                        make_model, provider_status, public_error, resolve_model)


async def orchestrate(ws: Workspace, request: str, backend: str, model_spec: str,
                      max_jobs: int = 3, on_event=None):
    # model_spec remains accepted for old callers; there is no paid supervisor loop.
    from .tools import dispatch_tool
    ws.log("run_configuration", engine="opencode", backend=backend)
    result = await dispatch_tool(ws, max_jobs=max_jobs, allowed_backends={backend},
                                 on_event=on_event)(backend, request)
    if on_event is None:
        print(json.dumps(result, ensure_ascii=False))
    return result


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--env-file", type=Path, default=Path(".env"),
                        help="Optional dotenv file, never overrides existing environment variables")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("providers", help="Show local model/key/dependency status without API calls")
    init = sub.add_parser("init")
    init.add_argument("workspace")
    init.add_argument("--input", type=Path)
    init.add_argument("--request", default="Reconstruct observed structure conservatively; mark inferred geometry.")
    run = sub.add_parser("run")
    run.add_argument("workspace")
    run.add_argument("--backend", choices=MODEL_BACKENDS, required=True)
    run.add_argument("--orchestrator", help="Deprecated compatibility option; OpenCode uses the selected backend model")
    run.add_argument("--backend-model", help="Override model ID for API workers only")
    run.add_argument("--max-jobs", type=int, default=3)
    run.add_argument("--request", required=True)
    run.add_argument("--local-trusted", action="store_true")
    args = parser.parse_args()
    if args.env_file.is_file():
        try:
            from dotenv import load_dotenv
        except ImportError:
            parser.error("Install project dependencies to load .env files")
        load_dotenv(args.env_file, override=False)
    if args.command == "providers":
        print(json.dumps({"models": provider_status(),
                          "coding_backends": ["opencode"],
                          "node_installed": shutil.which("node") is not None,
                          "note": "Local status only; no API request or quota verification."}, indent=2))
        return
    ws = Workspace(args.workspace)
    if args.command == "init":
        brief = ws.root / "evidence/brief.json"
        if brief.exists():
            raise SystemExit("Task already initialized")
        source = None
        if args.input:
            source = "source" + args.input.suffix
            shutil.copy2(args.input, ws.root / "evidence" / source)
        brief.write_text(json.dumps({"request": args.request, "source": source,
                                    "scale": "unknown", "completion": "conservative",
                                    "references": [], "geometry_verified": False}, indent=2))
        print(f"Initialized {ws.root}")
    else:
        if args.max_jobs < 1:
            parser.error("--max-jobs must be positive")
        if args.backend_model:
            if args.backend not in MODEL_BACKENDS:
                parser.error("--backend-model applies to API workers, not Claude/Codex SDK")
            os.environ[PROVIDERS[args.backend].model_env] = args.backend_model
        model_spec = args.orchestrator or os.getenv("ORCHESTRATOR_MODEL")
        if not model_spec:
            if args.backend in MODEL_BACKENDS:
                model_spec = args.backend
            else:
                parser.error("Choose --orchestrator PROVIDER:MODEL_ID for Claude/Codex jobs")
        if not args.local_trusted:
            raise SystemExit("This prototype executes generated code locally. Use an isolated machine, then pass --local-trusted.")
        if not (ws.root / "evidence/brief.json").is_file():
            raise SystemExit("Initialize task first")
        try:
            asyncio.run(orchestrate(ws, args.request, args.backend, model_spec, args.max_jobs))
        except Exception as exc:
            raise SystemExit(public_error(exc)["error"]) from None


if __name__ == "__main__":
    main()
