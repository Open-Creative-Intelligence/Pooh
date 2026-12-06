import asyncio
import base64
import hashlib
import io
import json
from pathlib import Path
import tempfile
import unittest
from PIL import Image
from spatial_harness.agent.codex_connection import CodexConnectionError
from spatial_harness.agent.view_image_runtime import run, generation_inputs, image_result


def png():
    b=io.BytesIO();Image.new('RGB',(32,24),'green').save(b,format='PNG');return b.getvalue()


class Bridge:
    def __init__(self,root,mode='ok'):
        self.directory=root;self.mode=mode;self.execution_lock=asyncio.Lock();self.listener=None;self.calls=[];self.closed=False
    async def status(self):return {'connected':self.mode!='disconnected'}
    async def close(self):self.closed=True
    async def _rpc(self,method,p):
        self.calls.append((method,p))
        if method=='modelProvider/capabilities/read':return {'imageGeneration':self.mode!='unavailable'}
        if method=='thread/start':return {'thread':{'id':'thread'},'modelProvider':'openai','model':'account-default'}
        if method=='turn/start':
            def note(method,**data):self.listener(method,{'threadId':'thread','turnId':'turn',**data})
            # Wrong-thread/turn results must never be adopted.
            self.listener('item/completed',{'threadId':'foreign','turnId':'turn','item':{'id':'x','type':'imageGeneration','status':'completed','result':'bad'}})
            self.listener('item/completed',{'threadId':'thread','turnId':'foreign','item':{'id':'x','type':'imageGeneration','status':'completed','result':'bad'}})
            self.listener('item/completed',{'threadId':'thread','turnId':'turn','item':{'id':'m','type':'agentMessage','text':'/some/pretend.png'}})
            if self.mode=='hang':return {'turn':{'id':'turn'}}
            if self.mode!='noimage':
                note('item/started',item={'id':'img','type':'imageGeneration','status':'in_progress'})
                note('item/completed',item={'id':'img','type':'imageGeneration','status':'failed' if self.mode=='failed' else 'completed','result':base64.b64encode(png()).decode(),'revisedPrompt':'one photograph'})
            note('thread/tokenUsage/updated',tokenUsage={'total':{'inputTokens':20,'outputTokens':5}})
            note('turn/completed',turn={'id':'turn','status':'completed'})
            return {'turn':{'id':'turn'}}
        return {}


class NativeImages(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.root=Path(self.temp.name);self.files=[]
        for name,role,data in [('render.png','scene_rendered_render',png()),('normal.png','scene_rendered_normal',png()),('depth.png','scene_rendered_depth',png()),('ref.png','source_appearance_reference',png()),('prompt.txt','generation_instruction',b'Same room')]:
            (self.root/name).write_bytes(data);self.files.append({'path':name,'role':role,'sha256':hashlib.sha256(data).hexdigest()})
        from spatial_harness.agent.view_image_plan import canonical, digest, instruction
        plan={'mode':'new_view','images':[dict(self.files[i],purpose='composition' if i==0 else 'appearance') for i in (0,3)],
              'scene_info':'Camera at chest level.','review':{'en':'Same room','zh':'同一房间'},'changes':[]}
        plan['prompt']=instruction(plan)
        (self.root/'plan.json').write_bytes(canonical(plan))
        self.task={'plan':plan,'confirmed_plan_sha256':digest(plan)}
    def tearDown(self):self.temp.cleanup()
    async def test_native_image_event_success_inputs_usage_and_cleanup(self):
        bridge=Bridge(self.root);events=[]
        r=await run(bridge,self.root,self.task,lambda *a,**k:events.append(a),timeout=1)
        self.assertEqual(r['raw'],png());self.assertEqual(r['size'],(32,24));self.assertEqual(r['usage']['input_tokens'],20)
        self.assertIsNone(r['usage']['estimated_cost_usd']);self.assertEqual(r['usage']['billing_status'],'chatgpt_plan_not_api_billing')
        params=dict(bridge.calls)['thread/start'];self.assertEqual(params['sandbox'],'read-only');self.assertFalse(params['config']['features']['shell_tool']);self.assertFalse(params['config']['features']['multi_agent'])
        inputs=dict(bridge.calls)['turn/start']['input'];self.assertEqual([Path(i['path']).name for i in inputs[1:]],['render.png','ref.png'])
        self.assertIn('chest level',inputs[0]['text']);self.assertTrue(bridge.closed);self.assertIsNone(bridge.listener)
    async def test_missing_capability_login_or_no_image_never_succeeds(self):
        for mode in ['unavailable','disconnected','noimage','failed']:
            bridge=Bridge(self.root,mode)
            with self.assertRaises(CodexConnectionError):await run(bridge,self.root,self.task,lambda *a,**k:None,timeout=1)
            self.assertTrue(bridge.closed)
    async def test_cancel_and_timeout_interrupt_native_turn(self):
        bridge=Bridge(self.root,'hang')
        t=asyncio.create_task(run(bridge,self.root,self.task,lambda *a,**k:None,timeout=10))
        await asyncio.sleep(.02);t.cancel()
        with self.assertRaises(asyncio.CancelledError):await t
        self.assertIn('turn/interrupt',dict(bridge.calls));self.assertTrue(bridge.closed)
        bridge=Bridge(self.root,'hang')
        with self.assertRaisesRegex(CodexConnectionError,'超时'):await run(bridge,self.root,self.task,lambda *a,**k:None,timeout=.02)
        self.assertIn('turn/interrupt',dict(bridge.calls))
    def test_modified_input_and_foreign_output_rejected(self):
        (self.root/'ref.png').write_bytes(b'changed')
        with self.assertRaisesRegex(ValueError,'已变化'):generation_inputs(self.root,self.task)
        with self.assertRaisesRegex(ValueError,'允许范围'):image_result({'status':'completed','savedPath':'/tmp/foreign.png'},Bridge(self.root),self.root)
        with self.assertRaises(ValueError):image_result({'status':'completed','result':'not an image'},Bridge(self.root),self.root)
