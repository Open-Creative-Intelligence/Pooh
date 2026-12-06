import base64,json,sys,tempfile,unittest
from mcp import ClientSession
from mcp.client.stdio import stdio_client,StdioServerParameters
from spatial_harness.core import Workspace
from spatial_harness.cc_mcp import create_server
PNG='iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+jB1sAAAAASUVORK5CYII='
class MCPTests(unittest.IsolatedAsyncioTestCase):
 async def test_read_task_file_serves_pages_and_errors_over_codex_transport(self):
  from spatial_harness.paths import PACKAGE_ROOT
  with tempfile.TemporaryDirectory() as d:
   w=Workspace(d);path='work/poses.json';w.path(path).write_text('姿态'*200000)
   params=StdioServerParameters(command=sys.executable,env={'PYTHONPATH':str(PACKAGE_ROOT.parent)},
                                args=['-m','spatial_harness.cc_mcp','--workspace',d,'--codex-local'])
   async with stdio_client(params) as (reader,writer), ClientSession(reader,writer) as session:
    await session.initialize()
    page=await session.call_tool('read_task_file',{'path':path,'offset':1,'max_chars':3})
    self.assertFalse(page.is_error)
    self.assertEqual(json.loads(page.content[0].text)['text'],'态姿态')
    missing=await session.call_tool('read_task_file',{'path':'work/absent.json'})
    self.assertFalse(json.loads(missing.content[0].text)['ok'])

 async def test_real_stdio_and_image_payload(self):
  with tempfile.TemporaryDirectory() as d:
   w=Workspace(d);w.path('evidence/photo.png').write_bytes(base64.b64decode(PNG));w.path('work/info.json').write_text('{"span":12}')
   params=StdioServerParameters(command=sys.executable,args=['-m','spatial_harness.cc_mcp','--workspace',d])
   async with stdio_client(params) as (read,write):
    async with ClientSession(read,write) as session:
     await session.initialize();catalog=await session.list_tools();names={x.name for x in catalog.tools};self.assertIn('execute_scene_blockout',names);self.assertIn('view_scene_image',names)
     r=await session.call_tool('read_task_file',{'path':'work/info.json'});self.assertFalse(r.is_error);self.assertIn('12',str(r.content))
     r=await session.call_tool('view_scene_image',{'path':'evidence/photo.png'});self.assertFalse(r.is_error);self.assertEqual(r.content[1].type,'image');self.assertEqual(base64.b64decode(r.content[1].data),base64.b64decode(PNG))
     r=await session.call_tool('view_scene_image',{'path':'../../outside.png'});self.assertTrue(r.is_error)

 async def test_source_photo_budget_resets_after_scene_edit(self):
  with tempfile.TemporaryDirectory() as d:
   w=Workspace(d)
   w.path('evidence/references').mkdir(parents=True,exist_ok=True)
   for i in range(4):w.path(f'evidence/references/{i}.png').write_bytes(base64.b64decode(PNG))
   params=StdioServerParameters(command=sys.executable,args=['-m','spatial_harness.cc_mcp','--workspace',d])
   async with stdio_client(params) as (read,write):
    async with ClientSession(read,write) as session:
     await session.initialize()
     for i in range(3):
      r=await session.call_tool('view_scene_image',{'path':f'evidence/references/{i}.png'});self.assertFalse(r.is_error)
     r=await session.call_tool('view_scene_image',{'path':'evidence/references/3.png'});self.assertTrue(r.is_error)
     r=await session.call_tool('view_scene_image',{'path':'evidence/references/0.png'});self.assertFalse(r.is_error)
     r=await session.call_tool('view_scene_image',{'path':'evidence/references/0.png'});self.assertTrue(r.is_error)
     w.path('work/last-execution.json').write_text('{"ok":true,"changes":{"added":["Floor"]}}')
     r=await session.call_tool('view_scene_image',{'path':'evidence/references/3.png'});self.assertFalse(r.is_error)

 async def test_crop_keeps_original_and_shares_read_budget(self):
  import io
  from PIL import Image
  with tempfile.TemporaryDirectory() as d:
   w=Workspace(d);p=w.path('evidence/references/photo.png');p.parent.mkdir(parents=True,exist_ok=True)
   Image.new('RGB',(200,100),'red').save(p); original=p.read_bytes()
   params=StdioServerParameters(command=sys.executable,args=['-m','spatial_harness.cc_mcp','--workspace',d])
   async with stdio_client(params) as (read,write):
    async with ClientSession(read,write) as session:
     await session.initialize()
     r=await session.call_tool('view_scene_image',{'path':'evidence/references/photo.png','bbox':[.25,0,.75,.5]})
     self.assertFalse(r.is_error)
     with Image.open(io.BytesIO(base64.b64decode(r.content[1].data))) as crop:self.assertEqual(crop.size,(100,50))
     self.assertEqual(p.read_bytes(),original)
     r=await session.call_tool('view_scene_image',{'path':'evidence/references/photo.png','bbox':[.9,0,.1,1]});self.assertTrue(r.is_error)
     r=await session.call_tool('view_scene_image',{'path':'evidence/references/photo.png'});self.assertFalse(r.is_error)
     r=await session.call_tool('view_scene_image',{'path':'evidence/references/photo.png','bbox':[0,0,.1,.1]});self.assertTrue(r.is_error)
