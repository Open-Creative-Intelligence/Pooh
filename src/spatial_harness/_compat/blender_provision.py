"""Compatibility import for the former spatial_harness.blender_provision module."""
import sys
from importlib import import_module

sys.modules[__name__] = import_module("spatial_harness.blender.blender_provision")
