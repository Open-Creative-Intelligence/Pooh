import base64, hashlib, io, json, tempfile, unittest, zipfile
from pathlib import Path
import numpy as np
from PIL import Image
from starlette.testclient import TestClient
from spatial_harness.app.workbench import create_app
from spatial_harness.scene.metric_evidence import measure


def image():
    data=io.BytesIO();Image.new('RGB',(32,24),'gray').save(data,format='PNG')
    return 'data:image/png;base64,'+base64.b64encode(data.getvalue()).decode()


class ViewImages(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.app=create_app(Path(self.tmp.name));self.client=TestClient(self.app);self.client.__enter__()
        self.headers={'x-workbench-token':self.client.get('/api/bootstrap').json()['token']}
        self.project=self.app.state.store.create('test');self.ws=self.app.state.store.ws(self.project['id'])
        self.ws.path('work/scene.glb').write_bytes(b'glTF');self.ws.path('evidence/source.png').write_bytes(base64.b64decode(image().split(',')[1]))
        self.project.update(model='work/scene.glb',references=[{'id':'ref','path':'evidence/source.png'}]);self.app.state.store.save(self.project)
        self.url='/api/projects/'+self.project['id']+'/view-images'
        self.data={'version':self.project['version'],'camera':{'position':[1,2,3],'quaternion':[0,0,0,1],'projection_matrix':np.eye(4).flatten().tolist(),'width':32,'height':24,'time_seconds':2.5},'guides':dict.fromkeys(['render','normal','depth'],image()),'depth_encoding':{'kind':'log_camera_z_u8','z_min':1,'z_max':9},'references':['ref'],'prompt':'room','draft':{'schema':'pooh-studio-v1','cameras':[],'primitives':[],'transforms':[]}}
    def tearDown(self):
        self.client.__exit__(None,None,None);self.tmp.cleanup()
    def test_immutable_handoff_and_result_do_not_change_scene(self):
        before=self.app.state.store.project(self.project['id'])
        r=self.client.post(self.url,headers=self.headers,json=self.data);self.assertEqual(r.status_code,201,r.text)
        job=r.json();self.assertFalse(job['generation_automatic']);self.assertEqual(job['status'],'ready_for_review')
        with zipfile.ZipFile(self.ws.path(job['package'])) as z:
            self.assertIn('reference-1.png',z.namelist());self.assertIn('normal.png',z.namelist())
            self.assertIn('scene-info.txt',z.namelist());self.assertEqual(self.client.get('/api/projects/'+job['project_id']+'/files/'+job['package']).status_code,200)
            self.assertEqual(json.loads(z.read('camera.json'))['time_seconds'],2.5)
        r=self.client.post(self.url+'/'+job['id']+'/results',headers=self.headers,json={'image':image(),'provider':'test tool'})
        self.assertEqual(r.status_code,201,r.text);self.assertEqual(r.json()['status'],'candidate_available')
        self.assertEqual(self.app.state.store.project(self.project['id']),before)
        self.assertEqual(self.ws.path('work/scene.glb').read_bytes(),b'glTF')
    def test_scope_stale_grid_and_camera_rejected(self):
        self.assertEqual(self.client.post(self.url,json=self.data).status_code,403)
        for patch in [{'version':'stale'},{'references':['foreign']},{'references':[{}]},
                      {'camera':{**self.data['camera'],'width':33}},
                      {'camera':{**self.data['camera'],'projection_matrix':[0]*16}}]:
            r=self.client.post(self.url,headers=self.headers,json={**self.data,**patch});self.assertEqual(r.status_code,400,r.text)
        self.assertEqual(list(self.ws.path('evidence/view-images').glob('*/task.json')),[])


class MetricDistance(unittest.TestCase):
    def test_same_frame_distance_normals_invalid_and_modified_files(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d);points=np.zeros((3,3,3));points[:]=[0,0,2];points[1,2]=[3,4,2]
            valid=np.ones((3,3),dtype=bool);valid[0,0]=False;normal=np.zeros_like(points);normal[:]=[0,0,1];normal[1,2]=[1,0,0]
            files={}
            for name,a in [('points_camera_m',points),('valid',valid),('normals_camera',normal)]:
                f=p/(name+'.npy');np.save(f,a);files[name]={'path':f.name,'sha256':hashlib.sha256(f.read_bytes()).hexdigest()}
            (p/'metadata.json').write_text(json.dumps({'files':files,'width':3,'height':3,'scale_status':'model_predicted_metric_not_measured'}))
            r=measure(p,[[1,1],[2,1]]);self.assertAlmostEqual(r['distance_m'],5);self.assertAlmostEqual(r['normal_angle_degrees'],90);self.assertFalse(r['calibrated'])
            with self.assertRaises(ValueError):measure(p,[[0,0],[1,1]])
            with self.assertRaises(ValueError):measure(p,[[3,0],[1,1]])
            np.save(p/'points_camera_m.npy',points+1)
            with self.assertRaisesRegex(ValueError,'证据已变化'):measure(p,[[1,1],[2,1]])


class AutomaticViewImages(ViewImages):
    def setUp(self):
        import asyncio
        super().setUp()
        self.client.__exit__(None,None,None)
        class Bridge:
            execution_lock=asyncio.Lock()
            async def status(self):return {'connected':True}
            async def _rpc(self,*a):return {'imageGeneration':True}
            async def close(self):pass
        self.app=create_app(Path(self.tmp.name),allow_execution=True,codex_connection=Bridge());self.client=TestClient(self.app);self.client.__enter__()
        self.headers={'x-workbench-token':self.client.get('/api/bootstrap').json()['token']}
    def review(self, job, note=''):
        from unittest.mock import patch, AsyncMock
        url = self.url+'/'+job['id']+'/plan'
        with patch('spatial_harness.agent.view_image_plan.review',new=AsyncMock(return_value=({'en':'Preserve the room '+note,'zh':'保留场景 '+note},{}))):
            response = self.client.post(url,headers=self.headers,json={'direction':note})
        self.assertEqual(response.status_code,200,response.text)
        sha=response.json()['plan_sha256']
        saved=self.ws.path('evidence/view-images/'+job['id']+'/plan.json')
        self.assertEqual(sha,hashlib.sha256(saved.read_bytes()).hexdigest())
        return {'plan_sha256':sha}

    def test_generate_and_repeat_request_preserve_scene(self):
        import asyncio,time
        from unittest.mock import patch
        calls=[]
        async def run(bridge,folder,task,progress):
            calls.append(task['id']);progress('running','Generating');await asyncio.sleep(.03)
            return {'raw':base64.b64decode(image().split(',')[1]),'size':(32,24),'thread_id':'t','turn_id':'u','model':'native','usage':{'estimated_cost_usd':None}}
        job=self.client.post(self.url,headers=self.headers,json=self.data).json();url=self.url+'/'+job['id']+'/generate'
        self.assertEqual(self.client.post(url,headers=self.headers,json={}).status_code,409)
        old = self.review(job)
        consent = self.review(job,'Keep daylight')
        self.assertEqual(self.client.post(url,headers=self.headers,json=old).status_code,409)
        with patch('spatial_harness.agent.view_image_runtime.run',run):
            self.assertEqual(self.client.post(url).status_code,403)
            self.assertEqual(self.client.post(url,headers=self.headers,json=consent).status_code,202)
            self.client.post(url,headers=self.headers,json=consent)
            for _ in range(100):
                j=self.client.get(self.url,headers=self.headers).json()['jobs'][0]
                if j['status']=='candidate_available':break
                time.sleep(.01)
            self.assertEqual(j['status'],'candidate_available');self.assertEqual(len(j['results']),1)
            self.client.post(url,headers=self.headers,json=consent);self.assertEqual(len(calls),1)
            self.assertEqual(self.ws.path('work/scene.glb').read_bytes(),b'glTF')
    def test_changed_baseline_inputs_require_their_own_review(self):
        job=self.client.post(self.url,headers=self.headers,json=self.data).json()
        consent=self.review(job)
        path=self.ws.path('evidence/view-images/'+job['id']+'/task.json')
        saved=json.loads(path.read_text());saved['confirmed_plan_sha256']=consent['plan_sha256'];path.write_text(json.dumps(saved))
        self.client.post(self.url+'/'+job['id']+'/results',headers=self.headers,json={'image':image(),'provider':'test'})
        response=self.client.post(self.url+'/'+job['id']+'/comparison',headers=self.headers,json={**consent,'method':'legacy'})
        self.assertEqual(response.status_code,201,response.text)
        baseline=response.json();self.assertEqual(baseline['status'],'ready_for_review');self.assertNotIn('review',baseline['plan'])
        self.assertEqual(self.client.post(self.url+'/'+baseline['id']+'/generate',headers=self.headers,json={'plan_sha256':baseline['plan_sha256']}).status_code,409)

    def test_cancel_and_restart_are_not_success(self):
        import asyncio,time
        from unittest.mock import patch
        async def run(*args):await asyncio.sleep(100)
        job=self.client.post(self.url,headers=self.headers,json=self.data).json();url=self.url+'/'+job['id']
        with patch('spatial_harness.agent.view_image_runtime.run',run):
            self.client.post(url+'/generate',headers=self.headers,json=self.review(job))
            j=self.client.post(url+'/cancel',headers=self.headers).json()
            self.assertEqual(j['status'],'cancelled');self.assertEqual(j['results'],[])
        path=self.ws.path('evidence/view-images/'+job['id']+'/task.json');j['status']='running';path.write_text(json.dumps(j))
        j=self.client.get(self.url,headers=self.headers).json()['jobs'][0]
        self.assertEqual(j['status'],'interrupted');self.assertEqual(j['results'],[])
