"""Compatibility entry point; implementation lives in app.workbench."""
import importlib
import sys

implementation = importlib.import_module("spatial_harness.app.workbench")
if __name__ == "__main__":
    implementation.main()
else:
    sys.modules[__name__] = implementation
