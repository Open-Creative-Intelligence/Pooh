import os,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
from spatial_harness.app.workbench import Store
class ArchiveTests(unittest.TestCase):
 def test_archived_project_hidden_but_history_and_assets_readable(self):
  with tempfile.TemporaryDirectory() as d,patch.dict(os.environ,{'SPATIAL_NEW_PROJECT_STORAGE':''}):
   store=Store(Path(d));old=store.create('old');new=store.create('new')
   asset=store.ws(old['id']).path('work/scene.glb');asset.write_bytes(b'preserved')
   old['history']=[{'label':'original'}];old['archived']=True;store.save(old)
   self.assertEqual([p['id'] for p in store.list_projects()],[new['id']])
   self.assertEqual(store.project(old['id'])['history'],[{'label':'original'}])
   self.assertEqual(asset.read_bytes(),b'preserved')
   old['archived']=False;store.save(old)
   self.assertEqual(len(store.list_projects()),2)
