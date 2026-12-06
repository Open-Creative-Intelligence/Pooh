import copy
from importlib.util import find_spec
import unittest
import numpy as np
from spatial_harness.app.location_verification import stage_for
from spatial_harness.reconstruction.location_sampling import sample
from spatial_harness.reconstruction.location_alignment import classify, decide, measure


class LocationTests(unittest.TestCase):
    def test_balanced_exact_sampling(self):
        shots=[dict(id=i,group='a',start=i,end=i+1,requested=3,probe=False,context=True) for i in range(8)]
        plan=sample(dict(shots=shots,candidate=None),[.25+i/8 for i in range(64)],{'video_frames':4})
        self.assertEqual([f['shot'] for f in plan['frames']],[0,2,5,7])
        self.assertEqual(plan['limit'],4)
        self.assertEqual(sum(s['count'] for s in plan['shots']),4)
        self.assertTrue(all(f['shot']<=f['time_seconds']<f['shot']+1 for f in plan['frames']))

    def test_projection_and_pose_classes(self):
        xy=np.array([(x,y) for x in range(8,57,8) for y in range(8,57,8)])
        camera=(np.ones((64,64)),np.eye(3),np.eye(4))
        correct=measure(xy,xy,camera,camera)
        self.assertEqual(classify(correct,False),'located')
        wrong=measure(xy,xy[::-1],camera,camera)
        self.assertEqual(classify(wrong,True),'unlocated')
        self.assertEqual(classify(wrong,False),'suspect')

    def test_probe_never_bridges_components_or_merges(self):
        shots=[dict(id=i,group='a' if i<4 else 'b',probe=i>=4,context=True,count=1) for i in range(6)]
        plan=dict(shots=shots,frames=[dict(shot=i,probe=i>=4) for i in range(6)],candidate=dict(group='b'))
        saved=copy.deepcopy(plan)
        edges=[dict(a=a,b=b,points=21,cells=5,fraction=.8) for a,b in [(0,1),(2,3),(4,0),(5,1),(4,2)]]
        rows,proposal=decide(plan,edges)
        self.assertEqual([s['id'] for s in rows if s['status']=='located'],[0,1])
        self.assertTrue(proposal['suggested'])
        self.assertEqual(plan,saved)
        self.assertEqual(proposal['decision'],'pending')

    def test_director_cameras_keep_source_time(self):
        c=dict(world_to_camera=np.diag([1,-1,-1,1]).tolist(),width=512,height=288,fx=280,fy=280)
        result=dict(frames=[dict(calibration=c,time_seconds=t) for t in (12.,156.)],
                    shots=[dict(id=2,start=11,end=15,status='located',frames=[0]),
                           dict(id=7,start=116,end=120,status='unlocated',frames=[]),
                           dict(id=10,start=155,end=159,status='located',frames=[1])])
        stage=stage_for(result)
        self.assertEqual(stage['source_time_origin'],11)
        self.assertEqual([c['name'] for c in stage['cameras']],['原片镜头 2','原片镜头 10'])
        self.assertEqual([c['t'] for c in stage['cuts']],[0,144])
        self.assertEqual(stage['cameras'][1]['keys'][0]['t'],145)


    @unittest.skipUnless(find_spec('cv2'),
                         'OpenCV is an optional geometry dependency')
    def test_depth_pose_refit_predicts_points_excluded_from_the_fit(self):
        from spatial_harness.reconstruction.location_refinement import estimate
        rng=np.random.default_rng(32)
        depth=rng.uniform(1.2,3.2,(100,100))
        xy=np.array([(x,y) for x in range(12,84,8) for y in range(12,84,8)],dtype=float)
        k=np.array([[90.,0,50],[0,90.,50],[0,0,1.]])
        z=depth[xy[:,1].astype(int),xy[:,0].astype(int)]
        uv=xy.copy()
        uv[:,0]+=9/z
        target=np.ones_like(depth)
        x,y=np.rint(uv).astype(int).T
        target[y,x]=z/1.25
        fitted=estimate(xy,uv,(depth,k),(target,k))
        self.assertIsNotNone(fitted)
        r,t,scale,stats,hold=fitted
        np.testing.assert_allclose(t,[.1,0,0],atol=1e-4)
        self.assertAlmostEqual(scale,1.25,places=4)
        self.assertEqual(stats['points'],len(hold))
        self.assertLess(len(hold),len(xy))
        self.assertIsNone(estimate(xy,uv[rng.permutation(len(uv))],(depth,k),(target,k)))

    def test_reviewed_scene_supports_reverse_shot_and_motion_gets_more_frames(self):
        from tempfile import TemporaryDirectory
        from pathlib import Path
        from PIL import Image
        from spatial_harness.reconstruction.location_sampling import request_for
        with TemporaryDirectory() as tmp:
            root=Path(tmp)
            for name,color in [('red','red'),('blue','blue')]:
                Image.new('RGB',(64,48),color).save(root/(name+'.jpg'))
            shots=[dict(id=i,start=i*5,end=i*5+5,group='a',scene_id='s1',thumb='red.jpg') for i in range(1,34)]
            shots[1].update(thumb='blue.jpg',samples=['blue.jpg','red.jpg','blue.jpg'])
            doc=dict(shots=shots,scenes=[dict(id='s1',group='a',representatives=[1,33],review={'name':'Living room'})])
            result=request_for(doc,list(range(1,34)),root,False)
            self.assertTrue(result['shots'][1]['context'])
            self.assertGreater(result['shots'][1]['requested'],result['shots'][0]['requested'])
            self.assertIsNone(result['candidate'])

    def test_only_confirmation_changes_membership_and_repeated_confirmation_is_safe(self):
        import json
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from starlette.testclient import TestClient
        from spatial_harness.app.workbench import create_app
        from spatial_harness.app.location_verification import FOLDER
        from unittest.mock import patch
        with TemporaryDirectory() as tmp, patch.dict('os.environ', {'POOH_EXPERIMENTAL_LOCATION_3D': '1'}):
            app=create_app(Path(tmp))
            with TestClient(app) as client:
                store=app.state.store
                parent=store.create('source')
                parent['videos']=[dict(id='v',path='evidence/test.mp4',name='fixture')]
                store.save(parent)
                folder=store.ws(parent['id']).path('evidence/video-breakdown/v')
                folder.mkdir(parents=True)
                shots=[dict(id=i+1,scene_id=f's{i+1}',group=g,start=i,end=i+1) for i,g in enumerate('aabb')]
                (folder/'breakdown.json').write_text(json.dumps(dict(shots=shots,scenes=[])))
                child=store.create('verify')
                child['location_verification']=dict(project_id=parent['id'],video_id='v')
                store.save(child)
                base=store.ws(child['id']).path(FOLDER)
                base.mkdir()
                (base/'status.json').write_text(json.dumps(dict(project_id=child['id'],state='done',group='a',
                    candidate=dict(group='b',probe_shots=[3,4],target_shots=[1,2],suggested=True,decision='pending'))))
                (folder/'location-runs.json').write_text(json.dumps([dict(project_id=child['id'])]))
                url=f"/api/projects/{parent['id']}/videos/v/location-verification"
                headers={'x-workbench-token':client.get('/api/bootstrap').json()['token']}
                self.assertTrue(client.get(url,headers=headers).json()[0]['candidate']['suggested'])
                self.assertEqual(json.loads((folder/'breakdown.json').read_text())['shots'],shots)
                for _ in range(2):
                    response=client.post(url+'/confirm',headers=headers,json=dict(project_id=child['id']))
                    self.assertEqual(response.status_code,200,response.text)
                doc=json.loads((folder/'breakdown.json').read_text())
                self.assertEqual([s['group'] for s in doc['shots']],list('aaaa'))
                self.assertEqual(len(doc['location_merge_decisions']),1)

    def test_experimental_location_routes_are_off_by_default(self):
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from unittest.mock import patch
        from starlette.testclient import TestClient
        from spatial_harness.app.workbench import create_app
        with TemporaryDirectory() as tmp, patch.dict('os.environ', {'POOH_EXPERIMENTAL_LOCATION_3D': ''}):
            app=create_app(Path(tmp))
            self.assertFalse(any('location-verification' in r.path for r in app.routes))
            self.assertTrue(any(r.path.endswith('/segment') for r in app.routes))
            with TestClient(app) as client:
                self.assertFalse(client.get('/api/bootstrap').json()['location_verification_enabled'])
