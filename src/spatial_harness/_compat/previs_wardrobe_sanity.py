"""Compatibility import for the former spatial_harness.previs_wardrobe_sanity module."""
import sys
from importlib import import_module

sys.modules[__name__] = import_module("spatial_harness.previs.previs_wardrobe_sanity")
