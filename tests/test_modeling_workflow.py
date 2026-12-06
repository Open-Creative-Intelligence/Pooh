import json,tempfile,unittest
from unittest.mock import AsyncMock
from spatial_harness.core import Workspace
from spatial_harness.scene.modeling_workflow import plan,read,pending,SceneBuild
from spatial_harness.scene.asset_plan import completion_issues
class WorkflowTests(unittest.IsolatedAsyncioTestCase):
    async def test_all_objects_and_real_edits_required(self):
        with tempfile.TemporaryDirectory() as root:
            ws=Workspace(root);ws.path('evidence/feedback.json').write_text('{}')
            objects=[{'id':name,'parts':[name],'criteria':'accurate silhouette','sculpt':name=='statue'} for name in ['statue','floor']]
            plan(ws,objects,['Light']);session=AsyncMock(return_value={'ok':True,'changes':{'added':['statue']},'preview':'work/scene.png'})
            build=SceneBuild(ws,session)
            with self.assertRaises(ValueError):build.scope(read(ws),'statue','blockout')
            ws.path('work/test.py').write_text('# test script')
            ws.path('work/scene.png').write_bytes(b'png');ws.path('work/scene-index.json').write_text(json.dumps({'objects':[]}))
            await build.execute_modeling_step('scene','layout','work/test.py','reference layout')
            await build.execute_modeling_step('statue','blockout','work/test.py','shape proportions')
            with self.assertRaises(ValueError):await build.execute_modeling_step('statue','modeling','work/test.py','details')
            await build.execute_modeling_step('floor','blockout','work/test.py','ground extents')
            with self.assertRaises(ValueError):build.scope(read(ws),'statue','sculpt')
            await build.execute_modeling_step('statue','modeling','work/test.py','topology')
            await build.execute_modeling_step('statue','sculpt','work/test.py','folds')
            self.assertIn('floor:modeling',pending(read(ws)))
            self.assertTrue(completion_issues(ws))
            session.return_value={'ok':False,'error':'failed'}
            result=await build.execute_modeling_step('statue','materials','work/test.py','bronze')
            self.assertFalse(result['ok']);self.assertIn('statue:materials',pending(read(ws)))
            session.return_value={'ok':True,'changes':{},'preview':'work/scene.png'}
            self.assertFalse((await build.execute_modeling_step('statue','materials','work/test.py','no edit'))['ok'])
            self.assertIn('statue:materials',pending(read(ws)))
            session.return_value={'ok':True,'changes':{'changed':['statue']},'preview':'work/scene.png'}
            await build.execute_modeling_step('statue','modeling','work/test.py','revised proportions')
            self.assertIn('statue:sculpt',pending(read(ws)))
            self.assertTrue(list(ws.path('work/build-stages').glob('*/executed-script.py')))
