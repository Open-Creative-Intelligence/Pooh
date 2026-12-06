import json
import tempfile
import unittest
from pathlib import Path
import numpy as np
from PIL import Image
from spatial_harness.core import Workspace
from spatial_harness.reconstruction.region_measurement import measure, fit_plane
from spatial_harness.reconstruction.geometry import unproject, write_ply

class RegionMeasurementTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.ws=Workspace(self.temp.name);self.base=self.ws.path('evidence/reconstruction');self.base.mkdir()
        Image.new('RGB',(60,40)).save(self.base/'photo.png')
        self.depth=np.full((40,60),4.);self.valid=np.ones((40,60),bool)
        self.cal={'width':60,'height':40,'fx':50.,'fy':50.,'cx':30.,'cy':20.,'world_to_camera':np.eye(4).tolist()}
        self.frame={'index':7,'time_seconds':1.25,'image':'photo.png','depth':'d.npy','valid_depth':'v.npy','depth_confidence':'c.npy','depth_semantics':{'axis':'camera_z'},'calibration':self.cal}
        self.m={'schema':'spatial-perception-v1','units':'unknown','coordinates':'shared world','frames':[self.frame],'objects':[]}
        self.save()
        self.poly=[[0,0],[1,0],[1,1],[0,1]]
    def save(self):
        np.save(self.base/'d.npy',self.depth);np.save(self.base/'v.npy',self.valid)
        np.save(self.base/'c.npy',np.tile(np.linspace(-3,5,60),(40,1)))
        (self.base/'manifest.json').write_text(json.dumps(self.m))
    def test_measured_plane_and_shared_transform(self):
        r=measure(self.ws,7,self.poly)
        self.assertEqual(r['valid_samples'],2400);self.assertAlmostEqual(abs(r['plane']['offset']),4.)
        e=np.eye(4);e[:3,:3]=[[0,0,1],[0,1,0],[-1,0,0]];e[:3,3]=[2,3,5]
        self.cal['world_to_camera']=e.tolist();self.save()
        changed=measure(self.ws,7,self.poly)
        expected=(np.array(r['centroid'])-e[:3,3]) @ e[:3,:3]
        np.testing.assert_allclose(changed['centroid'],expected)
        self.assertAlmostEqual(abs(changed['plane']['normal_unsigned'][0]),1)
        self.assertFalse(changed['geometry_verified'])
        self.assertTrue(self.ws.path(changed['artifacts']['report']).is_file())
    def test_holes_and_confidence_do_not_become_false_completeness(self):
        self.valid[:20]=False;self.save()
        r=measure(self.ws,7,self.poly,confidence_quantile=.5)
        self.assertEqual(r['valid_before_confidence_filter'],1200)
        self.assertEqual(r['sample_coverage'],.25)
        self.assertAlmostEqual(r['confidence']['threshold'],1.)
        self.assertEqual(r['units'],'unknown')
    def test_same_frame_mask_and_no_cross_frame_fallback(self):
        mask=np.zeros((40,60),np.uint8);mask[:,30:]=255;Image.fromarray(mask).save(self.base/'mask.png')
        self.m['objects']=[{'id':'dynamic','frames':[{'frame_index':7,'mask':'mask.png'}]}];self.save()
        r=measure(self.ws,7,self.poly,exclude_object_ids=['dynamic'])
        self.assertEqual(r['selected_pixels'],1200)
        self.m['objects'][0]['frames'][0]['frame_index']=8;self.save()
        with self.assertRaisesRegex(ValueError,'exact frame'):measure(self.ws,7,self.poly,object_id='dynamic')
        with self.assertRaises(ValueError):measure(self.ws,8,self.poly)
    def test_png_metric_normal_and_no_invented_confidence(self):
        self.frame.pop('depth');self.frame['evidence_maps']='maps.json'
        Image.fromarray(np.full((40,60),400,np.uint16)).save(self.base/'d.png')
        Image.new('L',(60,40),255).save(self.base/'v.png')
        Image.new('RGB',(60,40),(128,128,255)).save(self.base/'n.png')
        maps={'depth':'d.png','valid':'v.png','depth_axis':'camera_z','depth_metres_per_code':.01,'normal':'n.png','normal_valid':'v.png','normal_coordinates':'OpenCV camera'}
        (self.base/'maps.json').write_text(json.dumps(maps));self.save()
        r=measure(self.ws,7,self.poly)
        self.assertAlmostEqual(r['normal']['mean_world_direction'][2],1,places=4)
        self.assertFalse(r['confidence']['available'])
        with self.assertRaisesRegex(ValueError,'unavailable'):measure(self.ws,7,self.poly,confidence_quantile=.2)
    def test_sparse_zbuffer_chooses_visible_layer(self):
        self.frame.pop('depth');self.frame['residual']='points.ply'
        k=np.array([[50,0,30],[0,50,20],[0,0,1.]])
        near=unproject(self.depth,k,np.eye(4)).reshape(-1,3)
        far=near*2;points=np.concatenate([far,near]);write_ply(self.base/'points.ply',points,np.zeros_like(points))
        self.save();r=measure(self.ws,7,self.poly)
        self.assertAlmostEqual(r['centroid'][2],4.)
        self.assertIn('sparse',r['method'])
    def test_robust_plane_rejects_outliers_and_line(self):
        rng=np.random.default_rng(3);p=np.column_stack([rng.uniform(-2,2,(1000,2)),np.full(1000,3)])
        p[:150,2]+=rng.uniform(1,2,150)
        r=fit_plane(p,.02)
        self.assertAlmostEqual(r['inlier_fraction'],.85);self.assertAlmostEqual(abs(r['offset']),3.)
        line=np.column_stack([np.arange(100),np.zeros((100,2))])
        self.assertNotEqual(fit_plane(line,.01)['status'],'dominant_plane_candidate')
    def test_misaligned_or_unsafe_source_fails(self):
        self.frame['depth']='../outside.npy';self.save()
        with self.assertRaisesRegex(ValueError,'outside'):measure(self.ws,7,self.poly)
        self.frame['depth']='d.npy';self.save();np.save(self.base/'d.npy',np.ones((20,30)))
        with self.assertRaisesRegex(ValueError,'grid mismatch'):measure(self.ws,7,self.poly)
    def test_mcp_registration(self):
        from spatial_harness.tools import local_tools
        from spatial_harness.agent.coding_runtime import instructions
        self.assertIn('measure_scene_region',{f.__name__ for f in local_tools(self.ws)})
        self.assertIn('measure_scene_region',instructions(self.ws))

if __name__=='__main__':unittest.main()
