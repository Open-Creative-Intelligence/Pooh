import copy
import re
import tempfile
import unittest
from pathlib import Path
from starlette.testclient import TestClient
from spatial_harness.app.previs_stage import ACTS, BODIES, HANDS, SCHEMA, empty, validate
from spatial_harness.app.workbench import create_app

KEY = {'t': 0, 'position': [1, 0, 2.5], 'act': 'stand', 'hands': None, 'look': None, 'yaw': None}
DOC = {**empty(), 'actors': [{'id': 'a1', 'name': '甲', 'color': '#5fb7e8', 'height': 1.7, 'body': 'woman', 'keys': [KEY, {**KEY, 't': 3, 'look': 'camera'}]}]}

CAM = {'id': 'c1', 'name': 'A', 'follow': {'mode': 'follow', 'actor': 'a1', 'over': None, 'size': 'mid', 'angle': 20, 'lift': 0, 'zoom': 1, 'focal': 35},
       'keys': [{'id': 'k', 'name': '', 't': 0, 'position': [0, 1, 4], 'target': [0, 1, 0], 'focal': 35, 'ease': 'smooth', 'roll': 0}]}
CROWD = {'id': 'g1', 'name': 'g', 'position': [0, 0, 0], 'yaw': 0, 'rows': 3, 'cols': 4, 'spacing': 1, 'jitter': .5, 'seed': 7, 'act': 'mix', 'body': 'mix', 'color': None}
PROP = {'id': 'p1', 'name': '猫', 'parts': [{'shape': 'box', 'size': [.2, .2, .4], 'at': [0, .2, 0], 'rot': [0, 0, 0], 'color': '#aa8866'}],
        'keys': [{'t': 0, 'position': [0, 0, 0], 'yaw': 0}], 'held': {'actor': 'a1', 'hand': 'right'}}
EDIT = {'id': 'set:Scooter', 'name': 'Scooter', 'nodes': ['Scooter', 'Wheel'], 'pivot': [0, 0, 0], 'move': [1, 0, 0], 'yaw': 30, 'hidden': False}
DOC = {**DOC, 'crowds': [CROWD], 'props': [PROP], 'set': [EDIT], 'cameras': [CAM], 'cuts': [{'t': 0, 'camera': 'c1'}]}


class RuleTests(unittest.TestCase):
    def test_person_and_crowd_representations_roundtrip(self):
        d=copy.deepcopy(DOC)
        for entry,level in zip([d['actors'][0],d['crowds'][0],d['set'][0]],['full','one','two']):
            entry['representation']=level
            self.assertEqual(validate(d),d)
            entry['representation']='invalid'
            with self.assertRaises(ValueError):
                validate(d)
            entry['representation']=level

    def test_page_and_server_share_the_lists(self):
        text = (Path(__file__).resolve().parents[1] / 'src/spatial_harness/app/web/previs-stage-core.js').read_text()
        for name, values in (('ACTS', ACTS), ('BODIES', BODIES), ('HANDS', HANDS)):
            match = re.search(r'\b' + name + r'\s*=\s*\[([^]]*)\]', text)
            self.assertIsNotNone(match, name)
            self.assertEqual(re.findall(r"'([^']+)'", match.group(1)), list(values))
        self.assertRegex(text, rf"SCHEMA\s*=\s*'{re.escape(SCHEMA)}'")

    def test_valid_and_invalid(self):
        validate(copy.deepcopy(DOC))
        student = copy.deepcopy(DOC)
        student['cameras'][0]['follow'].update(actor=None, mode='pov', thing={'id': 'set:Student', 'name': 'Student', 'nodes': ['Student']}, look='p1')
        validate(student)
        for change in (
            lambda d: d.update(schema='x'), lambda d: d.update(python='x'), lambda d: d['scale'].update(units=0),
            lambda d: d['scale'].update(units=True), lambda d: d['actors'].append(copy.deepcopy(d['actors'][0])),
            lambda d: d['actors'][0].update(id='../x'), lambda d: d['actors'][0].update(color=5), lambda d: d['actors'][0].update(keys=[]),
            lambda d: d['actors'][0]['keys'][1].update(t=0), lambda d: d['actors'][0]['keys'][0].update(position=[0, float('nan'), 0]),
            lambda d: d['actors'][0]['keys'][0].update(look='a1'), lambda d: d['actors'][0]['keys'][0].update(look=['a']),
            lambda d: d['actors'][0]['keys'][0].update(act=['sit']), lambda d: d['actors'][0]['keys'][0].update(yaw='1'), lambda d: d.update(actors=[1]),
            lambda d: d['cuts'][0].update(t=1), lambda d: d['cuts'][0].update(camera='no'), lambda d: d['cuts'].append({'t': 0, 'camera': 'c1'}),
            lambda d: d['cameras'].append(copy.deepcopy(CAM)), lambda d: d['cameras'][0]['follow'].update(actor='no'),
            lambda d: d['cameras'][0]['follow'].update(over='a1'), lambda d: d['cameras'][0]['follow'].update(mode='fly'), lambda d: d['cameras'][0]['follow'].update(look='no'),
            lambda d: d['cameras'][0]['follow'].update(thing={'id': 'x', 'name': 'x', 'nodes': ['n']}), lambda d: d['cameras'][0]['follow'].update(actor=None, thing={'id': 'x'}), lambda d: d['cameras'][0]['follow'].update(size=[]),
            lambda d: d['cameras'][0]['keys'][0].update(roll=300), lambda d: d['cameras'][0]['keys'][0].update(target=[0, 0]),
            lambda d: d.update(length=0), lambda d: d.update(portrait=1), lambda d: d.update(schema='pooh.previs.v6'), lambda d: d['set'][0].update(nodes=[]), lambda d: d['set'][0].update(move=[0, 0]), lambda d: d['set'][0].update(hidden=1),
            lambda d: d['set'][0].update(nodes=[5]), lambda d: d['set'].append(copy.deepcopy(EDIT)), lambda d: d['props'][0]['parts'][0].update(shape='mesh'), lambda d: d['props'][0]['parts'][0].update(size=[0, 1, 1]),
            lambda d: d['props'][0].update(parts=[]), lambda d: d['props'][0]['parts'][0].update(color='red'), lambda d: d['props'][0]['held'].update(actor='no'),
            lambda d: d['props'][0]['held'].update(hand='foot'), lambda d: d['props'][0].update(keys=[]), lambda d: d['props'].append(copy.deepcopy(PROP)),
            lambda d: d['props'][0]['parts'][0].update(url='http://x'), lambda d: d['actors'][0]['keys'][0].update(hands='sit'), lambda d: d['actors'][0]['keys'][0].update(hands=[]),
            lambda d: d['actors'][0].update(body='cat'), lambda d: d['actors'][0].update(body=[]), lambda d: d['crowds'][0].update(rows=21),
            lambda d: d['crowds'][0].update(rows=2.0), lambda d: d['crowds'][0].update(act='fly'), lambda d: d['crowds'][0].update(color='red'),
            lambda d: d['crowds'][0].update(body={}), lambda d: d['crowds'].append(copy.deepcopy(CROWD)),
            lambda d: d['crowds'].extend({**CROWD, 'id': f'x{i}', 'rows': 20, 'cols': 20} for i in range(2))):
            d = copy.deepcopy(DOC)
            change(d)
            with self.assertRaises(ValueError):
                validate(d)
        for bad in (None, [], 'x'):
            with self.assertRaises(ValueError):
                validate(bad)


class RouteTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.client = TestClient(create_app(Path(self.temp.name)))
        self.client.__enter__()
        self.headers = {'x-workbench-token': self.client.get('/api/bootstrap').json()['token']}
        self.project = self.client.post('/api/studio/projects', headers=self.headers, json={'title': 'test'}).json()
        self.url = f"/api/projects/{self.project['id']}/previs-stage"

    def tearDown(self):
        self.client.__exit__(None, None, None)
        self.temp.cleanup()

    def put(self, revision, document=DOC):
        return self.client.put(self.url, headers=self.headers, json={'revision': revision, 'document': document})

    def test_surfaces_set_by_hand_are_optional(self):
        old = copy.deepcopy(DOC)
        old.pop('surfaces', None)
        validate(old)  # plays saved before surfaces existed
        d = copy.deepcopy(DOC)
        d['surfaces'] = [{'node': 'Plane.003', 'kind': 'water'}, {'node': 'Dune', 'kind': 'sand'}]
        validate(d)
        for bad in ([{'node': '', 'kind': 'water'}], [{'node': 'a', 'kind': 'lava'}], [{'node': 'a', 'kind': 'ice'}, {'node': 'a', 'kind': 'sand'}],
                    [{'node': 'a', 'kind': 'ice', 'x': 1}], 'water'):
            d['surfaces'] = bad
            with self.assertRaises(ValueError):
                validate(d)

    def test_roundtrip_conflict_and_guard(self):
        self.assertEqual(self.client.get(self.url).status_code, 403)
        self.assertEqual(self.client.get(self.url, headers=self.headers).json(), {'revision': 0, 'document': empty()})
        self.assertEqual(self.put(0).json(), {'saved': True, 'revision': 1})
        stale = self.put(0)
        self.assertEqual((stale.status_code, stale.json()['revision']), (409, 1))
        self.assertEqual(self.client.get(self.url, headers=self.headers).json(), {'revision': 1, 'document': DOC})
        self.assertEqual(self.put(1, {**DOC, 'actors': 3}).status_code, 400)
        self.assertEqual(self.put('1').status_code, 400)

    def test_survives_a_new_scene_version(self):
        self.put(0)
        store = self.client.app.state.store
        project = store.project(self.project['id'])
        project['version'] = 'another-version'
        store.save(project)
        self.assertEqual(store.project(project['id'])['version'], 'another-version')
        self.assertEqual(self.client.get(self.url, headers=self.headers).json()['document'], DOC)
        self.assertEqual(self.put(1).status_code, 200)


if __name__ == '__main__':
    unittest.main()
