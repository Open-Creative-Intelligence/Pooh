import json
import tempfile
import unittest
from unittest.mock import AsyncMock
from langchain_core.messages import HumanMessage, ToolMessage
from langchain.agents.middleware.types import ModelRequest
from spatial_harness.core import Workspace
from spatial_harness.agent.reference_selection import ReferenceSelection
from spatial_harness.agent.vision import reference_blocks

class SelectionTests(unittest.IsolatedAsyncioTestCase):
    async def test_overview_then_on_demand_without_history_images(self):
        with tempfile.TemporaryDirectory() as root:
            ws=Workspace(root)
            refs=[]
            for n in range(26):
                path=f'evidence/{n}.jpg';ws.path(path).write_bytes(bytes([n]))
                refs.append({'id':str(n),'name':f'{n}.jpg','path':path})
            ws.path('evidence/feedback.json').write_text(json.dumps({'references':refs}))
            selector=ReferenceSelection(ws)
            original=HumanMessage(content=[{'type':'text','text':'task'},{'type':'image_url','image_url':{'url':'old'}}])
            request=ModelRequest(model=None,messages=[original,ToolMessage(content='done',tool_call_id='call1')])
            handler=AsyncMock(return_value='ok')
            def images(req):
                return [b for m in req.messages if isinstance(m.content,list) for b in m.content if isinstance(b,dict) and b.get('type')=='image_url']
            await selector.awrap_model_call(request,handler)
            sent=handler.call_args.args[0]
            self.assertEqual(len(images(sent)),26)
            self.assertTrue(all(b['image_url']['detail']=='low' for b in images(sent)))
            self.assertEqual(len(original.content),2)
            selector.select_reference_images(['25','4'],'chair detail')
            await selector.awrap_model_call(request,handler)
            self.assertEqual(len(images(handler.call_args.args[0])),2)
            self.assertEqual(handler.call_args.args[0].messages[1].tool_call_id,'call1')
            await selector.awrap_model_call(request,handler)
            self.assertEqual(len(images(handler.call_args.args[0])),0)
            self.assertEqual(len([b for b in reference_blocks(ws,selector.selected) if b['type']=='image_url']),2)
            with self.assertRaises(ValueError):selector.select_reference_images(['missing'],'bad')
            with self.assertRaises(ValueError):selector.select_reference_images(['1','2','3','4'],'too many')

    async def test_real_deep_agent_routes_tool_selection(self):
        from deepagents import create_deep_agent
        from langchain_core.language_models.chat_models import BaseChatModel
        from langchain_core.messages import AIMessage
        from langchain_core.outputs import ChatResult, ChatGeneration
        class FakeModel(BaseChatModel):
            seen: list = []
            @property
            def _llm_type(self): return 'reference-routing-test'
            def bind_tools(self, tools, **kwargs): return self
            def _generate(self, messages, stop=None, run_manager=None, **kwargs):
                self.seen.append(messages)
                response=AIMessage(content='',tool_calls=[{'id':'choose','name':'select_reference_images','args':{'reference_ids':['b'],'reason':'target'}}]) if len(self.seen)==1 else AIMessage(content='done')
                return ChatResult(generations=[ChatGeneration(message=response)])
        with tempfile.TemporaryDirectory() as root:
            ws=Workspace(root)
            ws.path('evidence/a.jpg').write_bytes(b'a');ws.path('evidence/b.jpg').write_bytes(b'b')
            ws.path('evidence/feedback.json').write_text(json.dumps({'references':[{'id':x,'path':f'evidence/{x}.jpg'} for x in ['a','b']]}))
            selection=ReferenceSelection(ws);model=FakeModel()
            agent=create_deep_agent(model=model,tools=[selection.select_reference_images],middleware=[selection])
            result=await agent.ainvoke({'messages':[HumanMessage(content='inspect')]})
            self.assertEqual(result['messages'][-1].content,'done')
            counts=[sum(1 for m in ms if isinstance(m.content,list) for b in m.content if isinstance(b,dict) and b.get('type')=='image_url') for ms in model.seen]
            self.assertEqual(counts,[2,1])
            self.assertNotIn('base64',str(result['messages']))

    async def test_new_component_renders_are_sent_once(self):
        with tempfile.TemporaryDirectory() as root:
            ws=Workspace(root);ws.path('work/component-front.png').write_bytes(b'png')
            selection=ReferenceSelection(ws);selection.first=False
            selection.pending_renders=['work/component-front.png']
            request=ModelRequest(model=None,messages=[HumanMessage(content='check detail')])
            handler=AsyncMock(return_value='ok')
            await selection.awrap_model_call(request,handler)
            self.assertIn('data:image/png',str(handler.call_args.args[0].messages))
            await selection.awrap_model_call(request,handler)
            self.assertNotIn('data:image/png',str(handler.call_args.args[0].messages))

    async def test_terra_responses_payload_keeps_selected_images(self):
        from langchain_openai import ChatOpenAI
        from deepagents.middleware.unsupported_content import UnsupportedContentMiddleware
        with tempfile.TemporaryDirectory() as root:
            ws=Workspace(root);ws.path('evidence/a.jpg').write_bytes(b'image-payload')
            ws.path('evidence/feedback.json').write_text(json.dumps({'references':[{'id':'a','path':'evidence/a.jpg'}]}))
            model=ChatOpenAI(model='gpt-6.1-terra',api_key='test-not-a-real-key',use_responses_api=True)
            selection=ReferenceSelection(ws);seen=[]
            async def handler(request):
                filtered=UnsupportedContentMiddleware()._filter_request(request)
                seen.append(model._get_request_payload(filtered.messages));return 'ok'
            await selection.awrap_model_call(ModelRequest(model=model,messages=[HumanMessage(content='inspect')]),handler)
            self.assertIn('input_image',str(seen[0]))
            self.assertIn('data:image/jpeg;base64,',str(seen[0]))
            self.assertNotIn('was not attached',str(seen[0]))
