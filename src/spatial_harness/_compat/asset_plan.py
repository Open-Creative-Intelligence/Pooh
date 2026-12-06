"""Compatibility import for the former spatial_harness.asset_plan module."""
import sys
from importlib import import_module

sys.modules[__name__] = import_module("spatial_harness.scene.asset_plan")
