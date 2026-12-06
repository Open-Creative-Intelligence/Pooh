"""Compatibility import for the former spatial_harness.token_economy module."""
import sys
from importlib import import_module

sys.modules[__name__] = import_module("spatial_harness.agent.token_economy")
