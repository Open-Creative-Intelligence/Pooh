import json
import tempfile
import unittest
import numpy as np
from PIL import Image
from spatial_harness.core import Workspace
from spatial_harness.reconstruction.geometry import write_ply
from spatial_harness.reconstruction.scene_evidence import prepare

class SceneEvidenceTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup);self.ws=Workspace(self.temp.name)
        self.base=self.ws.path('evidence/reconstruction');self.base.mkdir()
        for i in (0,1):Image.new('RGB',(100,100)).save(self.base/f'{i}.png')
        mask=Image.new('L',(100,100));mask.paste(255,(20,30,60,80));mask.save(self.base/'mask.png')
        self.manifest={'schema':'spatial-perception-v1','coordinates':'not gravity aligned','units':'unknown',
                      'frames':[{'index':i,'image':f'{i}.png','time_seconds':i} for i in (0,1)],'objects':[]}
        for i in range(3):
            points=np.tile([[i*3,0,0],[i*3+1,1,1]],(10,1))
            write_ply(self.base/f'{i}.ply',points,np.zeros_like(points))
            self.manifest['objects'].append({'id':str(i),'label':'reported chair','representative_frame':0 if i<2 else 1,
                'frames':[{'frame_index':0 if i<2 else 1,'path':f'{i}.ply','mask':'mask.png'}]})
        self.save()
    def save(self): (self.base/'manifest.json').write_text(json.dumps(self.manifest))
    def test_measures_source_not_claimed_bounds_and_joins_mask(self):
        self.manifest['objects'][0]['frames'][0]['bounds']={'min':[999]*3,'max':[999]*3};self.save()
        r=prepare(self.ws)
        self.assertEqual(r['objects'][0]['observed_extent'],[1,1,1])
        self.assertEqual(r['objects'][0]['reference']['bbox'],[.2,.3,.6,.8])
        self.assertEqual(r['relations'][0]['distance_lower_bound'],2)
        self.assertEqual(r['relations'][0]['support'],'unknown')
        self.assertEqual(len(r['relations']),1) # no mixed-time distances
        self.assertIsNone(r['objects'][0]['orientation'])
        self.assertFalse(r['geometry_verified'])
    def test_missing_and_invalid_evidence_stay_unknown(self):
        (self.base/'0.ply').write_bytes(b'bad')
        r=prepare(self.ws,['0']);self.assertEqual(r['objects'][0]['status'],'unavailable')
        self.assertEqual(r['relations'],[])
        (self.base/'manifest.json').unlink();self.assertFalse(prepare(self.ws)['available'])
    def test_common_frame_and_request_limits(self):
        r=prepare(self.ws,['0','2'],0)
        self.assertEqual(r['objects'][1]['status'],'missing_observation');self.assertEqual(r['relations'],[])
        with self.assertRaises(ValueError):prepare(self.ws,['not-an-id'])
        with self.assertRaises(ValueError):prepare(self.ws,['0']*21)
    def test_misaligned_mask_does_not_produce_crop(self):
        Image.new('L',(10,10),255).save(self.base/'mask.png')
        r=prepare(self.ws,['0'])
        self.assertEqual(r['objects'][0]['reference']['mask_status'],'invalid_or_unavailable')
        self.assertNotIn('bbox',r['objects'][0]['reference'])
    def test_tool_registered_and_workflow_in_runtime(self):
        from spatial_harness.tools import local_tools
        from spatial_harness.agent.coding_runtime import instructions
        self.assertIn('prepare_scene_evidence',{f.__name__ for f in local_tools(self.ws)})
        self.assertIn('request_motion_window',instructions(self.ws))
        self.assertIn('check_motion_contacts',instructions(self.ws))
        self.assertIn('choose your strategy',instructions(self.ws))

    def test_bundle_import_validates_optional_mask_reference(self):
        import io,zipfile
        from test_reconstruction import fixture
        from spatial_harness.reconstruction.bundle import import_bundle
        def bundle(mask):
            with zipfile.ZipFile(io.BytesIO(fixture({'mask.png':b'png-fixture'}))) as source:
                files={n:source.read(n) for n in source.namelist()}
            m=json.loads(files['manifest.json']);m['objects'][0]['frames'][0]['mask']=mask
            files['manifest.json']=json.dumps(m).encode();out=io.BytesIO()
            with zipfile.ZipFile(out,'w') as z:
                for name,data in files.items():z.writestr(name,data)
            return out.getvalue()
        with tempfile.TemporaryDirectory() as root:
            imported=import_bundle(Workspace(root),bundle('mask.png'))
            self.assertEqual(imported['objects'][0]['frames'][0]['mask'],'mask.png')
        with tempfile.TemporaryDirectory() as root:
            with self.assertRaises(ValueError):import_bundle(Workspace(root),bundle('missing.png'))

    def test_segmented_scene_keeps_same_frame_background(self):
        self.manifest['frames'][0]['residual']='2.ply'
        self.manifest['frames'][1]['residual']='missing.ply'
        self.save()
        result=prepare(self.ws, ['0'], 0)
        background=result['background_frames']
        self.assertEqual(len(background),1)
        self.assertEqual(background[0]['frame_index'],0)
        self.assertEqual(background[0]['bounds']['min'],[6.,0.,0.])
        self.assertFalse(background[0]['static_verified'])
        self.assertEqual(background[0]['semantic_status'],'unclassified_residual')
        self.assertEqual(prepare(self.ws, ['0'], 1)['background_frames'][0]['status'],'unavailable')
        self.assertEqual(len(prepare(self.ws)['objects']),3)
