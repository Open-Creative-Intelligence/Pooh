import base64
import hashlib
import json
import tempfile
import time
import unittest
from pathlib import Path
from urllib.parse import quote
from unittest.mock import patch
from starlette.testclient import TestClient
from spatial_harness.app.workbench import create_app

PNG = b'\x89PNG\r\n\x1a\n' + b'test-fixture'
async def fake_runner(ws, context, backend, orchestrator, event):
    assert 'evidence/feedback.json' in context
    assert ws.path('evidence/marked.png').read_bytes() == PNG
    event({'stage':'editing','message':'test runner'})
    for ext, data in [('glb',b'glTF-candidate'), ('blend',b'BLENDER-candidate'), ('png', PNG)]:
        ws.path('work/scene.'+ext).write_bytes(data)
    return 'test candidate; no quality claim'

class WorkbenchTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.app = create_app(Path(self.temp.name), allow_execution=True, runner=fake_runner)
        self.client = TestClient(self.app).__enter__()
        self.headers = {'x-workbench-token': self.client.get('/api/bootstrap').json()['token']}
        response = self.client.post('/api/projects', content=b'glTF-original', headers={
            **self.headers, 'x-filename':'room.glb','x-title':quote('测试房间')})
        self.assertEqual(response.status_code,201)
        self.project = response.json()
        self.base = '/api/projects/' + self.project['id']
    def tearDown(self):
        self.client.__exit__(None,None,None)
        self.temp.cleanup()
    def payload(self):
        return dict(instruction='修改选中柜门', version=self.project['version'],layer='model',
            mark={'mode':'pick','objects':[{'id':'node:0.1','name':'Cabinet'}],
                  'samples':[{'point':[1,2,3],'object_id':'node:0.1'}]},
            camera={'position':[4,5,6],'target':[0,1,0]},
            screenshot='data:image/png;base64,'+base64.b64encode(PNG).decode())
    def feedback(self):
        response=self.client.post(self.base+'/feedback',json=self.payload(),headers=self.headers)
        self.assertEqual(response.status_code,201,response.text)
        return response.json()
    def job(self):
        f=self.feedback()
        response=self.client.post(self.base+'/jobs',json={'feedback_id':f['id'],'backend':'gemini','orchestrator':'gemini'},headers=self.headers)
        self.assertEqual(response.status_code,202,response.text)
        for _ in range(100):
            jobs=self.client.get(self.base).json()['jobs']
            if jobs and jobs[0]['status'] not in ('queued','running'):
                return jobs[0]
            time.sleep(.01)
        self.fail('job did not finish')
    def test_user_point_cloud_attaches_once_without_alignment_claims(self):
        ply=b"ply\nformat ascii 1.0\nelement vertex 1\nproperty float x\nproperty float y\nproperty float z\nend_header\n0 0 0\n"
        bad=self.client.post(self.base+'/cloud',content=b'not a ply',headers=self.headers)
        self.assertEqual(bad.status_code,400)
        response=self.client.post(self.base+'/cloud',content=ply,headers=self.headers)
        self.assertEqual(response.status_code,201,response.text)
        project=response.json()
        self.assertEqual((project['cloud'],project['cloud_source'],project['model']),('evidence/reference.ply','user','work/scene.glb'))
        self.assertEqual(self.client.get(self.base+'/files/evidence/reference.ply').content,ply)
        brief=self.client.get(self.base+'/files/evidence/brief.json').json()
        self.assertIn('未与图片或视频相机配准',brief['user_cloud_note'])
        again=self.client.post(self.base+'/cloud',content=ply,headers=self.headers)
        self.assertEqual(again.status_code,400)
        self.assertIn('已有点云',again.json()['error'])

    def test_perception_step_choice_is_validated(self):
        response=self.client.post(self.base+'/perception',json={'steps':['vggt']},headers=self.headers)
        self.assertEqual(response.json()['state'],'skipped')   # no GPU in this app: the import goes on as usual

    def test_pointcloud_import_keeps_source_without_claiming_generated_scene(self):
        ply=b"ply\nformat ascii 1.0\nelement vertex 2\nproperty float x\nproperty float y\nproperty float z\nend_header\n0 0 0\n1 2 3\n"
        response=self.client.post('/api/projects', content=ply,
            headers={**self.headers,'x-filename':'cloud.ply'})
        self.assertEqual(response.status_code,201)
        project=response.json()
        self.assertIsNone(project['model'])
        self.assertEqual(project['cloud'],'evidence/reference.ply')
        self.assertEqual(self.client.get('/api/projects/'+project['id']+'/files/'+project['cloud']).content,ply)

    def test_reference_upload_beyond_old_gallery_limit(self):
        ids=[]
        for _ in range(33):
            response=self.client.post(self.base+'/references',content=PNG,headers=self.headers)
            self.assertEqual(response.status_code,201,response.text)
            ids.append(response.json()['id'])
        payload=self.payload();payload['reference_ids']=ids
        result=self.client.post(self.base+'/feedback',json=payload,headers=self.headers)
        self.assertEqual(result.status_code,201,result.text)
        self.assertEqual(len(result.json()['references']),33)

    def test_feedback_accepts_all_26_references(self):
        refs=[self.client.post(self.base+'/references',content=PNG,headers=self.headers).json()['id'] for _ in range(26)]
        payload=self.payload();payload['reference_ids']=refs
        response=self.client.post(self.base+'/feedback',json=payload,headers=self.headers)
        self.assertEqual(response.status_code,201,response.text)
        self.assertEqual(len(response.json()['references']),26)

    def test_visual_annotations_reuse_full_original_and_keep_frozen_context(self):
        ref = self.client.post(self.base+'/references', content=PNG, headers=self.headers).json()
        payload = self.payload()
        payload['reference_ids'] = [ref['id']]
        annotation = {'schema_version': 1, 'project_id': self.project['id'],
                      'version': self.project['version'], 'camera': {'position': [9, 8, 7]},
                      'items': [{'id': 1, 'kind': 'arrow', 'start': [.1, .2], 'end': [.7, .8],
                                 'source': ref['id'], 'reference_id': ref['id'], 'note': '修复边缘'}]}
        payload['mark']['visual_annotations'] = annotation
        saved = self.client.post(self.base+'/feedback', json=payload, headers=self.headers)
        self.assertEqual(saved.status_code, 201, saved.text)
        record = saved.json()
        self.assertEqual(record['mark']['visual_annotations'], annotation)
        self.assertEqual(record['references'][0]['path'], ref['path'])
        self.assertEqual(self.client.get(self.base+'/files/'+ref['path']).content, PNG)
        # Saving an annotation does not run a model or add a second reference image.
        project = self.client.get(self.base).json()
        self.assertEqual(len(project['project']['references']), 1)
        self.assertEqual(project['jobs'], [])
        payload['version'] = 'stale-version'
        rejected = self.client.post(self.base+'/feedback', json=payload, headers=self.headers)
        self.assertNotEqual(rejected.status_code, 201)

    def test_reference_crop_is_frozen_per_feedback(self):
        ref=self.client.post(self.base+'/references',content=PNG,headers=self.headers).json()
        payload=self.payload();payload['reference_ids']=[ref['id']]
        region={'reference_id':ref['id'],'bbox':[.1,.2,.4,.6],
                'coordinate_system':'normalized_image_xyxy','source_width':1600,'source_height':1000}
        payload['mark']['reference_region']=region
        first=self.client.post(self.base+'/feedback',json=payload,headers=self.headers)
        self.assertEqual(first.status_code,201,first.text)
        region['bbox']=[.5,.5,.8,.9]
        second=self.client.post(self.base+'/feedback',json=payload,headers=self.headers)
        self.assertEqual(second.status_code,201,second.text)
        records={f['id']:f for f in self.client.get(self.base).json()['feedback']}
        self.assertEqual(records[first.json()['id']]['mark']['reference_region']['bbox'],[.1,.2,.4,.6])
        self.assertEqual(records[second.json()['id']]['mark']['reference_region']['bbox'],[.5,.5,.8,.9])
        self.assertEqual(records[first.json()['id']]['reference_ids'],[ref['id']])

    def test_reference_upload_feedback_and_project_isolation(self):
        response=self.client.post(self.base+'/references',content=PNG,headers={**self.headers,'x-filename':quote('原图.png')})
        self.assertEqual(response.status_code,201,response.text)
        ref=response.json()
        self.assertEqual(ref['name'],'原图.png')
        self.assertEqual(self.client.get(self.base+'/files/'+ref['path']).content,PNG)
        payload=self.payload();payload['reference_ids']=[ref['id']]
        response=self.client.post(self.base+'/feedback',json=payload,headers=self.headers)
        self.assertEqual(response.status_code,201,response.text)
        self.assertEqual(response.json()['references'][0]['path'],ref['path'])
        payload['reference_ids']=['f'*32]
        self.assertEqual(self.client.post(self.base+'/feedback',json=payload,headers=self.headers).status_code,400)
        self.assertEqual(self.client.post(self.base+'/references',content=b'<svg/>',headers=self.headers).status_code,400)

    def test_feedback_roundtrip_and_guards(self):
        self.assertEqual(self.project['title'],'测试房间')
        f=self.feedback()
        loaded=self.client.get(self.base).json()['feedback'][0]
        self.assertEqual(loaded['camera'],self.payload()['camera'])
        self.assertEqual(loaded['mark'],self.payload()['mark'])
        self.assertEqual(self.client.get(self.base+'/files/'+f['screenshot']).content,PNG)
        self.assertEqual(self.client.post(self.base+'/feedback',json=self.payload()).status_code,403)
        bad=self.payload();bad['version']='a'*32
        self.assertEqual(self.client.post(self.base+'/feedback',json=bad,headers=self.headers).status_code,400)
        bad=self.payload();bad['screenshot']='data:image/png;base64,YmFk'
        self.assertEqual(self.client.post(self.base+'/feedback',json=bad,headers=self.headers).status_code,400)
    def test_project_notes_limits_token_and_history(self):
        endpoint = self.base + '/notes'
        get = lambda: self.client.get(endpoint).json()
        self.assertEqual((get()['content'], get()['updated_at']), ('', None))
        root = self.app.state.store.ws(self.project['id']).root
        self.assertEqual((root / 'notes.md').read_bytes(), b'')
        content = '🧗' * 8000
        self.assertEqual(self.client.put(endpoint, json={'content': content}).status_code, 403)
        for invalid in (content + '人', 123, None):
            self.assertEqual(self.client.put(endpoint, headers=self.headers, json={'content': invalid}).status_code, 400)
        result = self.client.put(endpoint, headers=self.headers, json={'content': content})
        self.assertEqual(result.status_code, 200, result.text)
        notes = result.json()
        self.assertEqual(get(), notes)
        self.assertEqual(notes['sha256'], hashlib.sha256(content.encode()).hexdigest())
        self.assertIsInstance(notes['updated_at'], float)
        self.assertEqual((root / 'notes.md').read_bytes(), content.encode())
        self.assertEqual(self.client.put(endpoint, headers=self.headers, json={'content': content}).json(), notes)
        cleared = self.client.put(endpoint, headers=self.headers, json={'content': ''}).json()
        history = json.loads((root / 'logs/notes-history.json').read_bytes())
        self.assertEqual(history, [{k: version[k] for k in ('updated_at','sha256')} for version in (notes, cleared)])
        self.assertEqual(get()['content'], '')

    def test_candidate_accept_and_restore(self):
        job=self.job()
        self.assertEqual(job['status'],'review')
        path=self.app.state.store.ws(self.project['id']).path('work/scene.glb')
        self.assertEqual(path.read_bytes(),b'glTF-original')
        response=self.client.post(self.base+'/jobs/'+job['id'],json={'action':'accept'},headers=self.headers)
        self.assertEqual(response.status_code,200,response.text)
        self.assertEqual(path.read_bytes(),b'glTF-candidate')
        response=self.client.post(self.base+'/restore',json={'version':self.project['version']},headers=self.headers)
        self.assertEqual(response.status_code,200,response.text)
        self.assertEqual(path.read_bytes(),b'glTF-original')
    def test_reject_keeps_original(self):
        job=self.job()
        response=self.client.post(self.base+'/jobs/'+job['id'],json={'action':'reject'},headers=self.headers)
        self.assertEqual(response.status_code,200)
        self.assertEqual(self.app.state.store.ws(self.project['id']).path('work/scene.glb').read_bytes(),b'glTF-original')

    def test_job_counts_sanity_types_beyond_display_limit(self):
        issues = [{'type': 'floating'}] * 20 + [{'type': 'sunk'}]
        with patch('spatial_harness.scene.scene_sanity.check_candidate',
                   return_value={'ok': False, 'count': 21, 'issues': issues}) as check:
            sanity = self.job()['sanity']
        self.assertIsNone(check.call_args.kwargs['limit'])
        self.assertEqual(sanity['by_type'], {'floating': 20, 'sunk': 1})
        self.assertEqual(sanity['issues'], issues[:20])

    def test_no_change_records_missing_pose_follow_on_job_card(self):
        ws = self.app.state.store.ws(self.project['id'])
        ws.path('work/scene.glb').write_bytes(b'glTF-candidate')  # Identical to the runner's export.
        issues = [{'type':'pose_not_followed','objects':['lead'],'text':'missing pose keys'}]
        with patch('spatial_harness.scene.scene_sanity.check_candidate',return_value={'ok':False,'count':1,'issues':issues}) as check:
            job = self.job()
        check.assert_called_once()
        self.assertEqual(job['status'],'no_change')
        self.assertEqual(job['sanity']['issues'],issues)
        self.assertTrue(any(e['stage']=='sanity' for e in job['events']))
        self.assertIn('未检测到场景变化',job['message'])
    def test_stale_candidate_is_not_accepted(self):
        job=self.job()
        self.client.post(self.base+'/restore',json={'version':self.project['version']},headers=self.headers)
        response=self.client.post(self.base+'/jobs/'+job['id'],json={'action':'accept'},headers=self.headers)
        self.assertEqual(response.status_code,400)
    def test_no_key_fails_before_execution(self):
        with tempfile.TemporaryDirectory() as root, patch.dict('os.environ',{},clear=True):
            app=create_app(Path(root),allow_execution=True)
            with TestClient(app) as client:
                headers={'x-workbench-token':client.get('/api/bootstrap').json()['token']}
                project=client.post('/api/projects',content=b'glTF-original',headers={**headers,'x-filename':'a.glb'}).json()
                payload=self.payload();payload['version']=project['version']
                base='/api/projects/'+project['id']
                feedback=client.post(base+'/feedback',json=payload,headers=headers).json()
                response=client.post(base+'/jobs',json={'feedback_id':feedback['id'],'backend':'gemini','orchestrator':'gemini'},headers=headers)
                self.assertEqual(response.status_code,400,response.text)
                self.assertEqual(app.state.store.jobs(project['id']),[])

    def test_unversioned_file_change_blocks_old_feedback(self):
        f=self.feedback()
        ws=self.app.state.store.ws(self.project['id'])
        ws.path('work/scene.glb').write_bytes(b'changed externally')
        response=self.client.post(self.base+'/jobs',json={'feedback_id':f['id'],'backend':'gemini','orchestrator':'gemini'},headers=self.headers)
        self.assertEqual(response.status_code,400,response.text)

    def test_accept_rejects_changed_original_or_candidate(self):
        job=self.job();self.assertEqual(job['status'],'review')
        ws=self.app.state.store.ws(self.project['id'])
        original=ws.path('work/scene.glb').read_bytes()
        ws.path(f"jobs/{job['id']}/branch/work/scene.glb").write_bytes(b'changed after review')
        response=self.client.post(self.base+f"/jobs/{job['id']}",json={'action':'accept'},headers=self.headers)
        self.assertEqual(response.status_code,400,response.text)
        self.assertEqual(ws.path('work/scene.glb').read_bytes(),original)

    def test_multiple_user_regions_are_attached_even_without_auto_references(self):
        ref=self.client.post(self.base+'/references',content=PNG,headers=self.headers).json()
        payload=self.payload();payload['reference_ids']=[]
        payload['mark']['reference_regions']=[{'reference_id':ref['id'],'bbox':[0,.1,.5,.7],
                                              'target':'Chair','note':'Match curve'}]
        response=self.client.post(self.base+'/feedback',json=payload,headers=self.headers)
        self.assertEqual(response.status_code,201,response.text)
        self.assertEqual(response.json()['references'][0]['id'],ref['id'])
        self.assertEqual(response.json()['mark']['reference_regions'][0]['note'],'Match curve')
        payload['mark']['reference_regions'][0]['reference_id']='other-project'
        self.assertEqual(self.client.post(self.base+'/feedback',json=payload,headers=self.headers).status_code,400)
