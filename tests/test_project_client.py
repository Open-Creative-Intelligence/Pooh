import unittest
from spatial_harness.project_client import ProjectClient
import test_workbench


class SharedClientTests(unittest.TestCase):
    setUp = test_workbench.WorkbenchTests.setUp
    tearDown = test_workbench.WorkbenchTests.tearDown
    payload = test_workbench.WorkbenchTests.payload
    feedback = test_workbench.WorkbenchTests.feedback
    def test_shared_task_identity(self):
        adapter = ProjectClient(transport=self.client)
        feedback = self.feedback()
        job = adapter.submit(self.project['id'], feedback['id'], 'opencode', 'gemini')
        detail = adapter.detail(self.project['id'])
        self.assertEqual(detail['jobs'][0]['id'], job['id'])
        self.assertEqual(detail['jobs'][0]['base_version'], self.project['version'])
        self.assertEqual(detail['feedback'][0]['mark'], feedback['mark'])
        self.assertEqual(adapter.projects()[0]['id'], self.project['id'])

    def test_invalid_identifier_and_remote_url(self):
        for url in ('https://example.com', 'http://user:pass@localhost:8765', 'http://localhost/other'):
            with self.assertRaises(ValueError): ProjectClient(url)
        with self.assertRaises(ValueError): ProjectClient().detail('../escape')

    def test_stale_scene_blocks_submission(self):
        adapter = ProjectClient(transport=self.client)
        feedback = self.feedback()
        self.app.state.store.ws(self.project['id']).path('work/scene.glb').write_bytes(b'changed')
        with self.assertRaises(ValueError):
            adapter.submit(self.project['id'], feedback['id'], 'opencode', 'gemini')
        self.assertEqual(adapter.detail(self.project['id'])['jobs'], [])
