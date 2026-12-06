import json
import tempfile
import unittest
from unittest.mock import AsyncMock

from spatial_harness.core import Workspace
from spatial_harness.scene.modeling_workflow import plan, SceneBuild
from spatial_harness.scene.scene_program import report


class SceneProgramTests(unittest.IsolatedAsyncioTestCase):
    def workspace(self, root):
        ws = Workspace(root)
        ws.path('evidence/feedback.json').write_text('{}')
        ws.path('evidence/brief.json').write_text('{"output_profile":"white_model"}')
        return ws

    async def test_maps_executed_source_and_reports_missing_object(self):
        with tempfile.TemporaryDirectory() as root:
            ws = self.workspace(root)
            plan(ws, [
                {'id': 'arch', 'parts': ['Arch'], 'criteria': 'continuous arch',
                 'construction': 'Sweep a rectangular profile along a semicircle',
                 'parameters': {'radius': 3, 'units': 'source_units'},
                 'evidence': 'Measured roof cross section in cloud-structure.json',
                 'inferred': 'Unseen backside thickness'},
                {'id': 'floor', 'parts': ['Floor'], 'criteria': 'continuous slab'},
            ], [])
            code = '# exact executed source\n'
            ws.path('work/build.py').write_text(code)
            ws.path('work/scene-index.json').write_text(json.dumps({'objects': [{'name': 'Arch', 'type': 'MESH'}]}))
            async def execute(*args, **kwargs):
                # A script changed during execution must not change the source snapshot.
                ws.path('work/build.py').write_text('# changed later\n')
                return {'ok': True, 'changes': {'added': ['Arch']}, 'preview': 'work/scene.png'}
            await SceneBuild(ws, execute).execute_modeling_step('scene', 'layout', 'work/build.py', 'measured arch')
            result = report(ws)
            self.assertTrue(result['source_integrity_verified'])
            self.assertFalse(result['declared_parts_present'])
            self.assertEqual(result['objects'][0]['design']['parameters']['radius'], 3)
            self.assertEqual(result['objects'][1]['missing_parts'], ['Floor'])
            archived = ws.path(result['sources'][0]['path'])
            self.assertEqual(archived.read_text(), code)
            archived.write_text('# corrupt snapshot')
            result = report(ws)
            self.assertFalse(result['source_integrity_verified'])
            self.assertEqual(result['sources'][0]['integrity'], 'changed')
            archived.unlink()
            self.assertEqual(report(ws)['sources'][0]['integrity'], 'missing')

    async def test_white_mode_rejects_scan_shortcuts_before_blender(self):
        from spatial_harness.tools import local_tools
        with tempfile.TemporaryDirectory() as root:
            ws = self.workspace(root)
            tools = {t.__name__: t for t in local_tools(ws)}
            self.assertIn('inspect_scene_program', tools)
            result = await tools['reconstruct_surface'](['r'])
            self.assertFalse(result['ok'])
            result = await tools['build_scene_asset']('arch')
            self.assertFalse(result['ok'])
            result = tools['plan_scene_assets']([])
            self.assertFalse(result['ok'])
            self.assertFalse(ws.path('work/scene.blend').exists())

    async def test_invalid_parameters_do_not_persist_plan(self):
        with tempfile.TemporaryDirectory() as root:
            ws = self.workspace(root)
            obj = {'id': 'arch', 'parts': ['Arch'], 'criteria': 'shape',
                   'construction': 'sweep', 'parameters': {'radius': float('nan')},
                   'evidence': 'reference frame'}
            with self.assertRaises(ValueError):
                plan(ws, [obj], [])
            self.assertFalse(ws.path('work/scene-build.json').exists())

    async def test_legacy_snapshot_is_not_claimed_verified(self):
        with tempfile.TemporaryDirectory() as root:
            ws = self.workspace(root)
            data = plan(ws, [{'id': 'floor', 'parts': ['Floor'], 'criteria': 'slab'}], [])
            ws.path('work/old').mkdir()
            ws.path('work/old/executed-script.py').write_text('# old code')
            data['steps'] = [{'object': 'scene', 'stage': 'layout', 'checkpoint': 'work/old'}]
            ws.path('work/scene-build.json').write_text(json.dumps(data))
            result = report(ws)
            self.assertFalse(result['source_integrity_verified'])
            self.assertEqual(result['sources'][0]['integrity'], 'unrecorded')
