"""Compatibility import for the former spatial_harness.motion_evidence module."""
import sys
from importlib import import_module

sys.modules[__name__] = import_module("spatial_harness.previs.motion_evidence")
