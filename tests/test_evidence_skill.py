import json,tempfile,unittest
from pathlib import Path
from spatial_harness.core import Workspace
from spatial_harness.agent.evidence_skill import load,revise,save_packet

class EvidenceSkillTests(unittest.TestCase):
 def test_revision_reused_across_branches_without_geometry_acceptance(self):
  with tempfile.TemporaryDirectory() as root:
   project=Path(root)/'p';project.mkdir();(project/'project.json').write_text(json.dumps({'id':'p'}))
   first=Workspace(project/'jobs/a/branch');first.path('work/check.json').write_text('{"passed":false}')
   result=revise(first,0,'Verify pose coverage before binding.','Binding failed; missing joints.',['work/check.json'])
   self.assertEqual(result['revision'],1)
   second=Workspace(project/'jobs/b/branch');self.assertEqual(load(second)['revision'],1)
   self.assertIn('coverage',load(second)['project_guidance'])
   with self.assertRaises(ValueError):revise(first,0,'x','stale',['work/check.json'])
   other=Workspace(Path(root)/'other');self.assertEqual(load(other)['revision'],0)
 def test_citations_and_packet_do_not_mark_inference_verified(self):
  with tempfile.TemporaryDirectory() as root:
   ws=Workspace(root);ws.path('evidence/input.json').write_text('{}')
   save_packet(ws,{'inferred':['wall']},['evidence/input.json'])
   self.assertFalse(json.loads(ws.path('work/modeling-evidence.json').read_text())['verified'])
   with self.assertRaises(ValueError):save_packet(ws,{},['../outside'])
   with self.assertRaises(ValueError):save_packet(ws,{},['logs/runtime/config.json'])
   self.assertEqual(revise(ws,0,'','No new lesson.',['evidence/input.json'])['changed'],False)

 def test_first_run_has_no_preauthored_method(self):
  with tempfile.TemporaryDirectory() as root:
   ws=Workspace(root);first=load(ws)
   self.assertEqual(first['skill'],'');self.assertEqual(first['project_guidance'],'')
   self.assertEqual(first['status'],'needs_model_authored_method')
   ws.path('work/check.json').write_text('{}')
   revise(ws,0,'Method selected from this project input.','Initial method.',['work/check.json'])
   learned=load(ws);self.assertIn('Method selected',learned['skill'])
   self.assertEqual(learned['status'],'learned_method_available')
   self.assertEqual(learned['author_model'],'unknown')
