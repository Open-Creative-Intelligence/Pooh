"""Compatibility import for the former spatial_harness.video_actor_routes module."""
import sys
from importlib import import_module

sys.modules[__name__] = import_module("spatial_harness.previs.video_actor_routes")
