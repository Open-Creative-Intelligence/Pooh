"""Compatibility import for the former spatial_harness.gpu_perception module."""
import sys
from importlib import import_module

sys.modules[__name__] = import_module("spatial_harness.reconstruction.gpu_perception")
