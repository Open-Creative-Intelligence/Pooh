import tempfile,unittest
from pathlib import Path
from unittest.mock import patch
from spatial_harness.app.workbench import Store
class ProjectStorageTests(unittest.TestCase):
 def test_new_project_on_external_storage_and_listable(self):
  with tempfile.TemporaryDirectory() as a,tempfile.TemporaryDirectory() as b:
   with patch.dict('os.environ',{'SPATIAL_NEW_PROJECT_STORAGE':b}):
    store=Store(Path(a));p=store.create('external');ws=store.ws(p['id'])
    self.assertEqual(ws.root,Path(b)/p['id']);self.assertTrue((Path(a)/p['id']).is_symlink())
    ws.path('work/scene.glb').write_bytes(b'glTF');store.checkpoint(p,'saved')
    self.assertEqual(Store(Path(a)).project(p['id'])['model'],'work/scene.glb')
    self.assertEqual(store.list_projects()[0]['id'],p['id'])
    self.assertTrue(any((ws.root/'versions').iterdir()))
