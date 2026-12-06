"""Compatibility entry point; implementation lives in agent.compare_agents."""
import importlib
import sys

implementation = importlib.import_module("spatial_harness.agent.compare_agents")
if __name__ == "__main__":
    implementation.main()
else:
    sys.modules[__name__] = implementation
