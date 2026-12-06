import unittest,tempfile,json
from spatial_harness.core import Workspace
from spatial_harness.scene.modeling_workflow import plan,SceneBuild
class WhiteTests(unittest.TestCase):
 def test_white_plan_no_material_stage(self):
  with tempfile.TemporaryDirectory() as d:
   w=Workspace(d);w.path('evidence/brief.json').write_text('{"output_profile":"white_model"}');w.path('evidence/feedback.json').write_text('{}')
   r=plan(w,[{'id':'statue','parts':['Statue'],'criteria':'shape','sculpt':True}],['Camera'])
   self.assertEqual(r['objects'][0]['stages'],['blockout','modeling','sculpt'])
 def test_existing_profile_stays_unchanged(self):
  with tempfile.TemporaryDirectory() as d:
   w=Workspace(d);w.path('evidence/feedback.json').write_text('{}');r=plan(w,[{'id':'floor','parts':['Floor'],'criteria':'shape'}],[])
   self.assertIn('materials',r['objects'][0]['stages'])

class WhiteGateTests(unittest.IsolatedAsyncioTestCase):
 async def test_unverified_blocks_detail_but_allows_correction(self):
  from unittest.mock import AsyncMock
  from spatial_harness.scene.modeling_workflow import read,write
  with tempfile.TemporaryDirectory() as d:
   w=Workspace(d);w.path('evidence/brief.json').write_text('{"output_profile":"white_model"}');w.path('evidence/feedback.json').write_text('{}');w.path('evidence/reference.ply').write_bytes(b'ply')
   data=plan(w,[{'id':'hall','parts':['Hall'],'criteria':'shape'}],[]);data['layout']=True;data['objects'][0]['completed']=['blockout'];write(w,data)
   session=AsyncMock(return_value={'ok':True,'verified':False});build=SceneBuild(w,session)
   r=await build.execute_modeling_step('hall','modeling','work/a.py','detail')
   self.assertFalse(r['ok']);session.assert_awaited_once_with('geometry_workflow')
   session.reset_mock();session.return_value={'ok':False};w.path('work/a.py').write_text('# measured correction')
   await build.execute_modeling_step('scene','layout','work/a.py','correct measured basis')
   self.assertEqual(session.await_args.args[0],'execute')
