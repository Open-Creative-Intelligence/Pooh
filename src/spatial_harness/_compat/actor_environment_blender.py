"""Compatibility import for the former spatial_harness.actor_environment_blender module."""
import sys
from importlib import import_module

sys.modules[__name__] = import_module("spatial_harness.blender.actor_environment_blender")
