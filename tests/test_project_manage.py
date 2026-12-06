import unittest
from pathlib import Path
from urllib.parse import quote
import test_workbench


class ProjectManageTests(unittest.TestCase):
    def setUp(self):
        self.f = test_workbench.WorkbenchTests(); self.f.setUp(); self.addCleanup(self.f.tearDown)
        self.c, self.h, self.base = self.f.client, self.f.headers, self.f.base
        self.pid = self.f.project['id']

    def manage(self, **body):
        return self.c.post(self.base + '/manage', json=body, headers=self.h)

    def listed(self):
        return [p['id'] for p in self.c.get('/api/bootstrap').json()['projects']]

    def test_rename_trims_and_rejects_blank(self):
        self.assertEqual(self.manage(action='rename', title='  新名字  ').json()['title'], '新名字')
        self.assertEqual(self.manage(action='rename', title='   ').status_code, 400)

    def test_pinned_projects_list_first(self):
        other = self.c.post('/api/projects', content=b'glTF-original', headers={**self.h, 'x-filename': 'b.glb', 'x-title': quote('后建')}).json()
        self.assertEqual(self.listed()[0], other['id'])
        self.manage(action='pin')
        self.assertEqual(self.listed()[0], self.pid)

    def test_archive_hides_and_unarchive_restores(self):
        self.manage(action='pin')
        archived = self.manage(action='archive').json()
        self.assertTrue(archived['archived']); self.assertFalse(archived['pinned'])
        self.assertNotIn(self.pid, self.listed())
        self.assertIn(self.pid, [p['id'] for p in self.c.get('/api/projects/archived').json()['projects']])
        self.manage(action='unarchive')
        self.assertIn(self.pid, self.listed())

    def test_delete_removes_files_and_needs_token(self):
        root = Path(self.f.temp.name) / self.pid
        self.assertEqual(self.c.delete(self.base).status_code, 403)
        self.assertEqual(self.c.delete(self.base, headers=self.h).status_code, 200)
        self.assertFalse(root.exists())
        self.assertNotIn(self.pid, self.listed())
        self.assertEqual(self.c.get(self.base).status_code, 404)

    def test_unknown_action_rejected(self):
        self.assertEqual(self.manage(action='explode').status_code, 400)


if __name__ == '__main__':
    unittest.main()



class BlenderGateTests(unittest.TestCase):
    def test_run_refuses_until_blender_ready_and_status_route(self):
        import tempfile
        from starlette.testclient import TestClient
        from spatial_harness.app.workbench import create_app

        class Pending:
            def snapshot(self): return {'state': 'downloading', 'progress': 0.4, 'message': '正在下载 Blender…'}
            def start(self): return self.snapshot()

        with tempfile.TemporaryDirectory() as d:
            app = create_app(Path(d), allow_execution=True, runner=test_workbench.fake_runner, blender_provisioner=Pending())
            with TestClient(app) as c:
                self.assertEqual(c.get('/api/blender').json()['state'], 'downloading')
                h = {'x-workbench-token': c.get('/api/bootstrap').json()['token']}
                self.assertEqual(c.post('/api/blender/install').status_code, 403)
                self.assertEqual(c.post('/api/blender/install', headers=h).json()['progress'], 0.4)
                pid = c.post('/api/projects', content=b'glTF-original', headers={**h, 'x-filename': 'a.glb', 'x-title': 'a'}).json()['id']
                r = c.post(f'/api/projects/{pid}/jobs', json={'feedback_id': 'a' * 32, 'backend': 'gemini'}, headers=h)
                self.assertEqual(r.status_code, 400)
                self.assertIn('Blender 还在准备中', r.json()['error'])
