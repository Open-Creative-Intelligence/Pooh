import json
import tempfile
import unittest
from unittest.mock import AsyncMock
from spatial_harness.core import Workspace
from spatial_harness.scene.refinement import Refinement

class RefinementTests(unittest.IsolatedAsyncioTestCase):
    async def test_scope_checkpoints_and_budget(self):
        with tempfile.TemporaryDirectory() as root:
            ws=Workspace(root)
            ws.path('work/scene-index.json').write_text(json.dumps({'objects':[{'name':n,'type':'MESH'} for n in ['chair','wall']]}))
            ws.path('work/scene.blend').write_bytes(b'before')
            session=AsyncMock(return_value={'ok':True,'images':['work/component-front.png']})
            refinement=Refinement(ws,session)
            await refinement.begin_refinement(['chair'],'refine seat')
            with self.assertRaises(ValueError):refinement.allowed(['wall'])
            self.assertEqual(refinement.allowed(['new-seam']),['chair','new-seam'])
            ws.path('work/scene.blend').write_bytes(b'after')
            result=await refinement.after({'ok':True},['chair'])
            self.assertEqual(result['remaining_stages'],2)
            self.assertEqual(ws.path('work/refinement/00-before/scene.blend').read_bytes(),b'before')
            self.assertEqual(ws.path('work/refinement/01-stage/scene.blend').read_bytes(),b'after')
            refinement.round=3
            with self.assertRaises(ValueError):refinement.allowed([])
            with self.assertRaises(ValueError):await refinement.begin_refinement(['wall'],'expand')
