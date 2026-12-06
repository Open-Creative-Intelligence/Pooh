import unittest
try:
    import numpy as np
except ImportError:
    np=None
if np is not None:
    from spatial_harness.scene.geometry import backproject, project, alignment, surface, safe_path

@unittest.skipIf(np is None, 'numpy tests run in dataset/Blender environment')
class GeometryTests(unittest.TestCase):
    def setUp(self):
        self.view={'width':80,'height':64,'K':[50,60,37,29],'world_to_camera':[[0,-1,0,2],[1,0,0,-3],[0,0,1,1],[0,0,0,1]]}
    def test_nonidentity_camera_roundtrip(self):
        u=np.array([12,38,66]);v=np.array([4,30,55]);z=np.array([2,3,5])
        xyz=backproject(self.view,u,v,z);uv,actual=project(self.view,xyz)
        np.testing.assert_allclose(uv,np.stack([u,v],axis=1));np.testing.assert_allclose(actual,z)
    def test_alignment_rejects_wrong_scale(self):
        d=np.full((64,80),3.);v,u=np.meshgrid(np.arange(64),np.arange(80),indexing='ij')
        xyz=backproject(self.view,u.ravel(),v.ravel(),d.ravel())
        self.assertTrue(alignment(self.view,d,xyz)['passed'])
        self.assertFalse(alignment(self.view,d*2,xyz)['passed'])
    def test_discontinuities_holes_and_local_crop(self):
        d=np.full((64,80),3.);d[:,40:]=6;d[8:24,8:24]=np.nan
        xyz,f,uv=surface(self.view,d,stride=4,bbox=[0,0,.75,1])
        _,z=project(self.view,xyz)
        self.assertTrue(np.all(np.ptp(z[f],axis=1)<.01))
        self.assertTrue(np.isfinite(xyz).all());self.assertLessEqual(uv[:,0].max(),.75)
        self.assertTrue(np.all(np.abs(np.cross(xyz[f[:,1]]-xyz[f[:,0]],xyz[f[:,2]]-xyz[f[:,0]])).sum(axis=1)>0))
    def test_path_escape_rejected(self):
        with self.assertRaises(ValueError):safe_path('/tmp/example','../private.npy')
