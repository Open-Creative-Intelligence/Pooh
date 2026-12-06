import json,tempfile,unittest
from spatial_harness.core import Workspace
from spatial_harness.agent.token_economy import Responses,text_chunk,patch_script
class EconomyTests(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.ws=Workspace(self.tmp.name)
 def test_full_failure_report_recoverable_and_changed_report_not_deduplicated(self):
  r=Responses(self.ws);data={'ok':False,'geometry_verified':False,'items':[{'object':str(i),'error':'mismatch'*200} for i in range(80)]}
  out=r.process('geometry_check',data)
  self.assertFalse(out['summary']['ok']);self.assertTrue(out['summary_is_incomplete'])
  full=json.loads(self.ws.path(out['full_result_path']).read_text());self.assertEqual(full,data)
  self.assertTrue(r.process('geometry_check',data)['unchanged_since_previous_read'])
  data['items'][-1]['error']='changed'
  self.assertFalse(r.process('geometry_check',data)['unchanged_since_previous_read'])
  self.assertLess(len(json.dumps(out)),len(json.dumps(full)))
 def test_patch_requires_current_hash_and_valid_code(self):
  p=self.ws.path('work/test.py');p.write_text('x = 1\ny = 2\n')
  info=text_chunk(self.ws,'work/test.py')
  result=patch_script(self.ws,'work/test.py',info['sha256'],'x = 1','x = 3')
  self.assertFalse(result['executed']);self.assertEqual(p.read_text(),'x = 3\ny = 2\n')
  with self.assertRaises(ValueError):patch_script(self.ws,'work/test.py',info['sha256'],'y = 2','y = 5')
  current=text_chunk(self.ws,'work/test.py')
  with self.assertRaises((SyntaxError,ValueError)):patch_script(self.ws,'work/test.py',current['sha256'],'x = 3','x = (')
  self.assertEqual(p.read_text(),'x = 3\ny = 2\n')
 def test_text_ranges(self):
  self.ws.path('work/a.txt').write_text('abcdef')
  x=text_chunk(self.ws,'work/a.txt',0,3);self.assertEqual(x['text'],'abc');self.assertFalse(x['eof'])
  self.assertEqual(text_chunk(self.ws,'work/a.txt',x['next_offset'],3)['text'],'def')
 def test_read_task_file_pages_large_utf8_even_without_economy_mode(self):
  from spatial_harness.tools import local_tools
  read=next(t for t in local_tools(self.ws) if t.__name__=='read_task_file')
  path='work/large.txt'
  content='轨迹\r\n'*350000+'尾'
  self.ws.path(path).write_bytes(content.encode())
  first=read(path)
  self.assertEqual(first['text'],content[:6000])
  self.assertFalse(first['eof'])
  second=read(path,offset=first['next_offset'],max_chars=7001)
  self.assertEqual(second['text'],content[6000:13001])
  self.assertEqual(Responses(self.ws).process('read_task_file',second),second)
  tail=read(path,offset=len(content)-1)
  self.assertTrue(tail['eof']);self.assertEqual(tail['text'],'尾')
  self.assertFalse(read(path,offset=len(content)+1)['ok'])
  self.ws.path(path).write_text('small')
  self.assertEqual(read(path),'small')
if __name__=='__main__':unittest.main()

class MCPIntegration(unittest.IsolatedAsyncioTestCase):
 async def test_enabled_tools_and_image_deduplication(self):
  import sys,base64
  from mcp import ClientSession
  from mcp.client.stdio import stdio_client,StdioServerParameters
  with tempfile.TemporaryDirectory() as d:
   w=Workspace(d);w.path('evidence/token-economy.json').write_text('{"enabled":true}')
   w.path('work/a.py').write_text('x = 1\n')
   w.path('work/photo.png').write_bytes(base64.b64decode('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+jB1sAAAAASUVORK5CYII='))
   params=StdioServerParameters(command=sys.executable,args=['-m','spatial_harness.cc_mcp','--workspace',d])
   async with stdio_client(params) as (read,write):
    async with ClientSession(read,write) as session:
     await session.initialize()
     names={x.name for x in (await session.list_tools()).tools}
     self.assertTrue({'patch_script','read_text_chunk'}<=names)
     r=await session.call_tool('read_text_chunk',{'path':'work/a.py'})
     self.assertFalse(r.is_error)
     info=json.loads(r.content[0].text)
     r=await session.call_tool('patch_script',{'path':'work/a.py','expected_sha256':info['sha256'],'old':'x = 1','new':'x = 2'})
     self.assertFalse(r.is_error);self.assertEqual(w.path('work/a.py').read_text(),'x = 2\n')
     r=await session.call_tool('view_scene_image',{'path':'work/photo.png'});self.assertTrue(any(x.type=='image' for x in r.content))
     r=await session.call_tool('view_scene_image',{'path':'work/photo.png'});self.assertFalse(any(x.type=='image' for x in r.content))
     r=await session.call_tool('view_scene_image',{'path':'work/photo.png','force':True});self.assertTrue(any(x.type=='image' for x in r.content))
