"""Compatibility import for the former spatial_harness.geometry_gate module."""
import sys
from importlib import import_module

sys.modules[__name__] = import_module("spatial_harness.scene.geometry_gate")
