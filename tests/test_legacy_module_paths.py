"""Old saved scene scripts and new code must share module identity."""

from importlib import import_module
import unittest


class LegacyModulePathsTests(unittest.TestCase):
    def test_moved_modules_keep_old_import_paths(self):
        for name in (
            "agent.execution_policy",
            "blender.blender_session",
            "previs.video_actor_poses",
            "reconstruction.gpu_perception",
            "scene.geometry",
        ):
            with self.subTest(module=name):
                old = import_module(f"spatial_harness.{name.split('.')[-1]}")
                current = import_module(f"spatial_harness.{name}")
                self.assertIs(old, current)
