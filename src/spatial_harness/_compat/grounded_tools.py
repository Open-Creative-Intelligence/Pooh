"""Compatibility import for the former spatial_harness.grounded_tools module."""
import sys
from importlib import import_module

sys.modules[__name__] = import_module("spatial_harness.scene.grounded_tools")
