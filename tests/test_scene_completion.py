import tempfile, unittest
from pathlib import Path
from spatial_harness.core import Workspace
from spatial_harness.agent.edit_context import prepare_context
from spatial_harness.agent.visual_edit_workflow import STATIC_COMPLETION_GUIDANCE
from spatial_harness.agent.codex_runtime import RULES
from spatial_harness.agent.coding_runtime import instructions

class CompletionTests(unittest.TestCase):
 def test_policy_reaches_both_runtimes_and_context(self):
  with tempfile.TemporaryDirectory() as d:
   ws=Workspace(Path(d)/'ws')
   self.assertIn(STATIC_COMPLETION_GUIDANCE,RULES)
   self.assertIn(STATIC_COMPLETION_GUIDANCE,instructions(ws))
   for mode in ('observed','imagine'):
    c=prepare_context(ws,{'layer':'model','mark':{'scene_completion':{'schema':'static-scene-completion-v1','mode':mode}}},'v1')
    self.assertEqual(c['scene_completion']['mode'],mode)
    self.assertIn('animation',c['scene_completion']['protected'])
    self.assertEqual(c['scene_completion']['status'],'requested_not_executed')
   c=prepare_context(ws,{'layer':'model','mark':{}},'v1')
   self.assertNotIn('scene_completion',c)
