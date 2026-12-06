import unittest
from copy import deepcopy
from spatial_harness.agent.user_evidence import validate_regions

class UserEvidenceTests(unittest.TestCase):
    def placement(self):
        return {'scene_version':'v1','intent':'refine','method':'surface_hit','screen':[.2,.4],
                'ray_origin':[1,2,3],'ray_direction':[0,0,-1],'point':[4,5,6],
                'object':{'id':'chair','name':'Chair','blender_name':'Chair'},'scene_time_seconds':1.5}

    def test_placement_freezes_coordinates_time_and_rejects_stale_or_invalid(self):
        refs={'r':{'id':'r','source_video':{'id':'v','time_seconds':2.5,'timestamp_basis':'presented_frame_pts'}}}
        region={'reference_id':'r','bbox':[0,0,.5,.5],'placement':self.placement()}
        out=validate_regions([region],refs,version='v1')[0]
        self.assertEqual(out['placement']['blender_point'],[4,-6,5])
        self.assertEqual(out['placement']['scene_time_seconds'],1.5)
        self.assertEqual(out['source_video']['time_seconds'],2.5)
        region['placement']['point'][0]=100
        self.assertEqual(out['placement']['point'],[4,5,6])
        for field,value in [('scene_version','v0'),('ray_direction',[0,0,0]),('point',[float('inf'),0,0]),('screen',[2,0]),('scene_time_seconds',True),('intent','execute')]:
            bad=deepcopy(region);bad['placement'][field]=value
            with self.assertRaises(ValueError):validate_regions([bad],refs,version='v1')

    def test_empty_drop_is_unknown_depth_never_fabricated_point(self):
        region={'reference_id':'r','bbox':[0,0,1,1],'placement':{**self.placement(),'intent':'add','method':'screen_ray','point':[99,99,99]}}
        out=validate_regions([region],{'r':{'id':'r'}},version='v1')[0]['placement']
        self.assertNotIn('point',out);self.assertNotIn('object',out)
        region['placement']['intent']='refine'
        with self.assertRaises(ValueError):validate_regions([region],{'r':{'id':'r'}},version='v1')

    def test_freezes_source_and_discards_untrusted_video_claim(self):
        refs={'r':{'id':'r','source_video':{'id':'v','time_seconds':2.5}}}
        incoming={'reference_id':'r','bbox':[0,.1,.8,1],'target':'Chair','note':'Backrest curve',
                  'source_video':{'id':'fake','time_seconds':99}}
        out=validate_regions([incoming],refs)
        self.assertEqual(out[0]['source_video']['time_seconds'],2.5)
        self.assertEqual(out[0]['association_status'],'user_provided_not_geometrically_verified')
        incoming['bbox'][0]=.5;self.assertEqual(out[0]['bbox'][0],0)
    def test_rejects_bad_boxes_unknown_ids_and_excess(self):
        refs={'r':{'id':'r'}}
        for bbox in ([0,0,0,1],[-1,0,1,1],[0,0,float('nan'),1],[True,0,1,1]):
            with self.assertRaises(ValueError):validate_regions([{'reference_id':'r','bbox':bbox}],refs)
        with self.assertRaises(ValueError):validate_regions([{'reference_id':'else','bbox':[0,0,1,1]}],refs)
        with self.assertRaises(ValueError):validate_regions([{}]*9,refs)
