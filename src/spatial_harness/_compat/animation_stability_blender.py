"""Compatibility import for the former spatial_harness.animation_stability_blender module."""
import sys
from importlib import import_module

sys.modules[__name__] = import_module("spatial_harness.blender.animation_stability_blender")
