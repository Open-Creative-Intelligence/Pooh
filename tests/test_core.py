import tempfile
import unittest
from pathlib import Path
from spatial_harness.core import Workspace, validate_artifacts
from spatial_harness.tools import dispatch_tool
from unittest.mock import patch


class WorkspaceTests(unittest.TestCase):
    def test_path_and_symlink_escape(self):
        with tempfile.TemporaryDirectory() as root, tempfile.TemporaryDirectory() as outside:
            ws = Workspace(root)
            with self.assertRaises(ValueError):
                ws.path('../outside')
            (Path(root) / 'escape').symlink_to(outside)
            with self.assertRaises(ValueError):
                ws.path('escape/file')

    def test_snapshot_restore(self):
        with tempfile.TemporaryDirectory() as root:
            ws = Workspace(root)
            scene = ws.path('work/scene.blend')
            scene.write_bytes(b'original')
            version = ws.snapshot()
            scene.write_bytes(b'changed')
            ws.path('work/new.py').write_text('bad')
            ws.restore(version)
            self.assertEqual(scene.read_bytes(), b'original')
            self.assertFalse(ws.path('work/new.py').exists())

    def test_artifacts_do_not_imply_fidelity(self):
        with tempfile.TemporaryDirectory() as root:
            report = validate_artifacts(Workspace(root))
            self.assertFalse(report['artifact_check_passed'])
            self.assertFalse(report['visual_fidelity_verified'])


class DispatchTests(unittest.IsolatedAsyncioTestCase):
    async def test_failed_worker_rolls_back_and_budget_stops_next_job(self):
        with tempfile.TemporaryDirectory() as root:
            ws = Workspace(root)
            scene = ws.path('work/scene.blend')
            scene.write_bytes(b'original')
            async def failure(*args, **kwargs):
                scene.write_bytes(b'broken')
                raise RuntimeError('worker failed')
            dispatch = dispatch_tool(ws, max_jobs=1)
            with patch('spatial_harness.agent.backends.execute_backend', failure):
                result = await dispatch('claude', 'fix door')
            self.assertTrue(result['rolled_back'])
            self.assertEqual(scene.read_bytes(), b'original')
            result = await dispatch('codex', 'retry')
            self.assertFalse(result['ok'])
            self.assertIn('limit', result['error'])

if __name__ == '__main__':
    unittest.main()
