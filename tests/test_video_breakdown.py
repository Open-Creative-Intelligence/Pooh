import asyncio
import os
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import patch

from PIL import Image, ImageDraw
from starlette.testclient import TestClient

from spatial_harness.app.video_breakdown import agent_settings, apply_review, empty_glb, mark_interrupted, modify, new_batches, undo_review
from spatial_harness.app.workbench import create_app
from spatial_harness.reconstruction import video_breakdown as breakdown
from spatial_harness.reconstruction.video_frames import command


async def fixture(folder, long=False):
    """Original synthetic locations: courtyard, kitchen and station."""
    fps = 12
    colors = [(240, 66, 42), (37, 101, 242), (33, 205, 62)]
    group = [0]*8 + [1]*8 + [2]*8
    hold = 900 if long else 12
    for i, loc in enumerate(group):
        color = colors[loc]
        base = (.43 if i >= 4 and loc == 0 else 1)
        flip = i % 2
        shade = tuple(round(c*base*(.65 if flip else 1)) for c in color)
        highlight = tuple(round(min(255,c+55)*base) for c in color)
        im=Image.new('RGB',(320,192),shade)
        draw=ImageDraw.Draw(im)
        if loc==0:
            draw.rectangle((35,55,290,146),fill=highlight)
            draw.polygon([(27,55),(160,12),(297,55)],fill=highlight)
            draw.rectangle((125,87,174,146),fill=shade)
        elif loc==1:
            for k in range(3):
                draw.rectangle((18+102*k,31,96+102*k,128),fill=highlight)
            draw.rectangle((0,144,319,166),fill=highlight)
        else:
            draw.ellipse((60,14,276,147),fill=highlight)
            draw.rectangle((0,160,319,170),fill=highlight)
        if flip:
            draw.rectangle((130,62,180,120),fill=tuple(round(c*.35) for c in shade))
        im.save(folder/f'{i:03}.png')
    args=[*breakdown.ffmpeg(),'-v','error','-framerate',str(fps/hold),'-i',str(folder/'%03d.png'),
          '-r',str(fps),'-c:v','libx264','-preset','ultrafast','-threads','1','-g','12','-pix_fmt','yuv420p',
          '-y',str(folder/'fixture.mp4')]
    await command(args,timeout=180)
    return folder/'fixture.mp4'


class Breakdown(unittest.TestCase):
    def test_real_cuts_grouping_and_clips(self):
        self.assertEqual(breakdown.settings({})['threshold'], .20)
        async def check(root):
            source=await fixture(root)
            doc=await breakdown.inspect(source,root/'thumbs',breakdown.settings({'threshold':.15}))
            self.assertLessEqual(abs(doc['duration']-24),2/doc['fps'])
            self.assertTrue(doc['recommended'])
            for cut in [8,16]:
                self.assertLessEqual(min(abs(s['start']-cut) for s in doc['shots']),2/doc['fps'])
            self.assertEqual(doc['locations'],3)
            self.assertTrue(any(abs(s['start']-4)<2/doc['fps'] and s['jump']=='possible' for s in doc['shots']))
            spans,ids=breakdown.ranges(doc,start=8.25,end=11.75)
            self.assertTrue(ids)
            target=root/'clip.mp4'
            await breakdown.extract(source,target,spans,doc['fps'])
            duration,_=await breakdown.metadata(target)
            self.assertAlmostEqual(duration,3.5,delta=2/doc['fps'])
            short=await breakdown.inspect(target,root/'short',breakdown.DEFAULTS)
            self.assertFalse(short['recommended'])
        with tempfile.TemporaryDirectory() as tmp:
            asyncio.run(check(Path(tmp)))

    def test_group_split_merge_and_time_boundary(self):
        doc=dict(duration=4,shots=[
            dict(id=i+1,start=i,end=i+1,group='l1',jump='possible' if i==2 else '')
            for i in range(4)])
        modify(doc,dict(action='split',shot=3))
        right=doc['shots'][2]['group']
        modify(doc,dict(action='merge',**{'from':right,'to':'l1'}))
        self.assertEqual([s['group'] for s in doc['shots']],['l1']*4)
        self.assertEqual(breakdown.ranges(doc,[1,2,3,4]),([[0,2]],[1,2]))
        modify(doc,dict(action='jump',shot=3,jump='ignored'))
        self.assertEqual(breakdown.ranges(doc,[1,3,4]),([[0,1],[2,4]],[1,3,4]))

    def test_batch_validation_and_manual_override_undo(self):
        doc=dict(shots=[dict(id=1,group='l1',jump=''),dict(id=2,group='l2',jump='',manual_group=True)])
        batch=new_batches(doc['shots'])[0]
        rows=[dict(id=i,group='l1',jump=i==2,description='shot') for i in (1,2)]
        with self.assertRaises(ValueError):apply_review(doc,batch,{'shots':rows[:1]})
        apply_review(doc,batch,{'shots':rows})
        self.assertEqual(doc['shots'][1]['group'],'l2')
        self.assertEqual(doc['shots'][1]['jump'],'possible')
        modify(doc,dict(action='jump',shot=2,jump='confirmed'))
        undo_review(doc,batch)
        self.assertEqual(doc['shots'][1]['jump'],'confirmed')
        self.assertNotIn('review',doc['shots'][0])

    def test_organizer_defaults_and_invalid_settings(self):
        self.assertEqual(agent_settings(), dict(model='gpt-6.2-astra', effort='medium', timeout_seconds=420))
        for bad in [[], {'model':'some model'}, {'model':123}, {'effort':'default'}, {'effort':[]}]:
            with self.assertRaises(ValueError):
                agent_settings(bad)
        self.assertEqual(agent_settings({'model':'gpt-test','effort':'high','timeout_seconds':1}),
                         dict(model='gpt-test',effort='high',timeout_seconds=720))
        batch=dict(state='running', attempts=[dict(agent_settings(), state='running')])
        mark_interrupted({'batches':[batch]})
        self.assertEqual(batch['state'],'failed')
        self.assertEqual(batch['attempts'][0]['state'],'interrupted')
        self.assertEqual(batch['attempts'][0]['model'],'gpt-6.2-astra')

    def test_agent_batches_pause_retry_and_persist(self):
        import json
        class Bridge:
            execution_lock=asyncio.Lock()
            async def close(self): pass
        async def fake_run(bridge,folder,req,callback,**kwargs):
            payload=json.loads(kwargs['text'])
            forwarded.extend(s['transition'] for s in payload['shots'] if 'transition' in s)
            calls.append(([s['id'] for s in payload['shots']],dict(
                model=kwargs['model'],effort=kwargs['effort'],timeout=kwargs['timeout'])))
            if calls[-1][0][0]==1 and len(calls)==1:
                await asyncio.sleep(.35)
            if calls[-1][0][0]==25 and len(calls)==2:raise ValueError('fixture failure')
            return {'model':kwargs['model'],'reply':json.dumps({'shots':[dict(id=s['id'],group='l1',jump=False,
                        description='fixture',name='Courtyard',size='wide',movement='unknown')
                        for s in payload['shots']]})}
        async def fake_sheet(path,folder,shot,fps):
            return folder/shot['thumb']
        calls=[]
        forwarded=[]
        with tempfile.TemporaryDirectory() as tmp, patch(
              'spatial_harness.app.video_breakdown.director_runtime.run',fake_run), patch(
              'spatial_harness.reconstruction.video_breakdown.motion_sheet',fake_sheet):
            app=create_app(Path(tmp),allow_execution=True,codex_connection=Bridge())
            with TestClient(app) as client:
                project=app.state.store.create('breakdown');pid=project['id']
                project['videos']=[dict(id='fixture',path='evidence/videos/fixture.mp4',name='test')]
                app.state.store.save(project)
                folder=app.state.store.ws(pid).path('evidence/video-breakdown/fixture')
                folder.mkdir(parents=True)
                shots=[dict(id=i+1,start=i,end=i+1,group='l1',jump='',thumb='x.jpg') for i in range(26)]
                transition=dict(kind='cross_dissolve',start=.7,end=1.3,boundary=1.)
                shots[1].update(transition=transition,transition_hint='possible_scene_or_time_change')
                (folder/'breakdown.json').write_text(json.dumps(dict(shots=shots,batches=new_batches(shots),paused=True,fps=12)))
                base=f'/api/projects/{pid}/videos/fixture'
                token=client.get('/api/bootstrap').json()['token']
                def post(action,**kw):
                    result=client.post(base+'/breakdown',headers={'x-workbench-token':token},json=dict(action=action,**kw))
                    self.assertEqual(result.status_code,200,result.text)
                    return result.json()
                def states(expected):
                    until=time.monotonic()+4
                    while time.monotonic()<until:
                        current=[b['state'] for b in client.get(base+'/inspection',headers={'x-workbench-token':token}).json()['batches']]
                        if current==expected:return
                        time.sleep(.03)
                    self.fail(current)
                opened=post('open',agent=True)
                self.assertEqual(opened['agent'],agent_settings())
                states(['running','pending'])
                post('pause');states(['done','pending'])
                updated=post('agent-settings',agent_settings={'model':'gpt-test','effort':'high'})
                self.assertEqual(updated['agent'],agent_settings({'model':'gpt-test','effort':'high'}))
                post('resume');states(['done','failed'])
                post('retry',batch=1);states(['done','done'])
                saved=post('undo',batch=1);states(['done','undone'])
                self.assertEqual([len(ids) for ids,_ in calls],[24,2,2])
                self.assertEqual(forwarded,[transition])
                self.assertEqual([config for _,config in calls],[
                    dict(model='gpt-6.2-astra',effort='medium',timeout=420),
                    dict(model='gpt-test',effort='high',timeout=720),
                    dict(model='gpt-test',effort='high',timeout=720)])
                first, retried = saved['batches']
                self.assertEqual(first['attempts'][0]['actual_model'],'gpt-6.2-astra')
                self.assertEqual(first['attempts'][0]['effort'],'medium')
                self.assertIn('model_seconds',first['attempts'][0])
                self.assertEqual([a['state'] for a in retried['attempts']],['failed','done'])
                self.assertEqual([a['effort'] for a in retried['attempts']],['high','high'])


if __name__=='__main__':
    unittest.main()
