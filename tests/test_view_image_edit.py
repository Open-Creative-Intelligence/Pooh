import base64,io,json,unittest
from unittest.mock import patch
from PIL import Image
from spatial_harness.app import view_image_edit as edit
import test_view_images as fixture
from spatial_harness.agent import view_image_plan as plans


def mask(size=(32,24)):
    im=Image.new('L',size);im.paste(255,(5,5,15,15));b=io.BytesIO();im.save(b,format='PNG');return 'data:image/png;base64,'+base64.b64encode(b.getvalue()).decode()

class EditRoutes(unittest.TestCase):
    setUp=fixture.ViewImages.setUp
    tearDown=fixture.ViewImages.tearDown
    def base(self):
        t=self.client.post(self.url,headers=self.headers,json=self.data).json()
        t=self.client.post(self.url+'/'+t['id']+'/results',headers=self.headers,json={'image':fixture.image(),'provider':'test'}).json()
        return t
    def test_fast_reuses_inputs_hashes_and_no_review_or_snapshot(self):
        parent=self.base();source=self.ws.path(parent['guide']).parent
        request=dict(index=0,request_id='test-request-000001',submit=False,locked=True,direction='Teal gate',regions=[dict(mask=mask(),label='gate',instruction='Teal gate')])
        with patch('spatial_harness.app.view_image_snapshot.prepare',side_effect=AssertionError('No snapshot')),patch('spatial_harness.agent.view_image_plan.review',side_effect=AssertionError('No review')):
            response=self.client.post(self.url+'/'+parent['id']+'/quick-edit',headers=self.headers,json=request)
        self.assertEqual(response.status_code,201,response.text);t=response.json();self.assertEqual(t['status'],'reviewed');self.assertTrue(t['edit']['fast']);self.assertEqual(t['camera'],parent['camera']);self.assertEqual(t['edit']['parent_task'],parent['id'])
        dest=self.ws.path(t['guide']).parent
        for name in ('render.png','depth.png','reference-1.png'):self.assertEqual((source/name).read_bytes(),(dest/name).read_bytes())
        self.assertEqual(plans.digest(t['plan']),t['plan_sha256']);
        with Image.open(dest/'edit-mask.png') as im:self.assertEqual(im.size,(32,24))
        self.assertIn('Change only inside the white areas',t['plan']['prompt']);self.assertLessEqual(len(t['plan']['images']),5)
        again=self.client.post(self.url+'/'+parent['id']+'/quick-edit',headers=self.headers,json=request).json();self.assertEqual(again['id'],t['id'])
        duplicate=self.client.post(self.url+'/'+t['id']+'/quick-edit',headers=self.headers,json=dict(index=0,variant=True,request_id='test-variant-000001',submit=False)).json();self.assertEqual(duplicate['plan_sha256'],t['plan_sha256']);self.assertEqual(duplicate['plan'],t['plan'])
    def test_large_edit_and_bad_mask(self):
        parent=self.base();url=self.url+'/'+parent['id']+'/quick-edit'
        data=dict(index=0,request_id='test-request-000002',submit=False,locked=False,direction='Lighting',regions=[])
        response=self.client.post(url,headers=self.headers,json=data);self.assertEqual(response.status_code,201,response.text);self.assertEqual(response.json()['status'],'ready_for_review');self.assertIn('Adjust the whole frame',response.json()['plan']['prompt'])
        data.update(request_id='test-request-000003',locked=True,regions=[dict(mask=mask((16,16)),instruction='change')]);self.assertEqual(self.client.post(url,headers=self.headers,json=data).status_code,400)
    def test_manual_references_keep_region_roles_and_attachment_limit(self):
        parent=self.base()
        refs=[dict(reference_id='ref',purpose='style',region=1,note='Keep brushwork '+str(i)) for i in range(8)]
        response=self.client.post(self.url+'/'+parent['id']+'/quick-edit',headers=self.headers,json=dict(index=0,request_id='manual-refs-000001',submit=False,regions=[dict(mask=mask(),instruction='teal')],references=refs))
        self.assertEqual(response.status_code,201,response.text);t=response.json();self.assertLessEqual(len(t['plan']['images']),5)
        self.assertIn('edit region 1',t['plan']['prompt']);self.assertIn('Keep brushwork 7',t['plan']['prompt'])
        self.assertEqual(len(t['edit_references']),8)
        deletion=self.client.post(self.url+'/'+parent['id']+'/delete-version',headers=self.headers,json={'index':0});self.assertEqual(deletion.status_code,200);self.assertTrue(deletion.json()['results'][0]['deleted'])
        self.assertEqual(self.client.post(self.url+'/'+parent['id']+'/quick-edit',headers=self.headers,json=dict(index=0,request_id='deleted-base-00001',submit=False,regions=[dict(mask=mask(),instruction='teal')])).status_code,400)

    def test_reference_rules(self):
        refs=[dict(purpose=p,object_id=1,person='gate') for p in ['identity','expression','design-card','style','lighting','setting','established-look']]
        parent=dict(references=refs);regions=[dict(object_id=1,label='gate')]
        self.assertEqual([r['purpose'] for _,r in edit.select_references(parent,regions,'expression',True)],['identity','expression','design-card','style'])
        self.assertEqual([r['purpose'] for _,r in edit.select_references(parent,[], '',True)],['style'])
        self.assertEqual([r['purpose'] for _,r in edit.select_references(parent,regions,'restore',True,[2,3])],['identity','style','established-look'])
        self.assertFalse(edit.eligible([{}]*4,True,''));self.assertFalse(edit.eligible([{}],True,'x'*201))

class EditQueue(unittest.TestCase):
    tearDown=fixture.ViewImages.tearDown
    base=EditRoutes.base
    def setUp(self):
        import asyncio
        from spatial_harness.app.workbench import create_app
        from starlette.testclient import TestClient
        from pathlib import Path
        fixture.ViewImages.setUp(self);self.client.__exit__(None,None,None)
        class Bridge:
            execution_lock=asyncio.Lock()
            async def status(self):return {'connected':True}
            async def _rpc(self,*args):return {'imageGeneration':True}
            async def close(self):pass
        self.app=create_app(Path(self.tmp.name),allow_execution=True,codex_connection=Bridge());self.client=TestClient(self.app);self.client.__enter__();self.headers={'x-workbench-token':self.client.get('/api/bootstrap').json()['token']}
    def test_queue_is_serial_failure_and_cancel_preserve_later_work(self):
        import asyncio,time
        parent=self.base();called=[];active=0;maximum=0
        async def run(bridge,folder,task,progress):
            nonlocal active,maximum
            called.append(task['id']);active+=1;maximum=max(maximum,active);progress('running','test')
            try:
                await asyncio.sleep(.2)
                if len(called)==1:raise ValueError('deliberate failure')
                return dict(raw=base64.b64decode(fixture.image().split(',')[1]),size=(32,24),thread_id='t',turn_id='u',model='test',usage={})
            finally:active-=1
        with patch('spatial_harness.agent.view_image_runtime.run',run):
            jobs=[]
            for i in range(3):
                response=self.client.post(self.url+'/'+parent['id']+'/quick-edit',headers=self.headers,json=dict(index=0,request_id='queue-request-00000'+str(i),regions=[dict(mask=mask(),instruction='teal')]))
                self.assertEqual(response.status_code,202,response.text);jobs.append(response.json()['id'])
            cancelled=self.client.post(self.url+'/'+jobs[1]+'/cancel',headers=self.headers).json();self.assertEqual(cancelled['status'],'cancelled')
            for _ in range(150):
                alljobs={j['id']:j for j in self.client.get(self.url,headers=self.headers).json()['jobs']}
                if alljobs[jobs[-1]]['status'] not in ('queued','running'):break
                time.sleep(.02)
            self.assertEqual(maximum,1);self.assertEqual(called,[jobs[0],jobs[2]])
            self.assertEqual(alljobs[jobs[0]]['status'],'failed');self.assertEqual(alljobs[jobs[2]]['status'],'candidate_available')
            self.assertGreater(alljobs[jobs[2]]['results'][0]['timing']['queue_seconds'],.05)
