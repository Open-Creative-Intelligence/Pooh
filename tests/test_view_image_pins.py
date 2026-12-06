import copy
import unittest
from spatial_harness.app.previs_stage import validate
import test_previs_stage as fixtures
DOC=fixtures.DOC

class ImageFrameRules(unittest.TestCase):
    def test_pins_are_optional_and_camera_bound(self):
        doc=copy.deepcopy(DOC)
        validate(doc)
        doc['image_frames']=[dict(id='pin-a',camera='c1',t=2.375,selected=True,version='a'*32)]
        doc['image_covers']={'c1':'evidence/view-images/'+'a'*32+'/result-'+'b'*32+'.png'}
        self.assertEqual(validate(doc),doc)
        for key,value in [('t',-1),('t',float('nan')),('camera','missing'),('selected','yes'),('version',3)]:
            broken=copy.deepcopy(doc);broken['image_frames'][0][key]=value
            with self.assertRaises(ValueError):validate(broken)
        doc['image_covers']['c1']='../../other.png'
        with self.assertRaises(ValueError):validate(doc)

class ImageFramePersistence(unittest.TestCase):
    setUp=fixtures.RouteTests.setUp
    tearDown=fixtures.RouteTests.tearDown
    put=fixtures.RouteTests.put
    def test_saved_frames_keep_fractional_time_and_selection(self):
        doc=copy.deepcopy(DOC);doc['image_frames']=[dict(id='pin-a',camera='c1',t=2.375,selected=False,version='a'*32)]
        first=self.client.get(self.url,headers=self.headers).json()
        response=self.put(first['revision'],doc)
        self.assertEqual(response.status_code,200,response.text)
        self.assertEqual(self.client.get(self.url,headers=self.headers).json()['document']['image_frames'],doc['image_frames'])
