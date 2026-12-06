"""Compatibility import for the former spatial_harness.blender_session module."""
if __name__ == "__main__":
    from runpy import run_module
    run_module("spatial_harness.blender.blender_session", run_name="__main__")
else:
    import sys
    from importlib import import_module
    sys.modules[__name__] = import_module("spatial_harness.blender.blender_session")
