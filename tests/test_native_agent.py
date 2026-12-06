import tempfile,unittest,json
from pathlib import Path
from langchain_core.messages import AIMessage
from langchain_core.tools import StructuredTool
from spatial_harness.core import Workspace
from spatial_harness.agent.native_agent import loop

class FakeModel:
 def __init__(self,responses):self.responses=iter(responses);self.requests=[]
 def bind_tools(self,tools):return self
 async def ainvoke(self,messages,config):self.requests.append(messages);return next(self.responses)
class Kit:
 def __init__(self):self.images=[];self.edits=0;self.finished=False
 def state(self):return {'edits':self.edits}
 def finish_candidate(self, limitations:str)->dict:
  """Finish candidate."""
  self.finished=True;return {'ok':True}
 def fail(self)->dict:
  """Always fails."""
  return {'ok':False,'error':'same error'}
 def tools(self):return [StructuredTool.from_function(self.finish_candidate),StructuredTool.from_function(self.fail)]
def answer(name,i,args=None):return AIMessage(content='',tool_calls=[{'name':name,'args':args or {},'id':str(i)}])
class NativeTests(unittest.IsolatedAsyncioTestCase):
 async def test_finish_is_candidate_not_verified(self):
  with tempfile.TemporaryDirectory() as d:
   m=FakeModel([answer('finish_candidate',1,{'limitations':'unknown'}),AIMessage(content='candidate')]);r=await loop(Workspace(d),'task',m,Kit())
   self.assertTrue(r['ok']);self.assertFalse(r['quality_verified']);self.assertTrue(r['needs_manual_review'])
 async def test_repeated_failure_stops(self):
  with tempfile.TemporaryDirectory() as d:
   m=FakeModel([answer('fail',i) for i in range(4)])
   with self.assertRaisesRegex(ValueError,'Repeated'):await loop(Workspace(d),'task',m,Kit())
   self.assertEqual(len(m.requests),3)
 async def test_no_edit_not_success(self):
  with tempfile.TemporaryDirectory() as d:
   r=await loop(Workspace(d),'task',FakeModel([AIMessage(content='done')]*3),Kit())
   self.assertFalse(r['ok'])
 async def test_call_budget(self):
  with tempfile.TemporaryDirectory() as d:
   r=await loop(Workspace(d),'task',FakeModel([answer('fail',0)]),Kit(),max_calls=1)
   self.assertFalse(r['ok']);self.assertIn('budget',r['error'])
 async def test_tools_factory(self):
  from spatial_harness.agent.native_agent import NativeTools
  with tempfile.TemporaryDirectory() as d:
   k=NativeTools(Workspace(d));self.assertEqual(len(k.tools()),5)
   self.assertFalse(k.finish_candidate('no edit')['ok'])
   with self.assertRaises(ValueError):await k.read_context([],['missing'])
 async def test_rolling_context_keeps_complete_pairs(self):
  with tempfile.TemporaryDirectory() as d:
   k=Kit();k.tools=lambda:[StructuredTool.from_function(k.finish_candidate)]
   m=FakeModel([answer('finish_candidate',i,{'limitations':'unknown'}) for i in range(7)])
   await loop(Workspace(d),'task',m,k,max_calls=7)
   last=m.requests[-1];self.assertLessEqual(len(last),9)
   ids=[x.tool_calls[0]['id'] for x in last if isinstance(x,AIMessage)]
   from langchain_core.messages import ToolMessage
   self.assertEqual(ids,[x.tool_call_id for x in last if isinstance(x,ToolMessage)])
 async def test_failed_edit_restores_previous_work(self):
  from spatial_harness.agent.native_agent import NativeTools
  from unittest.mock import AsyncMock
  with tempfile.TemporaryDirectory() as d:
   w=Workspace(d);w.path('work/keep.txt').write_text('original');k=NativeTools(w)
   async def failure(*args,**kwargs):
    w.path('work/keep.txt').write_text('corrupted');return {'ok':False,'error':'bad geometry'}
   k.session=failure
   r=await k.apply_edit('x=1',[])
   self.assertFalse(r['ok']);self.assertTrue(r['rolled_back']);self.assertEqual(w.path('work/keep.txt').read_text(),'original')
 async def test_render_must_be_delivered_before_finish(self):
  from spatial_harness.agent.native_agent import NativeTools
  with tempfile.TemporaryDirectory() as d:
   k=NativeTools(Workspace(d));k.images=[('Actual generated render',Path(d)/'render.png')]
   self.assertIn('Inspect',k.finish_candidate('unknown')['error'])
