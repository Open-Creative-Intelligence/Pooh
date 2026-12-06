import io
import json
import tempfile
import unittest
from pathlib import Path
from PIL import Image
import numpy as np
from spatial_harness.core import Workspace
from spatial_harness.reconstruction.manual_targets import export,load,map_box

class ManualTargetTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.ws=Workspace(self.tmp.name)
        Image.new('RGB',(100,50),'red').save(self.ws.path('evidence/frame.png'))
        self.project={'references':[{'id':'r','path':'evidence/frame.png'}]}
        self.regions=[{'reference_id':'r','bbox':[.2,.2,.6,.8],'target':'chair','purpose':'model_asset'}]
    def test_image_export_roundtrip_and_unknown_motion(self):
        raw=export(self.ws,self.project,self.regions);p=self.ws.path('work/manual.zip');p.write_bytes(raw)
        m,paths=load(p,self.ws.path('work'))
        self.assertEqual(m['source_type'],'images');self.assertEqual(m['targets'][0]['motion_status'],'unknown')
        with Image.open(paths[0]) as im:self.assertEqual(im.size,(100,50))
    def test_video_provenance_and_wrong_video(self):
        import hashlib
        self.ws.path('evidence/video.mp4').write_bytes(b'video')
        self.project['videos']=[{'id':'v','path':'evidence/video.mp4'}]
        self.project['references'][0]['source_video']={'id':'v','path':'evidence/video.mp4','time_seconds':2}
        self.regions[0]['source_video']={'id':'fake','time_seconds':999}
        self.regions[0]['purpose']='analyze_motion'
        p=self.ws.path('work/manual.zip');p.write_bytes(export(self.ws,self.project,self.regions))
        with self.assertRaises(ValueError):load(p,self.ws.path('work'),'wrong')
        m,_=load(p,self.ws.path('work'),hashlib.sha256(b'video').hexdigest())
        self.assertEqual(m['targets'][0]['time_seconds'],2)
    def test_photo_motion_and_invalid_region_rejected(self):
        self.regions[0]['purpose']='analyze_motion'
        with self.assertRaises(ValueError):export(self.ws,self.project,self.regions)
        self.regions[0]['purpose']='model_asset';self.regions[0]['bbox']=[0,0,2,1]
        with self.assertRaises(ValueError):export(self.ws,self.project,self.regions)
    def test_box_mapping_uses_preprocessor_and_rejects_missing_box(self):
        def preprocess(paths,image_resolution):
            with Image.open(paths[0]) as im:a=np.asarray(im.resize((50,25))).astype(float)/255
            return a.transpose(2,0,1)[None]
        b=map_box(self.ws.path('evidence/frame.png'),[.2,.2,.6,.8],preprocess,512,(25,50),self.ws.path('work'))
        np.testing.assert_allclose(b,[.2,.2,.4,.6],atol=.04)
        with self.assertRaises(ValueError):map_box(self.ws.path('evidence/frame.png'),[.2,.2,.6,.8],preprocess,512,(99,99),self.ws.path('work'))
        with self.assertRaises(ValueError):map_box(self.ws.path('evidence/frame.png'),[.2,.2,.6,.8],lambda *a,**k:np.zeros((1,3,25,50)),512,(25,50),self.ws.path('work'))

    def test_export_normalizes_exif_display_orientation(self):
        im=Image.new('RGB',(100,50),'red');exif=im.getexif();exif[274]=6
        im.save(self.ws.path('evidence/rotated.jpg'),exif=exif)
        self.project['references'][0]['path']='evidence/rotated.jpg'
        p=self.ws.path('work/manual.zip');p.write_bytes(export(self.ws,self.project,self.regions))
        _,paths=load(p,self.ws.path('work'))
        with Image.open(paths[0]) as normalized:self.assertEqual(normalized.size,(50,100))
