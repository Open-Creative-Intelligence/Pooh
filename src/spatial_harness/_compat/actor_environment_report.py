"""Compatibility import for the former spatial_harness.actor_environment_report module."""
import sys
from importlib import import_module

sys.modules[__name__] = import_module("spatial_harness.previs.actor_environment_report")
