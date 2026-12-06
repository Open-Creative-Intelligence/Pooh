import unittest
from spatial_harness.previs.motion_evidence import choose_frames
class Sampling(unittest.TestCase):
 def test_pts_and_unique_frames(self):
  pts=[0,.04,.08,.12,.16,.20,.24,.28,.32,.36,.40,.44,.48]
  got=choose_frames(pts,0,.5,8)
  self.assertEqual([t for i,t in got],[0,.12,.24,.36])
  self.assertTrue(all(pts[i]==t for i,t in got))
 def test_bounds(self):
  for values in [(0,3,8),(0,1,9),(-1,1,4),(0,1,float('nan'))]:
   with self.assertRaises(ValueError):choose_frames([0,.1],*values)
 def test_no_duplicate_low_fps(self):
  self.assertEqual(choose_frames([0,.5],0,1,8),[(0,0),(1,.5)])
