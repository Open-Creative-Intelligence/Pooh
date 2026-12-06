import unittest
from test_workbench import WorkbenchTests
class VideoTests(unittest.TestCase):
    setUp=WorkbenchTests.setUp
    tearDown=WorkbenchTests.tearDown
    def test_video_upload_project_persistence_and_range(self):
        original=self.client.get(self.base).json()['project']
        raw=b'\x00\x00\x00\x18ftypmp42'+b'\x00'*40
        out=self.client.post(self.base+'/videos',content=raw,headers={**self.headers,'x-filename':'clip.mp4'})
        self.assertEqual(out.status_code,201,out.text)
        current=self.client.get(self.base).json()['project']
        self.assertEqual(current['model'],original['model']);self.assertEqual(current['version'],original['version'])
        self.assertEqual(current['videos'][0]['name'],'clip.mp4')
        asset=self.base+'/files/'+out.json()['path']
        self.assertEqual(self.client.get(asset).content,raw)
        partial=self.client.get(asset,headers={'Range':'bytes=0-11'})
        self.assertEqual(partial.status_code,206);self.assertEqual(partial.content,raw[:12])
    def test_bad_format_and_missing_token(self):
        self.assertEqual(self.client.post(self.base+'/videos',content=b'<html>',headers=self.headers).status_code,400)
        self.assertEqual(self.client.post(self.base+'/videos',content=b'<html>').status_code,403)

    def test_reference_frame_keeps_source_and_time_and_rejects_invalid_origin(self):
        from test_workbench import PNG
        raw=b'\x00\x00\x00\x18ftypmp42'+b'\x00'*40
        v=self.client.post(self.base+'/videos',content=raw,headers=self.headers).json()
        h={**self.headers,'x-video-id':v['id'],'x-video-time':'1.25'}
        ref=self.client.post(self.base+'/references',content=PNG,headers=h)
        self.assertEqual(ref.status_code,201,ref.text)
        self.assertEqual(ref.json()['source_video'],{'id':v['id'],'path':v['path'],'time_seconds':1.25})
        for invalid in ['nan','inf','-1','bad']:
            r=self.client.post(self.base+'/references',content=PNG,headers={**h,'x-video-time':invalid})
            self.assertEqual(r.status_code,400,r.text)
        r=self.client.post(self.base+'/references',content=PNG,headers={**h,'x-video-id':'unknown'})
        self.assertEqual(r.status_code,400,r.text)
        refs=self.client.get(self.base).json()['project']['references']
        self.assertEqual(len(refs),1)

    def test_presented_frame_provenance_reaches_feedback_and_edit_context(self):
        from test_workbench import PNG
        import base64
        from spatial_harness.agent.edit_context import prepare_context
        raw=b'\x00\x00\x00\x18ftypmp42'+b'\x00'*40
        v=self.client.post(self.base+'/videos',content=raw,headers=self.headers).json()
        ref=self.client.post(self.base+'/references',content=PNG,headers={**self.headers,
              'x-video-id':v['id'],'x-video-time':'1.25','x-video-time-basis':'presented_frame_pts'}).json()
        project=self.client.get(self.base).json()['project']
        payload={'instruction':'按这处细节补上小物体','version':project['version'],'layer':'model',
                 'mark':{'mode':'none','objects':[],'reference_regions':[{'reference_id':ref['id'],'bbox':[.1,.2,.5,.6],
                   'placement':{'intent':'add','method':'screen_ray','scene_version':project['version'],
                   'screen':[.3,.5],'ray_origin':[1,2,3],'ray_direction':[0,0,-1],'scene_time_seconds':2.0}}]},
                 'camera':{},'screenshot':'data:image/png;base64,'+base64.b64encode(PNG).decode()}
        response=self.client.post(self.base+'/feedback',json=payload,headers=self.headers)
        self.assertEqual(response.status_code,201,response.text)
        saved=response.json();region=saved['mark']['reference_regions'][0]
        self.assertEqual(region['source_video']['timestamp_basis'],'presented_frame_pts')
        self.assertEqual(region['source_video']['time_seconds'],1.25)
        self.assertEqual(region['placement']['scene_time_seconds'],2.0)
        ws=self.app.state.store.ws(project['id'])
        context=prepare_context(ws,saved,project['version'])
        self.assertEqual(context['scope'],'selected');self.assertEqual(context['editable_objects'],[])
        self.assertEqual(context['references'][0]['path'],ref['path'])
