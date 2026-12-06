"""Compatibility import for the former spatial_harness.feedback_pair_blender module."""
import sys
from importlib import import_module

sys.modules[__name__] = import_module("spatial_harness.blender.feedback_pair_blender")
