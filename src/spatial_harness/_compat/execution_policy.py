"""Compatibility import for the former spatial_harness.execution_policy module."""
import sys
from importlib import import_module

sys.modules[__name__] = import_module("spatial_harness.agent.execution_policy")
