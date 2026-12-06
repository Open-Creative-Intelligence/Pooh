import asyncio
import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from PIL import Image
from spatial_harness.reconstruction.segmentation_plan import generate,validate,load_plan,tracking_request

class SegmentationPlanTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.paths=[]
        for i in range(8):
            p=Path(self.tmp.name)/f'{i}.png';Image.new('RGB',(30,30),(i,0,0)).save(p);self.paths.append(p)
        self.times=list(range(8));self.calls=0
    async def model(self,messages):
        self.calls+=1
        self.frames=json.loads(messages[1]['content'][0]['text'])['frames']
        target={'label':'person','sam_prompt':'person','frame_index':self.frames[-1]['index'],
                'independent_asset':True,'motion_status':'candidate_dynamic','purpose':'analyze_motion','reason':'Possible pose change'}
        return SimpleNamespace(content=json.dumps({'targets':[target],'uncertain':['Camera motion not excluded']}),usage_metadata={'input_tokens':10})
    def test_one_call_four_frames_roundtrip_and_motion_unknown(self):
        plan=asyncio.run(generate(self.paths,self.times,'Build scene','test:model','video-hash',self.model))
        self.assertEqual(self.calls,1);self.assertEqual(len(self.frames),4)
        self.assertFalse(plan['motion_verified']);self.assertEqual(plan['usage']['input_tokens'],10)
        p=Path(self.tmp.name)/'plan.json';p.write_text(json.dumps(plan))
        self.assertEqual(load_plan(p,'video-hash',self.paths,self.times)['targets'][0]['frame_index'],7)
        with self.assertRaises(ValueError):load_plan(p,'different-video',self.paths,self.times)
        Image.new('RGB',(30,30),'red').save(self.paths[1])
        with self.assertRaises(ValueError):load_plan(p,'video-hash',self.paths,self.times)
    def test_unseen_frame_and_verified_motion_rejected(self):
        plan=asyncio.run(generate(self.paths,self.times,'Build','test:model','hash',self.model))
        result={'targets':plan['targets'],'uncertain':[]}
        with self.assertRaises(ValueError):validate(result,{0})
        result['targets'][0]['motion_status']='verified'
        with self.assertRaises(ValueError):validate(result,{7})
    def test_invalid_output_preserves_usage_without_retry(self):
        async def invalid(_):
            self.calls+=1
            return SimpleNamespace(content='bad json',usage_metadata={'output_tokens':99})
        plan=asyncio.run(generate(self.paths,self.times,'Build','test:model','hash',invalid))
        self.assertEqual(plan['status'],'failed');self.assertEqual(self.calls,1)
        self.assertEqual(plan['usage']['output_tokens'],99)
    def test_no_targets_is_allowed_not_invented(self):
        self.assertEqual(validate({'targets':[],'uncertain':['No visible requested object']},{0})['targets'],[])
    def test_bidirectional_tracking_from_seed(self):
        self.assertEqual(tracking_request('s',3,8)['propagation_direction'],'both')
        self.assertEqual(tracking_request('s',0,8)['propagation_direction'],'forward')
        self.assertEqual(tracking_request('s',7,8)['propagation_direction'],'backward')
        self.assertEqual(tracking_request('s',3,8)['start_frame_index'],3)
    def test_worker_consumes_plan_seed_and_keeps_hypothesis(self):
        import numpy as np
        from unittest.mock import patch
        from spatial_harness.reconstruction.worker import build,video_hash
        video=Path(self.tmp.name)/'video.mp4';video.write_bytes(b'offline-video')
        plan=asyncio.run(generate(self.paths,self.times,'Build','test:model',video_hash(video),self.model))
        planpath=Path(self.tmp.name)/'plan.json';planpath.write_text(json.dumps(plan))
        requests=[]
        class Predictor:
            def handle_request(self,r):
                requests.append(r);return {'session_id':'s'}
            def handle_stream_request(self,r):
                requests.append(r)
                for i in [7,7,0]:
                    yield {'frame_index':i,'outputs':{'out_obj_ids':np.array([1]),'out_binary_masks':np.ones((1,4,4)),'out_probs':np.array([.9])}}
        fake_torch=SimpleNamespace(cuda=SimpleNamespace(is_available=lambda:True))
        fake_builder=SimpleNamespace(build_sam3_video_predictor=lambda **kw:Predictor())
        args=SimpleNamespace(video=video,output=Path(self.tmp.name)/'result',research_use=True,
             omega_checkpoint=video,sam_checkpoint=video,frames=8,resolution=512,pose_model=None,plan=planpath,auto_plan=False,prompts=None)
        predictions=(np.zeros((8,4,4,3),dtype=np.uint8),np.ones((8,4,4)),np.ones((8,4,4)),
                     np.tile(np.eye(4)[:3],(8,1,1)),np.tile(np.eye(3),(8,1,1)),[{"frames":[0,7],"scale":1.0,"median_residual_relative":0.0}])
        with patch.dict('sys.modules',{'torch':fake_torch,'sam3':SimpleNamespace(),'sam3.model_builder':fake_builder}),patch('spatial_harness.reconstruction.worker.sample',return_value=(self.paths,self.times)),patch('spatial_harness.reconstruction.worker.predict_geometry',return_value=predictions):
            archive=build(args)
            choice = {'pictures': [{'numbers': [1], 'description': 'A seated person.'}], 'summary': 'A seated person.',
                      'used': ['person'], 'reasoning': 'Seating matters.', 'left_out': ['wall: static'],
                      'targets': [{'prompt': 'person', 'why': 'Seated in picture 1.', 'pictures': [1], 'held_by': None}]}
            choice_path = Path(self.tmp.name) / 'segmentation-choice.json'
            choice_path.write_text(json.dumps(choice))
            explicit = SimpleNamespace(**{**vars(args), 'output': args.output.with_name('with-choice'),
                                          'plan': None, 'prompts': ['person'], 'segmentation_choice': choice_path})
            with_choice = build(explicit)
        import zipfile
        with zipfile.ZipFile(with_choice) as bundle:
            saved = json.loads(bundle.read('manifest.json'))['segmentation_targets']
        for key in ('pictures', 'summary', 'reasoning', 'left_out', 'used'):
            self.assertEqual(saved[key], choice[key])
        self.assertEqual({k: saved['targets'][0][k] for k in choice['targets'][0]}, choice['targets'][0])
        self.assertTrue(archive.exists())
        self.assertEqual(next(r for r in requests if r['type']=='add_prompt')['frame_index'],7)
        manifest=json.loads((args.output/'manifest.json').read_text())
        obj=manifest['objects'][0]
        self.assertEqual(obj['motion'],'unknown');self.assertEqual(obj['planning_hint']['motion_status'],'candidate_dynamic')
        self.assertEqual(len(obj['frames']),2)
