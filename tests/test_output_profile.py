import json
import tempfile
import unittest
from pathlib import Path
from spatial_harness.scene.white_model import enabled, set_output_profile

class OutputProfileTests(unittest.TestCase):
    def test_candidate_switch_and_legacy(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'evidence/brief.json'
            set_output_profile(d,'white_model')
            self.assertTrue(enabled(d))
            set_output_profile(d,None)
            self.assertTrue(enabled(d))
            set_output_profile(d,'renderable_3d')
            self.assertFalse(enabled(d))
            with self.assertRaises(ValueError):set_output_profile(d,'invalid')
            self.assertEqual(json.loads(p.read_text())['output_profile'],'renderable_3d')
