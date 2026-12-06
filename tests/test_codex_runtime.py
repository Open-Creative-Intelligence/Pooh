import asyncio
import base64
import json
from pathlib import Path
import sys
import tempfile
import threading
import time
import unittest
from unittest.mock import Mock, patch

from starlette.testclient import TestClient
from spatial_harness.agent.codex_connection import CodexConnection, CodexConnectionError
from spatial_harness.agent.codex_runtime import run, usage_report
from spatial_harness.app.workbench import create_app
from spatial_harness.core import Workspace


SERVER = r'''
import json,sys
from pathlib import Path
mode=sys.argv[1]; root=None; turns=0
def send(v):print(json.dumps(v),flush=True)
def note(method,**params):send({'method':method,'params':params})
for line in sys.stdin:
 r=json.loads(line)
 if 'method' not in r:continue
 m=r['method'];p=r.get('params') or {};v={}
 if m=='account/read':v={'account':{'type':'chatgpt'} if mode!='disconnected' else None}
 if m=='thread/start':
  root=Path(p['cwd']);assert p['sandbox']=='read-only';assert p['config']['features']['shell_tool']==False
  assert p['config']['mcp_servers']['spatial']['required'];assert '--codex-local' in p['config']['mcp_servers']['spatial']['args']
  assert 'API_KEY' not in json.dumps(p)
  v={'thread':{'id':'thread-A'},'model':('other-model' if mode=='mismatch' else p.get('model','test-model'))}
 if m=='turn/start':
  if mode=='effort':
   assert p['effort']=='medium'
   (root/'logs/effort-received.json').write_text(json.dumps({'effort':p['effort']}))
  turns+=1; tid='turn-%d'%turns
  if turns==1:
   if mode=='track-review':
    (root/'logs/first-turn-inputs.json').write_text(json.dumps(p['input']))
   assert p['input'][1]['type']=='skill' and p['input'][1]['name']=='pooh-world'
   assert Path(p['input'][1]['path']).is_file()
   assert '$pooh-world' in p['input'][0]['text']
  elif mode=='budget':
   assert '时间到了' in p['input'][0]['text']
  elif mode=='saves':
   assert '不要再运行 Blender' in p['input'][0]['text']
   (root/'logs/handoff.txt').write_text(p['input'][0]['text'])
  else:
   assert 'sculpt check failed' in p['input'][0]['text'] and 'Palm' in p['input'][0]['text']
  if mode.startswith('sculpt'):
   # sculpt-lazy keeps making token strokes; sculpt-fix sculpts properly when sent back
   total=0.0004 if mode=='sculpt-lazy' or turns==1 else 0.006
   with open(root/'work/sculpt-log.jsonl','a') as f:f.write(json.dumps({'object':'Palm','brush':'Draw','max_displacement':total,'total_max_displacement':total,'size':0.13})+'\n')
   with open(root/'work/sculpt-log.jsonl','a') as f:f.write(json.dumps({'object':'Closed_scabbard','skipped':True,'reason':'painted by accident'})+'\n')
  if mode=='crash':sys.exit(2)
  if mode not in ('hang','failed','noedit') and not (mode=='budget' and turns==1):
   (root/'work/last-execution.json').write_text('{"ok":true,"changes":{"moved":["Cube"]}}')
   (root/'work/scene.glb').write_bytes(b'glTF-new-candidate')
  note('item/agentMessage/delta',threadId='unrelated',turnId=tid,itemId='m',delta='wrong thread')
  note('item/agentMessage/delta',threadId='thread-A',turnId=tid,itemId='m',delta='已检查截图。')
  for method in ('item/started','item/completed'):
   item={'id':'tool-1','type':'mcpToolCall','tool':'run_blender','arguments':{'secret':'not-for-event-log'}}
   if method=='item/completed' and mode.startswith('tool-error'):
    msg='Unknown frame '+('x'*600)
    if mode=='tool-error-native':
     item.update(status='failed',error={'message':msg})
    else:
     with (root/'logs/events.jsonl').open('a') as f:
      f.write(json.dumps({'event':'tool_error','tool':'run_blender','error':msg[:500]})+'\n')
     if mode=='tool-error-lost':continue
     item.update(status='completed',result={'content':[{'type':'text','text':json.dumps({'ok':False,'error':msg[:500]})}]})
   note(method,threadId='thread-A',turnId=tid,item=item)
  for count in (10,20):
   note('thread/tokenUsage/updated',threadId='thread-A',turnId=tid,tokenUsage={'total':{'inputTokens':count,'cachedInputTokens':4,'outputTokens':6,'reasoningOutputTokens':2}})
  if mode not in ('hang','saved-hang') and not (mode in ('budget','saves') and turns==1):
   note('turn/completed',threadId='thread-A',turn={'id':tid,'status':'failed' if mode=='failed' else 'completed'})
  # Events intentionally arrive before the RPC reply.
  v={'turn':{'id':tid}}
 if m=='turn/interrupt':
  (root/'logs/interrupted.txt').write_text('yes')
  if mode in ('budget','saves'):note('turn/completed',threadId='thread-A',turn={'id':p['turnId'],'status':'interrupted'})
 if 'id' in r:send({'id':r['id'],'result':v})
'''


class RuntimeTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.script = self.root / 'fake_server.py'; self.script.write_text(SERVER)
        self.ws = Workspace(self.root / 'candidate')
        self.ws.path('evidence/brief.json').write_text('{}')
        self.ws.path('work/scene.glb').write_bytes(b'glTF-original')
        self.events = []
        # Independent test skill: no dependency on the developer's installed skill.
        self.skill = self.root / 'skill'; (self.skill/'references/repair').mkdir(parents=True)
        (self.skill/'SKILL.md').write_text('---\nname: pooh-world\ndescription: test\n---\nTest skill')
        (self.skill/'references/repair/editing.md').write_text('Keep current objects and timestamps.')
        self.env = patch.dict('os.environ', {'POOH_SKILL_DIR':str(self.skill)})
        self.env.start()
        self.bridges=[]

    def bridge(self, mode='ok'):
        b=CodexConnection(directory=self.root/'auth',command=[sys.executable,str(self.script),mode],timeout=2)
        self.bridges.append(b);return b

    async def asyncTearDown(self):
        for b in self.bridges: await b.close()
        self.env.stop(); self.temp.cleanup()

    async def test_web_4d_turn_attaches_review_for_the_selected_video(self):
        page = self.ws.path('work/tracks.jpg')
        page.write_bytes(b'test page')
        self.ws.path('evidence/feedback.json').write_text(json.dumps({
            'camera':{'track_review_video_id':'selected'}, 'videos':[{'id':'selected'}]}))
        review = {'status':'ready', 'pages':['work/tracks.jpg'], 'report':'work/frames.json'}
        with patch('spatial_harness.reconstruction.video_track_review.prepare', return_value=review) as prepare_review:
            result = await run(self.bridge('track-review'), self.ws, '4D video', 4)
        self.assertTrue(result['ok'], result)
        prepare_review.assert_called_once_with(self.ws, 'selected', [{'id':'selected'}])
        inputs = json.loads(self.ws.path('logs/first-turn-inputs.json').read_text())
        self.assertIn({'type':'localImage', 'path':str(page)}, inputs)
        self.assertTrue(any('work/frames.json' in item.get('text','') for item in inputs))

    async def test_real_transport_events_skill_success_usage_and_cleanup(self):
        b=self.bridge()
        with patch('spatial_harness.models.providers.credential',side_effect=AssertionError('must not use API key')):
            result=await run(b,self.ws,'Modify selected Cube at 1.5s; read evidence/feedback.json',3,self.events.append)
        self.assertTrue(result['ok'],result)
        self.assertEqual(result['model'],'test-model')
        self.assertEqual(result['tool_calls'],1)
        self.assertNotIn('wrong thread',result['output'])
        self.assertNotIn('not-for-event-log',json.dumps(self.events))
        u=json.loads(self.ws.path('logs/usage.json').read_text())
        self.assertEqual((u['input_tokens'],u['output_tokens'],u['text_output_tokens']),(20,6,4))
        self.assertIsNone(u['estimated_cost_usd']);self.assertIsNone(u['call_count'])
        record=json.loads(self.ws.path('logs/codex-run-record.json').read_text())
        self.assertIn('SKILL.md',record['skill_files']);self.assertEqual(record['quality_status'],'unverified')
        self.assertIsNone(b.process);self.assertFalse(b.execution_lock.locked())

    async def test_mcp_receives_the_workbench_pose_configuration_and_existing_actor_instructions(self):
        from spatial_harness.agent.codex_runtime import prepare
        with patch.dict('os.environ', {'POOH_GPU_CONFIG':'/deployment/gpu.json'}):
            params, _, _ = prepare(self.ws)
        self.assertEqual(params['config']['mcp_servers']['spatial']['env']['POOH_GPU_CONFIG'], '/deployment/gpu.json')
        rules = params['developerInstructions']
        self.assertIn('Apply follow() to existing keyed people', rules)
        self.assertIn('3D data and missing or zero follow records', rules)

    def sculpt_request(self):
        self.ws.path('evidence/feedback.json').write_text(json.dumps({'request':'重新雕刻手部','mark':{'objects':[
            {'blender_name':'Palm','type':'mesh'},{'blender_name':'Closed_scabbard','type':'mesh'}]}},ensure_ascii=False))

    async def test_tool_error_reaches_job_events_once_even_if_completion_was_lost(self):
        for mode in ('tool-error-native', 'tool-error-result', 'tool-error-lost'):
            events = []
            await run(self.bridge(mode), self.ws, 'edit', 4, events.append)
            self.assertEqual([e['stage'] for e in events if e['stage'].startswith('tool_')],
                             ['tool_start','tool_error'], mode)
            error = next(e for e in events if e['stage']=='tool_error')
            self.assertEqual(error['tool'], 'run_blender')
            self.assertEqual(error['error'], ('Unknown frame '+'x'*600)[:500])
            self.assertLessEqual(len(error['message']), 500)
            self.assertNotIn('not-for-event-log', json.dumps(events))

    async def test_sculpt_request_sends_codex_back_until_objects_change(self):
        self.sculpt_request()
        result=await run(self.bridge('sculpt-fix'),self.ws,'edit',5,self.events.append)
        self.assertTrue(result['ok'],result)
        self.assertTrue(result['sculpt_check']['passed'])
        self.assertEqual([e['stage'] for e in self.events].count('sculpt_check'),1)
        rows={r['object']:r['status'] for r in result['sculpt_check']['objects']}
        self.assertEqual(rows,{'Palm':'ok','Closed_scabbard':'skipped'})

    async def test_token_sculpt_strokes_fail_after_retries(self):
        self.sculpt_request()
        result=await run(self.bridge('sculpt-lazy'),self.ws,'edit',5,self.events.append)
        self.assertFalse(result['ok'])
        self.assertIn('Palm 只改变了 0.4 mm',result['error'])
        self.assertEqual([e['stage'] for e in self.events].count('sculpt_check'),2)
        self.assertFalse(json.loads(self.ws.path('logs/sculpt-check.json').read_text())['passed'])

    async def test_non_sculpt_request_is_not_checked(self):
        for request in ('把椅子挪到窗边', '细化运镜和走位', '精修演员动作', '刻画角色的动作节奏',
                        'Refine the camera and blocking', 'Move the sculpted prop to the window',
                        '细化模型的轮廓', '把雕塑挪到窗边',
                        '不要雕刻，只改运镜', "Refine the pose, don't sculpt"):
            with self.subTest(request=request):
                self.ws.path('work/scene.glb').write_bytes(b'glTF-original')
                self.ws.path('work/last-execution.json').unlink(missing_ok=True)
                self.ws.path('evidence/feedback.json').write_text(json.dumps({
                    'request': request, 'mark': {'objects': [{'blender_name': 'Palm'}]}}, ensure_ascii=False))
                events = []
                result = await run(self.bridge(), self.ws, 'edit', 3, events.append)
                self.assertTrue(result['ok'], result)
                self.assertNotIn('sculpt_check', result)
                self.assertNotIn('sculpt_check', [e['stage'] for e in events])

    async def test_reasoning_effort_reaches_turn(self):
        result=await run(self.bridge('effort'),self.ws,'edit',3,model='chosen-model',effort='medium')
        self.assertTrue(result['ok'],result)
        self.assertEqual(json.loads(self.ws.path('logs/effort-received.json').read_text())['effort'],'medium')
        record=json.loads(self.ws.path('logs/codex-run-record.json').read_text())
        self.assertEqual(record['requested_reasoning_effort'],'medium')

    async def test_no_edit_or_failure_never_counts_as_success(self):
        for mode in ('noedit','failed','crash','disconnected'):
            with self.subTest(mode=mode):
                result=await run(self.bridge(mode),self.ws,'edit',2)
                self.assertFalse(result['ok'])
                if mode=='noedit':
                    # A completed turn that only talked back is a reply: never a successful edit, never an error.
                    self.assertTrue(result['answered']);self.assertIn('已检查截图',result['reply'])
                else:
                    self.assertTrue(result['error'])
        self.assertEqual(self.ws.path('work/scene.glb').read_bytes(),b'glTF-original')

    async def test_selected_model_overrides_default_and_is_recorded(self):
        with patch.dict('os.environ', {'POOH_CODEX_MODEL':'deployment-model'}):
            result=await run(self.bridge(),self.ws,'edit',3,model='chosen-model')
        self.assertTrue(result['ok'],result)
        self.assertEqual(result['model'],'chosen-model')
        config=json.loads(self.ws.path('logs/codex-runtime-config.json').read_text())
        self.assertEqual(config['model'],'chosen-model')
        record=json.loads(self.ws.path('logs/codex-run-record.json').read_text())
        self.assertEqual(record['requested_model'],'chosen-model')

    async def test_model_mismatch_stops_before_turn(self):
        result=await run(self.bridge('mismatch'),self.ws,'edit',3,model='chosen-model')
        self.assertFalse(result['ok'])
        self.assertIn('不一致',result['error'])
        self.assertFalse(self.ws.path('work/last-execution.json').exists())

    async def test_timeout_interrupts_turn_and_reaps_process(self):
        b=self.bridge('hang');result=await run(b,self.ws,'edit',.2)
        self.assertFalse(result['ok']);self.assertIn('超时',result['error'])
        self.assertTrue(self.ws.path('logs/interrupted.txt').is_file())
        self.assertIsNone(b.process)

    async def test_soft_budget_interrupts_then_the_same_thread_hands_in_its_best_version(self):
        events=[]
        result=await run(self.bridge('budget'),self.ws,'edit',10,events.append,budget=.3)
        self.assertTrue(result['ok'],result);self.assertEqual(result['budget_reached'],'time')
        self.assertTrue(self.ws.path('logs/interrupted.txt').is_file())
        self.assertEqual(result['thread_id'],'thread-A');self.assertEqual(result['turn_id'],'turn-2')
        self.assertTrue(any(e['stage']=='budget' for e in events))
        quick=await run(self.bridge('ok'),Workspace(self.root/'other'),'edit',10,budget=5)   # done within budget: untouched
        self.assertNotIn('budget_reached',quick)

    async def test_a_round_ends_after_its_saved_scenes_and_only_reports(self):
        events=[]
        self.ws.path('work/motion-observations').mkdir()
        self.ws.path('evidence/project-notes.md').write_text('保留岩点')
        result=await run(self.bridge('saves'),self.ws,'edit',10,events.append,budget=30,max_saves=1)
        self.assertTrue(result['ok'],result);self.assertEqual(result['budget_reached'],'saves')
        self.assertTrue(self.ws.path('logs/interrupted.txt').is_file());self.assertEqual(result['turn_id'],'turn-2')
        self.assertTrue(any(e['stage']=='budget' and '已保存 1 版' in e['message'] for e in events))
        handoff = self.ws.path('logs/handoff.txt').read_text()
        for field in ('pooh_follow_frames', 'pooh_follow_sources', 'pose_report_missing', '项目常驻说明'):
            self.assertIn(field, handoff)

    async def test_timeout_after_a_saved_scene_is_marked_cut_off(self):
        result=await run(self.bridge('saved-hang'),self.ws,'edit',1)
        self.assertFalse(result['ok']);self.assertTrue(result['cut_off'])
        result=await run(self.bridge('hang'),self.ws,'edit',.5)
        self.assertFalse(result['cut_off'])  # an older run's scene does not count

    async def test_cut_off_run_keeps_its_scene_only_when_blender_settles(self):
        from spatial_harness.tools import dispatch_tool
        async def executor(name,ws,task,timeout,on_event=None,engine=None):
            ws.path('work/scene.glb').write_bytes(b'glTF-partial')
            return {'ok':False,'error':'Codex 建模超时，原场景保留。','cut_off':True}
        checks={'artifact_check_passed':True}
        for settled,kept in (({'ok':True},b'glTF-partial'),({'ok':False},b'glTF-original')):
            self.ws.path('work/scene.glb').write_bytes(b'glTF-original')
            with patch('spatial_harness.blender.blender_session.request',return_value=settled),patch('spatial_harness.tools.validate_artifacts',return_value=checks):
                result=await dispatch_tool(self.ws,timeout=5,engine='codex',executor=executor)('codex','edit')
            self.assertEqual(result['ok'],settled['ok'],result)
            self.assertEqual(bool(result['cut_off']),settled['ok'])
            self.assertEqual(self.ws.path('work/scene.glb').read_bytes(),kept)

    async def test_cancel_and_account_mutation_while_running(self):
        b=self.bridge('hang');task=asyncio.create_task(run(b,self.ws,'edit',10,self.events.append))
        for _ in range(100):
            if any(e['stage']=='usage' for e in self.events): break
            await asyncio.sleep(.01)
        with self.assertRaisesRegex(Exception,'正在修改场景'): await b.logout()
        with self.assertRaisesRegex(ValueError,'已有任务'): await run(b,self.ws,'second',1)
        task.cancel()
        with self.assertRaises(asyncio.CancelledError): await task
        self.assertTrue(self.ws.path('logs/interrupted.txt').is_file())
        self.assertFalse(b.execution_lock.locked());self.assertIsNone(b.process)

    def test_unknown_usage_is_not_zero_or_api_bill(self):
        report=usage_report()
        self.assertIsNone(report['input_tokens']);self.assertFalse(report['usage_complete'])
        self.assertIsNone(report['estimated_cost_usd'])


class Account:
    connected=True
    def require_idle(self): pass
    async def status(self):return {'connected':self.connected,'execution_ready':self.connected}
    async def close(self):pass
    async def validate_model(self,model):
        if model and model!='chosen-model':raise CodexConnectionError('所选模型当前不在可用列表')


class CodexWorkbenchTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.account=Account();self.rounds=[]
        self.runner_gate = None
        async def runner(ws,context,backend,orchestrator,event):
            if self.runner_gate is not None:
                await asyncio.to_thread(self.runner_gate.wait, 5)
            self.rounds.append((context,ws.path('work/scene.glb').read_bytes()))
            if '继续纠正' in context:   # the next round starts from the candidate and says so
                ws.path('work/scene.glb').write_bytes(b'glTF-corrected');ws.path('work/scene.blend').write_bytes(b'BLENDER-corrected')
                event({'stage':'editing','message':'corrected'});return 'Corrected the cube position'
            self.assertEqual(backend,'codex')
            feedback=json.loads(ws.path('evidence/feedback.json').read_text())
            self.assertEqual(feedback['camera']['animation']['time'],1.5)
            self.assertEqual(feedback['mark']['objects'][0]['name'],'Cube')
            self.assertEqual(ws.path('evidence/marked.png').read_bytes(),b'\x89PNG\r\n\x1a\nfixture')
            for ext,raw in [('blend',b'BLENDER-new-candidate'),('glb',b'glTF-new-candidate'),('png',b'\x89PNG\r\n\x1a\nfixture')]:
                ws.path('work/scene.'+ext).write_bytes(raw)
            event({'stage':'editing','message':'Codex test edit'})
            return 'Test runner; not a model quality claim'
        self.app=create_app(Path(self.temp.name),allow_execution=True,runner=runner,codex_connection=self.account,
                            diagnosis_runner=lambda *a: (_ for _ in ()).throw(AssertionError('no API diagnosis')))
        self.client=TestClient(self.app).__enter__()
        self.headers={'x-workbench-token':self.client.get('/api/bootstrap').json()['token']}
        self.project=self.client.post('/api/projects',content=b'glTF-original',headers={**self.headers,'x-filename':'scene.glb'}).json()
        self.base='/api/projects/'+self.project['id']
        data={'instruction':'Move Cube at 1.5 seconds','version':self.project['version'],'layer':'model',
              'mark':{'mode':'pick','objects':[{'id':'cube','name':'Cube'}]},'camera':{'animation':{'time':1.5}},
              'screenshot':'data:image/png;base64,'+base64.b64encode(b'\x89PNG\r\n\x1a\nfixture').decode()}
        self.feedback=self.client.post(self.base+'/feedback',json=data,headers=self.headers).json()

    def tearDown(self):
        self.client.__exit__(None,None,None);self.temp.cleanup()

    def submit(self,**extra):
        with patch('spatial_harness.agent.codex_runtime.skill_root',return_value=Path(self.temp.name)):
            return self.client.post(self.base+'/jobs',headers=self.headers,json={
                'feedback_id':self.feedback['id'],'engine':'codex','backend':'codex',**extra})

    def test_feedback_to_candidate_accept_restore_without_api(self):
        with patch('spatial_harness.app.workbench.credential',side_effect=AssertionError('no API credential')):
            response=self.submit();self.assertEqual(response.status_code,202,response.text)
            for _ in range(100):
                job=self.client.get(self.base).json()['jobs'][0]
                if job['status'] not in ('queued','running'):break
                time.sleep(.01)
        self.assertEqual(job['status'],'review',job)
        ws=self.app.state.store.ws(self.project['id'])
        self.assertEqual(ws.path('work/scene.glb').read_bytes(),b'glTF-original')
        accepted=self.client.post(self.base+'/jobs/'+job['id'],headers=self.headers,json={'action':'accept'})
        self.assertEqual(accepted.status_code,200,accepted.text)
        self.assertEqual(ws.path('work/scene.glb').read_bytes(),b'glTF-new-candidate')
        self.assertEqual(self.client.post(self.base+'/restore',headers=self.headers,json={'version':self.project['version']}).status_code,200)
        self.assertEqual(ws.path('work/scene.glb').read_bytes(),b'glTF-original')

    def wait(self,jid):
        for _ in range(200):
            job=next(j for j in self.client.get(self.base).json()['jobs'] if j['id']==jid)
            if job['status'] not in ('queued','running'):return job
            time.sleep(.01)
        return job

    def test_project_notes_are_frozen_for_each_new_and_continued_round(self):
        root = self.app.state.store.ws(self.project['id']).root
        notes_url = self.base + '/notes'
        title = '项目常驻说明（用户写的，适用于本项目所有轮次）'
        parent = None
        first_file = None
        for action, content in [(None, '主角穿蓝衣'), ('correct', '保留攀岩墙'), ('refine', '')]:
            saved = self.client.put(notes_url, headers=self.headers, json={'content':content}).json()
            self.runner_gate = threading.Event()
            response = (self.submit() if parent is None else self.client.post(
                self.base+'/jobs/'+parent, headers=self.headers, json={'action':action}))
            self.assertEqual(response.status_code, 202, response.text)
            parent = response.json()['id']
            # Editing notes after submission cannot affect this job, even before its runner reads them.
            try:
                self.assertIn(self.client.get(self.base).json()['jobs'][0]['status'], ('queued', 'running'))
                update = self.client.put(notes_url, headers=self.headers, json={'content':'下一轮的草稿'})
                self.assertEqual(update.status_code, 200, update.text)
            finally:
                self.runner_gate.set()
            self.wait(parent)
            jobdir = root/'jobs'/parent
            actual = self.rounds[-1][0]
            record = json.loads((jobdir/'job.json').read_bytes())
            self.assertEqual(record['project_notes_sha256'], saved['sha256'])
            self.assertEqual(record['resume_context'].count(title), int(bool(content)))
            self.assertEqual(actual.count(title), int(bool(content)))
            self.assertNotIn('下一轮的草稿', actual)
            path = jobdir/'branch/evidence/project-notes.md'
            if content:
                self.assertIn(content, actual)
                self.assertIn('evidence/project-notes.md', actual)
                self.assertEqual(path.read_bytes(), content.encode())
                if first_file is None:
                    first_file = path
            else:
                self.assertFalse(path.exists())
                self.assertNotIn('evidence/project-notes.md', actual)
            if action:
                self.assertNotIn('主角穿蓝衣', actual)
        self.assertEqual(first_file.read_text(), '主角穿蓝衣')

    def test_empty_project_has_no_notes_in_new_request(self):
        job = self.wait(self.submit().json()['id'])
        self.assertNotIn('项目常驻说明', self.rounds[0][0])
        root = self.app.state.store.ws(self.project['id']).root
        self.assertFalse((root/'jobs'/job['id']/'branch/evidence/project-notes.md').exists())

    def test_a_candidate_can_be_corrected_in_another_round_then_accepted(self):
        first=self.wait(self.submit().json()['id']);self.assertEqual(first['status'],'review',first)
        nxt=self.client.post(self.base+'/jobs/'+first['id'],headers=self.headers,json={'action':'correct','note':'cube is too far left'})
        self.assertEqual(nxt.status_code,202,nxt.text);second=self.wait(nxt.json()['id'])
        self.assertEqual(second['status'],'review',second);self.assertEqual(second['continues'],first['id'])
        context,start=self.rounds[-1]
        self.assertEqual(start,b'glTF-new-candidate')   # from the candidate, not from the accepted version
        self.assertIn('继续纠正',context);self.assertIn('cube is too far left',context);self.assertIn('Move Cube at 1.5 seconds',context)
        old=next(j for j in self.client.get(self.base).json()['jobs'] if j['id']==first['id'])
        self.assertEqual(old['status'],'continued')
        self.assertEqual(self.client.post(self.base+'/jobs/'+first['id'],headers=self.headers,json={'action':'accept'}).status_code,400)
        self.assertEqual(self.client.post(self.base+'/jobs/'+second['id'],headers=self.headers,json={'action':'accept'}).status_code,200)
        self.assertEqual(self.app.state.store.ws(self.project['id']).path('work/scene.glb').read_bytes(),b'glTF-corrected')
        bad=self.client.post(self.base+'/jobs/'+second['id'],headers=self.headers,json={'action':'refine'})
        self.assertEqual(bad.status_code,400)   # only a candidate under review can go on

    def test_disconnected_or_wrong_engine_does_not_create_job(self):
        self.account.connected=False
        self.assertEqual(self.submit().status_code,400)
        self.account.connected=True
        self.assertEqual(self.submit(backend='openai').status_code,400)
        self.assertEqual(self.submit(engine='opencode').status_code,400)
        self.assertEqual(self.submit(codex_model='missing').status_code,400)
        self.assertEqual(self.submit(engine='opencode',backend='openai',codex_model='chosen-model').status_code,400)
        self.assertEqual(self.client.get(self.base).json()['jobs'],[])

    def test_busy_continuations_leave_the_review_candidate_and_job_directory_intact(self):
        job = self.wait(self.submit().json()['id'])
        store = self.app.state.store
        directory = store.ws(self.project['id']).path('jobs')
        busy_connection = CodexConnection()
        self.client.portal.call(busy_connection.execution_lock.acquire)
        self.addCleanup(busy_connection.execution_lock.release)
        for action in ('correct', 'refine'):
            for busy in ('connection', 'other_project', 'same_project'):
                with self.subTest(action=action, busy=busy):
                    pid = self.project['id'] if busy == 'same_project' else 'another-project'
                    tasks = {} if busy == 'connection' else {(pid, 'running'): Mock(done=lambda: False)}
                    guard = busy_connection.require_idle if busy == 'connection' else None
                    with patch.dict(store.tasks, tasks), \
                            patch.object(self.account, 'require_idle', side_effect=guard):
                        response = self.client.post(self.base + '/jobs/' + job['id'], headers=self.headers,
                                                    json={'action': action})
                    self.assertEqual(response.status_code, 400)
                    self.assertIn('修改场景', response.json()['error'])
                    self.assertEqual([p.name for p in directory.iterdir()], [job['id']])
                    self.assertEqual(json.loads((directory / job['id'] / 'job.json').read_bytes())['status'], 'review')

    def test_model_selection_persisted_with_job(self):
        response=self.submit(codex_model='chosen-model')
        self.assertEqual(response.status_code,202,response.text)
        job=self.client.get(self.base).json()['jobs'][0]
        self.assertEqual(job['run_request']['codex_model'],'chosen-model')
