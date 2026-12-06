"""Command line for the bundled Blender without altering installations."""
from pathlib import Path
import sys


def blender_command(executable: str) -> list[str]:
    path = Path(executable)
    # The legacy 3.6 build is started with OpenGL on macOS; 4.5 uses Metal, which works on Apple
    # Silicon Macs (verified with background render, native sculpt and GLB export).
    if sys.platform == "darwin" and "/blender36/" in str(path):
        return [str(path), "--background", "--gpu-backend", "opengl"]
    return [str(path), "--background"]
