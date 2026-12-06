"""The white-model check must catch a missing actor even in an otherwise valid export."""
import json
import tempfile
from pathlib import Path
import unittest

from spatial_harness.core import Workspace
from spatial_harness.previs.previs_people import check_people, source_has_people


def two_part_actor():
    return {
        'scenes': [{'nodes': [0]}],
        'nodes': [
            {'name': 'Subject__carrier', 'extras': {'pooh_actor': True, 'pooh_geometry_tier': 'two'},
             'children': [1, 2]},
            {'name': 'Subject__chest', 'mesh': 0, 'children': [3]},
            {'name': 'Subject__head', 'mesh': 0, 'children': [4]},
            {'name': 'Subject__chest_bar', 'mesh': 1},
            {'name': 'Subject__head_bar', 'mesh': 1},
        ],
        'meshes': [{'primitives': [{'material': 0}]}, {'primitives': [{'material': 1}]}],
        'materials': [{'name': 'Subject__identity', 'pbrMetallicRoughness': {'baseColorFactor': [0, .3, .9, 1]}},
                      {'name': 'Previs facing marks'}],
    }


class ExportedPeople(unittest.TestCase):
    def test_untagged_custom_model_and_inactive_actor(self):
        doc = two_part_actor()
        doc['nodes'].append({'name': 'Custom body', 'mesh': 0})
        doc['scenes'].append({'nodes': [5]})
        doc['scene'] = 1
        self.assertEqual(check_people(doc), [])
        self.assertEqual(check_people(doc, expected=True)[0]['type'], 'missing_previs_actor')

    def test_actor_materials_hierarchy_and_legacy_names(self):
        doc = two_part_actor()
        self.assertEqual(check_people(doc), [])
        del doc['nodes'][0]['extras']['pooh_geometry_tier']
        self.assertEqual(check_people(doc), [])
        doc['nodes'][1]['children'].append(4)
        doc['nodes'][2]['children'].clear()
        doc['nodes'][1]['mesh'] = 1
        issue, = check_people(doc)
        self.assertIn('head_bar', issue['text'])
        self.assertIn('chest ', issue['text'])

    def test_front_marks_need_distinct_exported_colours(self):
        doc = two_part_actor()
        doc['materials'][0].pop('pbrMetallicRoughness')
        issue, = check_people(doc)
        self.assertIn('同色', issue['text'])

    def test_only_observed_person_assets_supply_expectation(self):
        with tempfile.TemporaryDirectory() as folder:
            ws = Workspace(Path(folder))
            self.assertFalse(source_has_people(ws))
            path = ws.path('evidence/reconstruction/manifest.json')
            path.parent.mkdir()
            obj = {'label': 'person', 'frames': [], 'planning_hint': {}}
            for frames, hint, expected in [
                ([], {}, False), ([{}], {'purpose': 'temporary_occluder'}, False),
                ([{}], {'independent_asset': False}, False), ([{}], {}, True),
            ]:
                obj.update(frames=frames, planning_hint=hint)
                path.write_text(json.dumps({'objects': [obj]}))
                self.assertEqual(source_has_people(ws), expected)
