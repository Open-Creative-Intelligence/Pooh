import tempfile
import unittest
from pathlib import Path

import numpy as np
from PIL import Image

from spatial_harness import view_image_scene as scene
from spatial_harness.agent import view_image_plan as plan
from spatial_harness.app import view_image_sources as sources


class CameraAndMasks(unittest.TestCase):
    def setUp(self):
        self.camera={'position':[0,.7,0],'quaternion':[0,0,0,1],'time_seconds':2,
                     'projection_matrix':[1,0,0,0,0,2,0,0,0,0,-1,-1,0,0,-.02,0]}
        self.ids=np.zeros((60,120),np.int32)
        self.ids[2:18,8:30]=1
        self.ids[30:40,60:76]=2
        self.rows={1:dict(id=1,asset_label='演员',person=True,track='p0',front=[0,0,1],
                          center=[0,1,-4],min=[-.5,0,-4.5],max=[.5,2,-3.5],occluded_by=[2],shape=1),
                   2:dict(id=2,asset_label='台灯',center=[0,0,-3],min=[0,0,-3],max=[1,1,-2],shape=2)}

    def test_matching_checks_pose_lens_and_nearest_frame(self):
        mat=np.eye(4);mat[1,3]=.7
        source=dict(pose=mat.tolist(),fx=50,fy=50,width=100,height=50,cx=50,cy=25)
        cameras=[dict(source,source={'time':t},clip_time=t) for t in (1,2,3)]
        result=scene.match_camera(self.camera,cameras,10)
        self.assertEqual((result['auto_mode'],result['closest']),('edit_original',{'time':2}))
        for patch in [dict(position=[1,.7,0]),dict(quaternion=[0,.258819,0,.965926]),
                      dict(projection_matrix=[2,*self.camera['projection_matrix'][1:]])]:
            self.assertEqual(scene.match_camera(dict(self.camera,**patch),cameras,10)['auto_mode'],'new_view')
        self.assertEqual(scene.match_camera(self.camera,[],10)['auto_mode'],'new_view')

    def test_instance_changes_dilation_and_checks(self):
        old=np.zeros_like(self.ids);old[3:19,20:40]=1;old[30:40,80:90]=3
        before={1:dict(self.rows[1],center=[.5,1,-4]),3:dict(self.rows[2],id=3,asset_label='旧椅子')}
        with tempfile.TemporaryDirectory() as tmp:
            folder=Path(tmp);original=Image.new('RGB',(120,60),'white')
            changes=scene.change_masks(folder,original,before,self.rows,old,self.ids,self.camera)
            self.assertEqual([(r['asset_label'],r['kind']) for r in changes],[('演员','moved'),('台灯','added'),('旧椅子','deleted')])
            self.assertEqual(changes[0]['direction'],'left')
            mask=Image.open(folder/'change-mask.png')
            self.assertTrue(mask.getpixel((60-scene.MASK_RADIUS,35)));self.assertFalse(mask.getpixel((50,28)))
            original.save(folder/'ref.png');original.save(folder/'render.png')
            original.paste('black',mask=mask);original.save(folder/'out.png')
            task={'mode':'edit_original','references':[{'path':'ref.png'}]}
            scores=scene.check_image(folder,task,folder/'out.png')
            self.assertEqual((scores['outside_similarity'],scores['inside_mean_change']),(1,1))
            original.save(folder/'render.png')
            self.assertEqual(scene.check_image(folder,{'mode':'new_view'},folder/'out.png')['edge_alignment'],1)

    def test_projection_depth_facing_and_provenance(self):
        info=scene.visible_scene(self.camera,self.rows,self.ids,None)
        self.assertEqual(info['camera']['equivalent_focal_mm'],18)
        self.assertEqual(info['camera']['framing'],'wide')
        front,back=info['visible']
        self.assertEqual(front['asset_label'],'台灯');self.assertEqual(back['occluded_by'],['台灯'])
        self.assertEqual((back['horizontal'],back['vertical'],back['facing']),('left','upper','facing camera'))
        self.assertAlmostEqual(back['bbox_percent'][0],100*8/120,places=1)
        self.assertIn('inferred',info['inferred'])
        self.assertIn('3D 实测',plan.scene_text(info,True))

    def test_images_order_and_purpose(self):
        def ref(name,role):
            return dict(path=name,purpose=role,reason='chosen',name=name)
        refs=[ref('base.png','base'),ref('who.png','identity')]
        self.assertEqual([r['path'] for r in plan.ordered('edit_original',refs)],
                         ['base.png','render.png','before.png','annotated.png','who.png'])
        self.assertEqual([r['path'] for r in plan.ordered('new_view',[refs[1]])],['render.png','who.png'])

    def test_frontal_clear_identity_and_nearest_setting(self):
        from spatial_harness.core import Workspace
        import json
        with tempfile.TemporaryDirectory() as tmp:
            ws=Workspace(tmp);bundle=ws.path('evidence/reconstruction');(bundle/'body').mkdir(parents=True)
            points={'left_shoulder':[1,0,0],'right_shoulder':[-1,0,0],'left_hip':[1,1,0],'right_hip':[-1,1,0]}
            rows=[];frames=[]
            for i in range(2):
                p=f'{i}.png'
                a=(np.indices((30,30)).sum(axis=0)%2*255).astype('uint8')
                Image.fromarray(a).save(bundle/p);Image.new('L',(30,30),255).save(bundle/'mask.png')
                rows.append(dict(status='estimated',mask='mask.png',frame_index=i,points=points if i else {k:[-v[0],*v[1:]] for k,v in points.items()}))
                frames.append(dict(index=i,time_seconds=i,image=p))
            (bundle/'body/manifest.json').write_text(json.dumps({'tracks':{'p0':'body/track.json'}}))
            (bundle/'body/track.json').write_text(json.dumps({'frames':rows}))
            setting=dict(name='setting',source_path='evidence/set.png')
            refs,fallback=sources.choose(ws,{},bundle,{'frames':frames},None,{'setting':setting},
                {'visible':[dict(track='p0',asset_label='演员',coverage_percent=10)]},'new_view')
            self.assertFalse(fallback)
            self.assertEqual([r['purpose'] for r in refs],['identity','setting'])
            self.assertTrue(refs[0]['source_path'].endswith('/1.png'))
            from spatial_harness.app import view_image_baseline
            legacy_scene={'visible':[dict(track='p0',asset_label='演员',coverage_percent=10,identity_image=4,identity_panel='A'),dict(track='wall',asset_label='Wall',coverage_percent=90)]}
            view_image_baseline.choose(ws,{},bundle,{'frames':frames},None,{'setting':setting},legacy_scene,'new_view')
            self.assertEqual(legacy_scene['visible'][0]['identity_image'],2)
            self.assertNotIn('identity_panel',legacy_scene['visible'][0])

