"""Compatibility import for the former spatial_harness.video_frames module."""
import sys
from importlib import import_module

sys.modules[__name__] = import_module("spatial_harness.reconstruction.video_frames")
