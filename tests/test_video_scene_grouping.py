import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import numpy as np
from PIL import Image

from spatial_harness.app import video_scene_review as review
from spatial_harness.app.video_breakdown import undo_review
from spatial_harness.reconstruction import video_scene_grouping as group


def feature(color,semantic,sky=0):
    hue=np.zeros((3,8)); hue[:,color]=1
    embedding=np.zeros(4);embedding[semantic]=1
    return group.Feature(hue,np.full((24,32),float(semantic)),.5,0,sky,embedding)


def shots(n):
    return [dict(id=i+1,start=float(i),end=float(i+1),thumb=f'{i+1}.jpg',samples=[f'{i+1}.jpg'])
            for i in range(n)]


class SceneGrouping(unittest.TestCase):
    def test_shot_reverse_shot_stays_in_one_scene(self):
        a,b=feature(2,0),feature(7,1)
        rows=shots(6)
        scenes,locations=group.assign(rows,[a,b,a,b,a,b])
        self.assertEqual((len(scenes),locations),(1,1))
        self.assertEqual([s['scene_id'] for s in rows],['s1']*6)

    def test_fade_and_exterior_boundary_and_recurrent_location(self):
        a,b,c=feature(2,0),feature(6,1,.65),feature(1,2)
        rows=shots(10)
        rows[3]['transition']=dict(kind='fade_through_black')
        rows[7]['transition']=dict(kind='fade_through_black')
        scenes,locations=group.assign(rows,[a,a,a,b,b,c,c,a,a,a])
        self.assertEqual([s['first_shot'] for s in scenes],[1,4,6,8])
        self.assertEqual(locations,3)
        self.assertEqual(scenes[0]['group'],scenes[-1]['group'])
        self.assertIn('establishing_view',[e['kind'] for e in scenes[2]['evidence']])

    def test_missing_cpu_model_yields_color_and_spatial_descriptor(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/'still.png'
            Image.new('RGB',(32,24),'orange').save(path)
            with patch.dict(os.environ,{'POOH_VIDEO_SCENE_MODEL':str(Path(tmp)/'missing.onnx')}):
                self.assertIsNone(group.provider())
            f=group.shot_feature([path,path])
            self.assertIsNone(f.semantic)
            self.assertEqual(f.layout.shape,(24,32))

    def test_scene_request_split_merge_and_undo(self):
        a,b=feature(2,0),feature(7,1)
        rows=shots(8)
        rows[4]['transition']=dict(kind='fade_through_black')
        scenes,_=group.assign(rows,[a]*4+[b]*4)
        doc={'scenes':scenes,'shots':rows,'locations':2}
        batch=review.initialize(doc)[0]
        with tempfile.TemporaryDirectory() as tmp:
            folder=Path(tmp)
            for shot in rows:
                Image.new('RGB',(32,24),'orange').save(folder/shot['thumb'])
            payload,contacts=review.packet(doc,batch,folder,'zh')
            self.assertEqual([s['id'] for s in payload['scenes']],['s1','s5'])
            self.assertNotIn('shots',payload)
            self.assertEqual(len(contacts),2)
            self.assertEqual([n for _,n in contacts],[4,4])
        response={'scenes':[dict(id='s1',group='l1',name='Room',splits=[]),
                            dict(id='s5',group='l1',name='Room',merge_previous=True,splits=[
                                dict(before_shot=7,group='new-s7',name='Hall')])]}
        review.apply(doc,batch,response)
        self.assertEqual([(s['first_shot'],s['last_shot'],s['group']) for s in doc['scenes']],
                         [(1,6,'l1'),(7,8,'new-s7')])
        self.assertEqual([s['id'] for s in doc['scene_plan']],['s1','s5'])
        undo_review(doc,batch)
        self.assertEqual([s['first_shot'] for s in doc['scenes']],[1,5])
        review.manual(doc,dict(action='scene-split',shot=3))
        self.assertEqual([s['first_shot'] for s in doc['scenes']],[1,3,5])
        review.manual(doc,dict(action='scene-merge',shot=3))
        self.assertEqual([s['first_shot'] for s in doc['scenes']],[1,5])
