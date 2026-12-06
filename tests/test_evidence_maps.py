import tempfile,unittest
from pathlib import Path
import numpy as np
from spatial_harness.reconstruction.evidence_maps import save_depth_evidence
class EvidenceMapTests(unittest.TestCase):
 def test_preserves_grid_scale_and_invalid_mask(self):
  with tempfile.TemporaryDirectory() as d:
   depth=np.array([[1.25,float('nan')],[2.5,8]],np.float32);valid=np.isfinite(depth);confidence=np.ones((2,2),np.float32)
   record=save_depth_evidence(Path(d),3,depth,confidence,valid)
   np.testing.assert_equal(np.load(Path(d)/record['depth'],allow_pickle=False),depth)
   np.testing.assert_equal(np.load(Path(d)/record['valid_depth'],allow_pickle=False),valid)
   self.assertEqual(record['depth_semantics']['axis'],'camera_z')
 def test_mismatched_grid_rejected(self):
  with tempfile.TemporaryDirectory() as d:
   with self.assertRaises(ValueError):save_depth_evidence(Path(d),0,np.ones((2,2)),np.ones((3,2)),np.ones((2,2),bool))
 def test_invalid_depth_cannot_be_marked_valid(self):
  with tempfile.TemporaryDirectory() as d:
   with self.assertRaises(ValueError):save_depth_evidence(Path(d),0,np.zeros((2,2)),np.ones((2,2)),np.ones((2,2),bool))
