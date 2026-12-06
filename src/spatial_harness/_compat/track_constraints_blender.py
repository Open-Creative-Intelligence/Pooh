"""Compatibility import for the former spatial_harness.track_constraints_blender module."""
import sys
from importlib import import_module

sys.modules[__name__] = import_module("spatial_harness.blender.track_constraints_blender")
