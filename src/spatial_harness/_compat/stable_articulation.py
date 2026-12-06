"""Compatibility import for the former spatial_harness.stable_articulation module."""
import sys
from importlib import import_module

sys.modules[__name__] = import_module("spatial_harness.previs.stable_articulation")
