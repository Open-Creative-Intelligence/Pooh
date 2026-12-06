import unittest
import numpy as np
from spatial_harness.scene.cloud_structure import measure
class CloudStructureTests(unittest.TestCase):
 def test_tilted_plane_and_outliers(self):
  rng=np.random.default_rng(9);uv=rng.uniform(-8,8,(2500,2));n=np.array([.4,.5,.76811457]);n/=np.linalg.norm(n);u=np.cross(n,[1,0,0]);u/=np.linalg.norm(u);v=np.cross(n,u)
  p=uv[:,0,None]*u+uv[:,1,None]*v+n*3+rng.normal(0,.003,(2500,3));p=np.vstack([p,rng.uniform(-12,12,(200,3))]);original=p.copy();r=measure(p)
  self.assertGreater(abs(np.dot(r['planes'][0]['normal'],n)),.999)
  self.assertLess(abs(r['planes'][0]['offset']-3),.02)
  np.testing.assert_array_equal(p,original)
