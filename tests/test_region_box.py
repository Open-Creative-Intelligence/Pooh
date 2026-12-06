import json
from pathlib import Path
import tempfile
import unittest
from spatial_harness.core import Workspace
from spatial_harness.agent import edit_context as edit
from spatial_harness.app.workbench import validate_region_3d


def box(**changes):
    corners = [[x, y, z] for x in (-1, 1) for y in (0, 2) for z in (-1, 1)]
    value = {'type': 'oriented_box', 'center': [0, 1, 0], 'size': [2, 2, 2], 'quaternion': [0, 0, 0, 1],
             'corners': corners, 'aabb': {'min': [-1, 0, -1], 'max': [1, 2, 1]}, 'extra': 'dropped'}
    value.update(changes)
    return value


class RegionBoxTests(unittest.TestCase):
    def test_valid_box_keeps_only_known_fields(self):
        region = validate_region_3d(box())
        self.assertNotIn('extra', region)
        self.assertEqual(region['size'], [2.0, 2.0, 2.0])
        self.assertEqual(len(region['corners']), 8)

    def test_rejects_bad_boxes(self):
        for bad in (box(size=[0, 1, 1]), box(quaternion=[0, 0, 0, 2]), box(center=[0, float('nan'), 0]),
                    box(corners=[[0, 0, 0]]), box(type='sphere'), box(center=[0, True, 0]), 'box'):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                validate_region_3d(bad)

    def test_region_reaches_agent_context(self):
        with tempfile.TemporaryDirectory() as d:
            ws = Workspace(d)
            edit.write(ws, 'work/scene-index.json', {'objects': [{'id': 'a', 'name': 'Chair'}]})
            record = {'layer': 'model', 'mark': {'objects': [{'id': 'a', 'name': 'Chair'}], 'region_3d': validate_region_3d(box())}}
            context = edit.prepare_context(ws, record, 'v1')
            self.assertEqual(context['user_region_3d']['center'], [0.0, 1.0, 0.0])
            self.assertIn('Preserve everything outside', context['user_region_3d']['guidance'])
            self.assertEqual(context['editable_objects'], ['Chair'])


if __name__ == '__main__':
    unittest.main()


class SurfaceSelectionTests(unittest.TestCase):
    def test_painted_selection_is_cleaned_and_reaches_agent(self):
        from spatial_harness.app.workbench import validate_surface_selection
        clean = validate_surface_selection({'objects': [{'id': 'a', 'name': 'Sleeve', 'faces': 120, 'extra': 1}],
                                            'bounds': {'min': [0, 0, 0], 'max': [1, 2, 1]}, 'junk': True})
        self.assertEqual(clean['objects'], [{'id': 'a', 'name': 'Sleeve', 'faces': 120}])
        self.assertEqual(clean['bounds']['max'], [1.0, 2.0, 1.0]); self.assertNotIn('junk', clean)
        for bad in ({'objects': []}, {'objects': [{'id': 'a', 'faces': 0}]}, 'x'):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                validate_surface_selection(bad)
        with tempfile.TemporaryDirectory() as d:
            ws = Workspace(d)
            edit.write(ws, 'work/scene-index.json', {'objects': [{'id': 'a', 'name': 'Sleeve'}]})
            context = edit.prepare_context(ws, {'layer': 'model', 'mark': {'objects': [{'id': 'a', 'name': 'Sleeve'}], 'surface_selection': clean}}, 'v1')
            self.assertEqual(context['user_surface_selection']['objects'][0]['faces'], 120)
            self.assertIn('painted', context['user_surface_selection']['guidance'])


class PaintedFacesTests(unittest.TestCase):
    TRI = [0, 0, 0, 1, 0, 0, 0, 1, 0]

    def selection(self, **extra):
        return {'objects': [{'id': 'a', 'name': 'Sleeve', 'mesh_name': 'Sleeve', 'faces': 2, 'triangles': [self.TRI, self.TRI],
                             'partial': [{'triangle': self.TRI, 'dabs': [[.1, .1, 0, .05]]}], **extra}],
                'bounds': {'min': [0, 0, 0], 'max': [1, 1, 0]}}

    def test_triangles_are_validated_and_split_off(self):
        from spatial_harness.app.workbench import validate_surface_selection
        clean = validate_surface_selection(self.selection())
        self.assertEqual(clean['objects'][0], {'id': 'a', 'name': 'Sleeve', 'faces': 2, 'painted_triangles': 2, 'partial_faces': 1, 'exact': True})
        self.assertEqual(clean['_faces']['objects'][0]['triangles'][0], [float(x) for x in self.TRI])
        for bad in ([[0] * 8], [[0] * 8 + [float('nan')]], [[0] * 8 + ['x']], [[0] * 8 + [True]]):
            with self.assertRaises(ValueError):
                validate_surface_selection(self.selection(triangles=bad))
        with self.assertRaises(ValueError):
            validate_surface_selection(self.selection(partial=[{'triangle': self.TRI, 'dabs': []}]))
        with self.assertRaises(ValueError):
            validate_surface_selection(self.selection(triangles=[self.TRI] * 20001))

    def test_truncated_selection_marks_incomplete_objects(self):
        from spatial_harness.app.workbench import validate_surface_selection
        sel = {'truncated': True, 'objects': [
            {'id': 'a', 'name': 'A', 'faces': 2, 'triangles': [self.TRI, self.TRI]},
            {'id': 'b', 'name': 'B', 'faces': 5, 'triangles': [self.TRI]},
            {'id': 'c', 'name': 'C', 'faces': 9, 'triangles': []}]}
        clean = validate_surface_selection(sel)
        self.assertEqual([o['exact'] for o in clean['objects']], [True, False, False])
        self.assertEqual([o['id'] for o in clean['_faces']['objects']], ['a', 'b'])

    def test_feedback_writes_faces_file_and_job_gets_it(self):
        import test_workbench
        f = test_workbench.WorkbenchTests(); f.setUp(); self.addCleanup(f.tearDown)
        payload = f.payload()
        payload['mark'] = {'mode': 'lasso', 'shape': 'surface', 'polygon': [], 'objects': [{'id': 'a', 'name': 'Sleeve'}],
                           'samples': [{'point': [0.3, 0.3, 0], 'object_id': 'a'}], 'surface_selection': self.selection()}
        r = f.client.post(f.base + '/feedback', json=payload, headers=f.headers)
        self.assertEqual(r.status_code, 201, r.text)
        record = r.json()
        sel = record['mark']['surface_selection']
        self.assertNotIn('_faces', sel)
        self.assertEqual(sel['painted_faces_path'], 'evidence/painted-faces.json'); self.assertTrue(sel['exact'])
        root = Path(f.temp.name) / f.project['id']
        faces = json.loads((root / 'feedback' / record['id'] / 'painted-faces.json').read_text())
        self.assertEqual(len(faces['objects'][0]['triangles']), 2)
        self.assertEqual(faces['objects'][0]['partial'][0]['dabs'], [[.1, .1, 0., .05]])
        self.assertNotIn('"triangles"', json.dumps(record))  # the feedback record itself stays small
        job = f.client.post(f.base + '/jobs', json={'feedback_id': record['id'], 'backend': 'gemini', 'orchestrator': 'gemini'}, headers=f.headers)
        self.assertIn(job.status_code, (200, 201, 202), job.text)
        copied = root / 'jobs' / job.json()['id'] / 'branch/evidence/painted-faces.json'
        self.assertEqual(json.loads(copied.read_text())['objects'][0]['id'], 'a')
        with tempfile.TemporaryDirectory() as d:
            ws = Workspace(d)
            context = edit.prepare_context(ws, record, 'v1')
            self.assertIn('painted_faces.py', context['user_surface_selection']['guidance'])


class PaintedMarkSizeTests(unittest.TestCase):
    """A painted selection on many objects carries exact triangles well beyond the general mark size cap."""

    def feedback(self, triangles_per_object, objects=18):
        from spatial_harness.app.workbench import Feedback
        tri = [round(i * 0.00123, 5) for i in range(9)]
        mark = {'mode': 'lasso', 'shape': 'surface', 'polygon': [], 'objects': [], 'samples': [],
                'surface_selection': {'objects': [{'id': f'node:{i}', 'name': f'Hand_{i}', 'faces': triangles_per_object,
                                                   'triangles': [tri] * triangles_per_object, 'partial': []} for i in range(objects)],
                                      'bounds': {'min': [0, 0, 0], 'max': [1, 1, 1]}}}
        return Feedback.model_validate({'instruction': '重新雕刻手部', 'version': 'a' * 32, 'layer': 'model', 'mark': mark,
                                        'camera': {}, 'screenshot': 'data:image/png;base64,'})

    def test_many_painted_triangles_are_accepted(self):
        self.feedback(600)  # 10,800 triangles, about 1 MB of numbers

    def test_more_than_the_triangle_limit_is_rejected_with_a_clear_message(self):
        from pydantic import ValidationError
        with self.assertRaises(ValidationError) as ctx:
            self.feedback(1200)  # 21,600 triangles
        self.assertIn('20000', str(ctx.exception))
