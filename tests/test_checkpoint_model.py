import tempfile,unittest
from pathlib import Path
from spatial_harness.app.workbench import Store
class CheckpointModelTests(unittest.TestCase):
 def test_explicit_model_survives_checkpoint(self):
  with tempfile.TemporaryDirectory() as d:
   store=Store(Path(d));p=store.create('test');w=store.ws(p['id'])
   w.path('work/scene.glb').write_bytes(b'old');w.path('work/repaired.glb').write_bytes(b'new')
   p['camera_timeline']='work/repaired-camera.json'
   store.checkpoint(p,'repair',model_path='work/repaired.glb')
   store.checkpoint(p,'metadata-only checkpoint')
   loaded=store.project(p['id']);self.assertEqual(loaded['model'],'work/repaired.glb');self.assertEqual(loaded['camera_timeline'],p['camera_timeline'])
 def test_missing_model_does_not_save(self):
  with tempfile.TemporaryDirectory() as d:
   store=Store(Path(d));p=store.create('test');before=store.project(p['id'])
   with self.assertRaises(FileNotFoundError):store.checkpoint(p,'bad',model_path='work/missing.glb')
   self.assertEqual(store.project(p['id']),before)
 def test_regular_generation_keeps_canonical_output(self):
  with tempfile.TemporaryDirectory() as d:
   store=Store(Path(d));p=store.create('test');store.ws(p['id']).path('work/scene.glb').write_bytes(b'generated')
   store.checkpoint(p,'generated');self.assertEqual(store.project(p['id'])['model'],'work/scene.glb')
