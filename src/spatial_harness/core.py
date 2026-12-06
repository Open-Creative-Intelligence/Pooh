from __future__ import annotations

import json
import shutil
import subprocess
import threading
import uuid
from pathlib import Path


class Workspace:
    """Trusted local task workspace; snapshots do not replace process isolation."""

    def __init__(self, root: str | Path):
        self.root = Path(root).resolve()
        self.root.mkdir(parents=True, exist_ok=True)
        self.lock = threading.Lock()
        for name in ("evidence", "work", "versions", "logs"):
            (self.root / name).mkdir(exist_ok=True)

    def path(self, relative: str) -> Path:
        candidate = (self.root / relative).resolve()
        if not candidate.is_relative_to(self.root):
            raise ValueError("Path escapes task workspace")
        return candidate

    def log(self, event: str, **fields):
        with (self.root / "logs/events.jsonl").open("a") as stream:
            stream.write(json.dumps({"event": event, **fields}, ensure_ascii=False) + "\n")

    def snapshot(self) -> str:
        version = uuid.uuid4().hex
        shutil.copytree(self.root / "work", self.root / "versions" / version)
        return version

    def restore(self, version: str):
        if not version.isalnum():
            raise ValueError("Invalid version")
        source = self.path("versions/" + version)
        if not source.is_dir():
            raise ValueError("Unknown version")
        from .blender_session import stop
        stop(self)
        shutil.rmtree(self.root / "work")
        shutil.copytree(source, self.root / "work")


def blender_execute(ws: Workspace, executable: str, script: str, timeout: int = 180) -> dict:
    source = ws.path(script)
    if not source.is_file() or source.suffix != ".py":
        raise ValueError("Expected a Python script inside workspace")
    run = subprocess.run(
        [executable, "--background", "--factory-startup", "--python-exit-code", "1", "--python", str(source)],
        cwd=ws.root / "work", capture_output=True, text=True, timeout=timeout,
    )
    log = ws.root / "logs" / (uuid.uuid4().hex + ".txt")
    log.write_text(run.stdout + "\n" + run.stderr)
    return {"ok": run.returncode == 0, "returncode": run.returncode, "log": str(log.relative_to(ws.root))}


def validate_artifacts(ws: Workspace) -> dict:
    """Structural artifact check only: never claims geometric or visual fidelity."""
    files = []
    for p in (ws.root / "work").rglob("*"):
        if p.is_file() and not p.is_symlink() and p.resolve().is_relative_to(ws.root):
            files.append({"path": str(p.relative_to(ws.root)), "bytes": p.stat().st_size})
    blend = any(f["path"].endswith(".blend") and f["bytes"] > 12 for f in files)
    preview = any(f["path"].endswith(".png") and f["bytes"] > 8 for f in files)
    return {"artifact_check_passed": blend and preview, "files": files,
            "geometry_verified": False, "visual_fidelity_verified": False,
            "note": "File presence only. Manual review or domain validators still required."}
