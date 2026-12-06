import unittest,tempfile
from pathlib import Path
from spatial_harness.core import Workspace
from spatial_harness.agent.visual_edit_workflow import GUIDANCE
from spatial_harness.agent.codex_runtime import RULES
from spatial_harness.agent.coding_runtime import instructions
from spatial_harness.agent.edit_context import prepare_context

class VisualEditWorkflowTests(unittest.TestCase):
 def test_both_execution_paths_receive_same_workflow(self):
  with tempfile.TemporaryDirectory() as folder:
   ws=Workspace(Path(folder)/'ws')
   self.assertIn(GUIDANCE,RULES)
   self.assertIn(GUIDANCE,instructions(ws))
 def test_skill_and_runtime_require_the_same_measured_person(self):
  skill = (Path(__file__).resolve().parents[1] / 'skills/pooh-world/SKILL.md').read_text()
  for name, rules in [('runtime', GUIDANCE), ('skill', skill)]:
   with self.subTest(name=name):
    for requirement in ("representation='full'", 'follow(', 'Never modify the pose data'):
     self.assertIn(requirement, rules)
 def test_evidence_precondition_reaches_codex_api_and_staged_skill(self):
  from spatial_harness.agent.codex_runtime import prepare
  from spatial_harness.reconstruction.scene_evidence import prepare as inspect_evidence
  with tempfile.TemporaryDirectory() as folder:
   ws=Workspace(Path(folder)/'ws')
   params, skill_path, record=prepare(ws)
   self.assertFalse(inspect_evidence(ws)['available'])
   self.assertFalse(ws.path('evidence/reconstruction/manifest.json').exists())
   for rules in (params['developerInstructions'], instructions(ws), skill_path.read_text()):
    for requirement in ('prepare_scene_evidence', 'measure_scene_layout', 'overlay_scene_cloud',
                        'available=true alone', 'do not', 'explicitly', 'unverified'):
     self.assertIn(requirement, rules)
   self.assertIn('EVIDENCE PRECONDITION FOR MEASUREMENT AND CLOUD REVIEW', params['developerInstructions'])
   self.assertIn('pause the dependent reconstruction', skill_path.read_text())
   self.assertIn('only if the user', skill_path.read_text())
   self.assertIn('SKILL.md', record['skill_files'])

 def test_crop_without_placement_or_colmap_is_a_visual_target(self):
  with tempfile.TemporaryDirectory() as folder:
   ws=Workspace(Path(folder)/'ws')
   context=prepare_context(ws,{'layer':'model','mark':{'reference_regions':[{'reference_id':'door','bbox':[.2,.2,.6,.8]}]},'references':[{'id':'door','path':'evidence/door.png'}]},'v1')
   flow=context['editing_workflow']
   self.assertEqual(flow['visual_targets'],['door'])
   self.assertFalse(flow['requires_3d_placement'])
   self.assertFalse(flow['geometry_check_is_modeling_prerequisite'])
   self.assertIsNone(flow['native_pair_tool'])
   self.assertEqual(flow['fallback_camera_status'],'unmatched_until_checked')
