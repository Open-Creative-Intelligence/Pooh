import hashlib
import io
import json
import tempfile
import unittest
import zipfile
import numpy as np
from spatial_harness.core import Workspace
from spatial_harness.reconstruction.geometry import unproject,valid_depth,write_ply
from spatial_harness.reconstruction.bundle import import_bundle,summary
from test_workbench import WorkbenchTests,PNG


def fixture(extra=None,bad_hash=False):
    files={'scene.ply':b'ply\nfixture','residual/0.ply':b'ply\nfixture','frames/0.png':PNG,'objects/p0-o1/0.ply':b'ply\nfixture'}
    if extra:files.update(extra)
    frame={'frame_index':0,'time_seconds':0,'path':'objects/p0-o1/0.ply','point_count':10,'bounds':{'min':[0,0,0],'max':[1,1,1]}}
    m={'schema':'spatial-perception-v1','research_only':True,'geometry_verified':True,'motion_recovered':True,
       'units':'unknown','coordinates':'test world','preview_cloud':'scene.ply',
       'frames':[{'index':0,'time_seconds':0,'image':'frames/0.png','residual':'residual/0.ply',
        'calibration':{'width':1,'height':1,'fx':1,'fy':1,'cx':0,'cy':0,'world_to_camera':np.eye(4).tolist()}}],
       'objects':[{'id':'p0-o1','label':'person','representative_frame':0,'frames':[frame]}],
       'artifacts':{p:hashlib.sha256(raw).hexdigest() for p,raw in files.items()}}
    if bad_hash:m['artifacts']['scene.ply']='wrong'
    buf=io.BytesIO()
    with zipfile.ZipFile(buf,'w') as z:
        z.writestr('manifest.json',json.dumps(m))
        for p,raw in files.items():z.writestr(p,raw)
    return buf.getvalue()


class ReconstructionTests(unittest.TestCase):
    def test_camera_reprojection_and_shared_world_transform(self):
        k=np.array([[2,0,1],[0,2,1],[0,0,1.]])
        e=np.eye(4);e[:3,3]=[1,2,3]
        d=np.full((3,3),4.)
        world=unproject(d,k,e)
        camera=world@e[:3,:3].T+e[:3,3]
        projected=camera@k.T;projected=projected[...,:2]/projected[...,2:]
        y,x=np.indices(d.shape);np.testing.assert_allclose(projected,np.stack([x,y],-1))
        flip=np.diag([1,-1,-1,1]);gltf=world*flip.diagonal()[:3]
        converted=e@flip
        np.testing.assert_allclose(gltf@converted[:3,:3].T+converted[:3,3],camera)

    def test_invalid_depth_and_ply_limit(self):
        d=np.array([[1,0],[np.nan,2]]);c=np.ones((2,2));self.assertEqual(valid_depth(d,c).sum(),2)
        with tempfile.TemporaryDirectory() as root:
            ws=Workspace(root);r=write_ply(ws.path('work/a.ply'),np.ones((100,3)),np.ones((100,3)),limit=10)
            self.assertEqual(r['point_count'],10)

    def test_import_sanitizes_claims_and_retains_per_object_paths(self):
        with tempfile.TemporaryDirectory() as root:
            ws=Workspace(root);m=import_bundle(ws,fixture());self.assertFalse(m['geometry_verified']);self.assertFalse(m['motion_recovered'])
            s=summary(ws);self.assertEqual(s['objects'][0]['motion'],'unknown')
            self.assertTrue(ws.path(s['objects'][0]['representative']['path']).is_file())
            with self.assertRaises(ValueError):import_bundle(ws,fixture())

    def test_unsafe_archive_and_corruption_leave_no_import(self):
        for raw in [fixture({'../escape.ply':b'ply\n'}),fixture({'run.py':b'print(1)'}),fixture(bad_hash=True)]:
            with tempfile.TemporaryDirectory() as root:
                ws=Workspace(root)
                with self.assertRaises(ValueError):import_bundle(ws,raw)
                self.assertFalse(ws.path('evidence/reconstruction').exists())


class ImportEndpointTests(unittest.TestCase):
    setUp=WorkbenchTests.setUp
    tearDown=WorkbenchTests.tearDown

    def test_import_and_reference_budget_directory(self):
        r=self.client.post(self.base+'/reconstruction',content=fixture(),headers=self.headers)
        self.assertEqual(r.status_code,201,r.text)
        p=r.json();self.assertTrue(p['research_only']);self.assertIn('reconstruction',p['cloud'])
        self.assertTrue(p['references'][0]['path'].startswith('evidence/references/'))
        self.assertEqual(self.client.post(self.base+'/reconstruction',content=fixture(),headers=self.headers).status_code,400)

    def test_import_requires_session_token(self):
        self.assertEqual(self.client.post(self.base+'/reconstruction',content=fixture()).status_code,403)
