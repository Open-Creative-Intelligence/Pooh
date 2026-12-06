"""Serialized file IPC for a persistent, workspace-local Blender process."""
from __future__ import annotations
import argparse
import fcntl
import json
import os
from pathlib import Path
import signal
import subprocess
import time
import uuid

from spatial_harness.core import Workspace
from spatial_harness.blender.blender_runtime import blender_command

_PROCESSES = {}


def request(ws: Workspace, executable: str, action="index", timeout=180, **fields):
    ipc = ws.root / "logs/blender-session"
    ipc.mkdir(parents=True, exist_ok=True)
    with (ipc / "client.lock").open("w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        ready = ipc / "ready.json"
        pid = None
        if ready.exists():
            try:
                pid = json.loads(ready.read_text())["pid"]
                os.kill(pid, 0)
            except (OSError, ValueError, KeyError):
                pid = None
        if pid is None:
            ready.unlink(missing_ok=True)
            for old in ipc.glob("request-*.json"):
                old.unlink()
            with (ipc / "stdout.log").open("a") as log:
                proc = subprocess.Popen(
                    [*blender_command(executable), "--factory-startup", "--python-exit-code", "1",
                     "--python", str(Path(__file__).with_name("blender_worker.py"))],
                    cwd=ws.root, env={**os.environ, "SPATIAL_WORKSPACE": str(ws.root)},
                    stdout=log, stderr=subprocess.STDOUT, start_new_session=True)
            start = time.monotonic()
            while not ready.exists():
                if proc.poll() is not None:
                    raise RuntimeError("Blender startup failed; see logs/blender-session/stdout.log")
                if time.monotonic()-start > 90:
                    proc.kill()
                    proc.wait()
                    raise TimeoutError("Blender startup timeout")
                time.sleep(.1)
            pid = proc.pid
            _PROCESSES[pid] = proc
        rid = uuid.uuid4().hex
        path = ipc / ("request-"+rid+".json")
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps({"id": rid, "action": action, **fields}))
        tmp.replace(path)
        result_file = ipc / ("response-"+rid+".json")
        start = time.monotonic()
        while not result_file.exists():
            if not ready.exists() or (pid in _PROCESSES and _PROCESSES[pid].poll() is not None):
                ready.unlink(missing_ok=True)
                path.unlink(missing_ok=True)
                raise RuntimeError("Blender stopped; see logs/blender-session/stdout.log")
            if time.monotonic()-start > timeout:
                stop(ws)
                ready.unlink(missing_ok=True)
                path.unlink(missing_ok=True)
                raise TimeoutError("Blender execution timed out; process stopped")
            time.sleep(.05)
        result = json.loads(result_file.read_text())
        result_file.unlink()
        ws.log("blender_session", action=action, **result)
        return result


def stop(ws):
    ready = ws.root / "logs/blender-session/ready.json"
    if ready.exists():
        try:
            pid = json.loads(ready.read_text())["pid"]
            os.kill(pid, signal.SIGKILL)
            proc = _PROCESSES.pop(pid, None)
            if proc is not None:
                proc.wait(timeout=5)
        except ProcessLookupError:
            pass
        ready.unlink(missing_ok=True)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("workspace")
    parser.add_argument("action", choices=["index", "execute", "reload", "stop"])
    parser.add_argument("--script")
    parser.add_argument("--query", default="")
    parser.add_argument("--preview-object", action="append", default=[])
    parser.add_argument("--allow-object", action="append", default=[])
    parser.add_argument("--no-render", action="store_true")
    args = parser.parse_args()
    ws = Workspace(args.workspace)
    if args.action == "stop":
        stop(ws)
        return
    print(json.dumps(request(ws, os.getenv("BLENDER_BIN", "blender"), args.action,
        script=args.script, query=args.query, preview_objects=args.preview_object,
        allowed_objects=args.allow_object, render=not args.no_render), ensure_ascii=False))

if __name__ == "__main__":
    main()
