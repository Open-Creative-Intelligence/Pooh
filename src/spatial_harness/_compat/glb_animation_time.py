"""Compatibility import for the former spatial_harness.glb_animation_time module."""
import sys
from importlib import import_module

sys.modules[__name__] = import_module("spatial_harness.previs.glb_animation_time")
