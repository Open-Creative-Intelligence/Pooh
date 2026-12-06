"""Pooh's 3D director workbench."""

from pathlib import Path

# Resolve historical scene-script imports after the normal package modules.
__path__.append(str(Path(__file__).with_name("_compat")))
