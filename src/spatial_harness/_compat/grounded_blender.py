"""Compatibility import for the former spatial_harness.grounded_blender module."""
import sys
from importlib import import_module

sys.modules[__name__] = import_module("spatial_harness.blender.grounded_blender")
