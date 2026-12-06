import base64
import io
import tempfile
import unittest
from pathlib import Path

from PIL import Image
from starlette.testclient import TestClient
from spatial_harness.app.studio import validate_document
from spatial_harness.app.workbench import create_app


class StudioTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.client = self.enterContext(TestClient(create_app(Path(self.temp.name))))
        self.headers = {'x-workbench-token': self.client.get('/api/bootstrap').json()['token']}
        self.project = self.create_project('Synthetic room')
        self.url = '/api/projects/' + self.project['id']

    def create_project(self, title):
        response = self.client.post('/api/studio/projects', headers=self.headers, json={'title': title})
        self.assertEqual(response.status_code, 201, response.text)
        return response.json()

    def test_roundtrip_version_and_cross_project_scope(self):
        document = {'schema': 'pooh-studio-v1', 'cameras': [
            {'position': [0, 0, 3], 'quaternion': [0, 0, 0, 1], 'time': 0, 'fov': 45},
        ], 'primitives': [], 'transforms': []}
        response = self.client.put(self.url + '/studio', headers=self.headers,
                                   json={'version': self.project['version'], 'document': document})
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(self.client.get(self.url + '/studio', headers=self.headers).json(), document)
        other = self.create_project('Separate room')
        separate = self.client.get('/api/projects/' + other['id'] + '/studio', headers=self.headers)
        self.assertEqual(separate.json()['cameras'], [])
        self.assertEqual(self.client.put(self.url + '/studio', headers=self.headers,
                         json={'version': 'stale', 'document': document}).status_code, 400)
        self.assertEqual(self.client.get(self.url + '/studio', headers=self.headers).json(), document)
        self.assertEqual(self.client.get(self.url + '/studio').status_code, 403)

    def test_no_execution_without_flag(self):
        response = self.client.post(self.url + '/studio/bake', headers=self.headers, content=b'glTF')
        self.assertEqual(response.status_code, 400)
        self.assertFalse(list(Path(self.temp.name).rglob('job.json')))

    def test_capture_is_validated_and_kept_in_its_project(self):
        response = self.client.post(self.url + '/studio/capture', headers=self.headers, json={
            'version': self.project['version'], 'image': 'data:image/png;base64,broken',
        })
        self.assertEqual(response.status_code, 400)
        buffer = io.BytesIO()
        Image.new('RGB', (4, 4), 'blue').save(buffer, format='PNG')
        payload = {'version': self.project['version'],
                   'image': 'data:image/png;base64,' + base64.b64encode(buffer.getvalue()).decode()}
        response = self.client.post(self.url + '/studio/capture', headers=self.headers, json=payload)
        self.assertEqual(response.status_code, 200, response.text)
        relative = response.json()['path']
        self.assertTrue(relative.startswith('evidence/studio/captures/'))
        stored = self.client.get(self.url + '/files/' + relative)
        self.assertEqual(stored.content, buffer.getvalue())
        other = self.create_project('Another room')
        self.assertEqual(self.client.get('/api/projects/' + other['id'] + '/files/' + relative).status_code, 404)

    def test_document_bounds(self):
        for document in (
            {'schema': 'pooh-studio-v1', 'cameras': [{}]},
            {'schema': 'pooh-studio-v1', 'primitives': [{}] * 501},
            {'schema': 'pooh-studio-v1', 'transforms': [
                {'id': 'wall', 'position': [0, 0, 0], 'quaternion': [0, 0, 0, 1], 'scale': [1, -1, 1]},
            ]},
        ):
            with self.subTest(document=document), self.assertRaises(ValueError):
                validate_document(document)

    def test_local_tools_do_not_register_remote_service_routes(self):
        paths = [getattr(route, 'path', '') for route in self.client.app.routes]
        self.assertNotIn('/api/studio/connection', paths)
        self.assertFalse(any('/atlas/' in path for path in paths))
        response = self.client.get('/api/studio/capabilities', headers=self.headers)
        self.assertTrue(response.json()['local_scene_tools'])
        self.assertFalse(response.json()['provider_required'])


if __name__ == '__main__':
    unittest.main()
