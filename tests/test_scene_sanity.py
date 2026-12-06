"""常识检查 on small synthetic GLB scenes (spatial_harness.scene.scene_sanity)."""
import hashlib
import json, struct, tempfile, unittest
from pathlib import Path
from unittest.mock import patch
import numpy as np
from spatial_harness.core import Workspace
from spatial_harness.scene.scene_sanity import check, check_candidate
from spatial_harness.previs.video_actor_poses import MEDIAPIPE


def box(lo, hi):
    (x0, y0, z0), (x1, y1, z1) = lo, hi
    v = np.array([[x, y, z] for x in (x0, x1) for y in (y0, y1) for z in (z0, z1)], dtype=np.float32)
    f = [(0, 1, 3), (0, 3, 2), (4, 6, 7), (4, 7, 5), (0, 4, 5), (0, 5, 1), (2, 3, 7), (2, 7, 6), (0, 2, 6), (0, 6, 4), (1, 5, 7), (1, 7, 3)]
    return v, np.array(f, dtype=np.uint32).ravel()


def glb(path, objects, cameras=(), animated=(), actor_extras=(), edit_doc=None):
    """objects: [(name, verts, indices)]; cameras: positions; animated: names that get an animation channel."""
    blob, views, accs, meshes, nodes = b'', [], [], [], []
    for name, v, idx in objects:
        for arr, target in ((v, 34962), (idx, 34963)):
            views.append({'buffer': 0, 'byteOffset': len(blob), 'byteLength': arr.nbytes, 'target': target}); blob += arr.tobytes()
        accs.append({'bufferView': len(views) - 2, 'componentType': 5126, 'count': len(v), 'type': 'VEC3', 'min': v.min(0).tolist(), 'max': v.max(0).tolist()})
        accs.append({'bufferView': len(views) - 1, 'componentType': 5125, 'count': len(idx), 'type': 'SCALAR'})
        meshes.append({'primitives': [{'attributes': {'POSITION': len(accs) - 2}, 'indices': len(accs) - 1}]})
        nodes.append({'name': name, 'mesh': len(meshes) - 1})
    for p in cameras:
        nodes.append({'name': 'cam', 'camera': 0, 'translation': list(p)})
    nodes.extend({'name': meta['asset_id'] + '__carrier', 'extras': meta} for meta in actor_extras)
    doc = {'asset': {'version': '2.0'}, 'scenes': [{'nodes': list(range(len(nodes)))}], 'nodes': nodes, 'meshes': meshes,
           'accessors': accs, 'bufferViews': views, 'buffers': [{'byteLength': len(blob)}],
           'cameras': [{'type': 'perspective', 'perspective': {'yfov': 1, 'znear': .1}}]}
    if animated:
        doc['animations'] = [{'channels': [{'sampler': 0, 'target': {'node': [n['name'] for n in nodes].index(a), 'path': 'translation'}} for a in animated], 'samplers': [{'input': 0, 'output': 0}]}]
    if edit_doc:
        edit_doc(doc)
    js = json.dumps(doc).encode(); js += b' ' * ((4 - len(js) % 4) % 4); blob += b'\0' * ((4 - len(blob) % 4) % 4)
    Path(path).write_bytes(b'glTF' + struct.pack('<II', 2, 12 + 8 + len(js) + 8 + len(blob)) + struct.pack('<I', len(js)) + b'JSON' + js + struct.pack('<I', len(blob)) + b'BIN\0' + blob)


class CommonSense(unittest.TestCase):
    def test_table_support_meeting_its_own_top_is_checked_against_the_floor(self):
        with tempfile.TemporaryDirectory() as folder:
            path=Path(folder)/'table.glb'
            def grouped(doc):
                doc['nodes'].append({'name':'conference table','children':[1,2]})
                doc['scenes'][0]['nodes']=[0,3]
            for bottom,expected in [(0,False),(-.12,True)]:
                glb(path,[('floor',*box((-2,-.04,-2),(2,0,2))),
                          ('top',*box((-.7,.28,-.5),(.7,.30,.5))),
                          ('end panel',*box((-.12,bottom,-.40),(.12,.29,.40)))],edit_doc=grouped)
                self.assertEqual(any(i['type']=='sunk' for i in check(path)['issues']),expected)

    def test_exported_proportions_use_posed_local_axes_and_shared_reconstruction_scale(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'actor.glb'
            for tier, (width, height, depth) in [('full', (.272, .295, .151)), ('two', (.27, .81, .19)),
                                                 ('one', (.28, 1, .28))]:
                for width_factor in (1, 1.30, 1.45, .60):
                    def pose(doc):
                        chest, carrier = doc['nodes']
                        chest['extras'] = {'pooh_previs_part': 'chest'}
                        chest['rotation'] = [0, 0, .70710678, .70710678]
                        chest['scale'] = [width_factor, 1, 1]
                        carrier.update(children=[0], scale=[.12, .12, .12])
                        doc['scenes'][0]['nodes'] = [1]
                    glb(path, [('Torso', *box((0, 0, 0), (width, height, depth)))], edit_doc=pose,
                        actor_extras=[{'asset_id': 'hero', 'asset_label': 'Lead', 'pooh_actor': True,
                                       'pooh_geometry_tier': tier, 'pooh_person_height': 1}])
                    issues = check(path)['issues']
                    with self.subTest(tier=tier, width=width_factor):
                        if width_factor in (1, 1.30):
                            self.assertEqual(issues, [])
                        else:
                            issue, = issues
                            self.assertEqual((issue['type'], issue['actor']), ('person_proportions', 'Lead'))
                            delta, = issue['deviations']
                            self.assertEqual((delta['part'], delta['axis'], delta['ratio']),
                                             ('chest', 'width', width_factor))

    def test_candidate_request_matches_meshes_and_labels_and_keeps_ambiguity(self):
        with tempfile.TemporaryDirectory() as folder:
            ws = Workspace(folder)
            instruction = ('保留可单选的两扇有门轴的门、会场大屏、成排桌椅和花架。'
                           '不要建屏风。建议量测镜头。')
            ws.path('evidence/feedback.json').write_text(json.dumps({'instruction': instruction}))
            assets = ['Left door hinge', 'Right door hinge', 'Table', 'Chair', 'Cube']
            def evaluate(label):
                def scene(doc):
                    # An inactive screen and an empty labelled helper cannot satisfy the request.
                    doc['nodes'].extend([{'name': 'Screen', 'mesh': 0}, {'name': 'Screen'}])
                    doc['scenes'][0]['nodes'].append(len(doc['nodes']) - 1)
                    doc['nodes'][4]['extras'] = {'asset_label': label}
                glb(ws.path('work/scene.glb'), [(n, *box((0, 0, 0), (1, 1, 1))) for n in assets], edit_doc=scene)
                return check_candidate(ws)
            missing = evaluate('Desktop screenshot')
            self.assertEqual([(i['type'], i['objects']) for i in missing['issues']],
                             [('requested_object_missing', ['会场大屏']), ('requested_object_unverified', ['成排桌椅']),
                              ('requested_object_unverified', ['花架'])])
            self.assertIn('需人工确认', missing['issues'][-1]['text'])
            self.assertEqual(missing['requested_objects'][0]['status'], 'matched')
            for label, status in [('Screen housing', 'needs_review'), ('Conference display', 'matched')]:
                row = evaluate(label)['requested_objects'][1]
                self.assertEqual((row['requested'], row['status']), ('会场大屏', status))

    def test_request_vocabulary_and_door_parts_do_not_inflate_door_count(self):
        from spatial_harness.scene.requested_objects import audit
        doc = {'scenes': [{'nodes': [0, 2]}], 'nodes': [
            {'name': 'Door hinge', 'children': [1]}, {'name': 'Door leaf', 'mesh': 0},
            {'name': '会场显示屏', 'mesh': 0}]}
        rows = audit(doc, 'Build two hinged doors and a screen. Do not add a chair.')
        self.assertEqual([(r['requested'], r['status']) for r in rows],
                         [('two hinged doors', 'needs_review'), ('screen', 'matched')])
        self.assertEqual([r['status'] for r in audit(doc, '两扇有门轴的门、会场大屏、成排桌椅')],
                         ['needs_review', 'matched', 'missing'])

    def test_missing_pose_report_requires_a_matching_call_and_an_available_model(self):
        with tempfile.TemporaryDirectory() as directory:
            ws = Workspace(Path(directory)/'jobs/job-id/branch')
            glb(ws.path('work/scene.glb'), [])
            def missing():
                return [r for r in check_candidate(ws)['issues'] if r['type']=='pose_report_missing']
            old = ws.root.parent/'job.json'
            old.write_text(json.dumps({'events':[{'stage':'tool_start','message':'正在执行：measure_video_actor_routes'}]}))
            with patch('spatial_harness.scene.scene_sanity.mediapipe_config', return_value={'model':'pose'}):
                self.assertEqual(missing(), [])
                old.write_text(json.dumps({'events':[{'stage':'tool_start','message':'正在执行：measure_video_actor_poses'}]}))
                self.assertEqual(len(missing()), 1)  # Older candidate; no carrier or workspace event.
            with patch('spatial_harness.scene.scene_sanity.mediapipe_config', return_value=None):
                self.assertEqual(missing(), [])
                body = ws.path('evidence/reconstruction/body')
                body.mkdir(parents=True)
                (body/'manifest.json').write_text('{"tracks":{}}')
                ws.log('tool_start', tool='measure_video_actor_poses', track_ids=['lead'], start_index=0, stop_index=800)
                reports = ws.path('work/motion-observations')
                reports.mkdir()
                report = reports/'poses-abc.json'
                report.write_text(json.dumps({'tracks':{'extra':{}},'original_index_interval':[0,800]}))
                self.assertEqual(missing()[0]['track_ids'], ['lead'])
                report.write_text(json.dumps({'tracks':{'lead':{}},'original_index_interval':[0,600]}))
                self.assertEqual(missing()[0]['original_index_interval'], [0,800])
                report.write_text(json.dumps({'tracks':{'lead':{}},'original_index_interval':[0,800]}))
                self.assertEqual(missing(), [])

    def test_accepted_project_only_uses_logs_from_its_published_scene(self):
        from spatial_harness.agent.edit_context import scene_digest
        with tempfile.TemporaryDirectory() as directory:
            ws = Workspace(directory)
            glb(ws.path('work/scene.glb'), [])
            job_file = ws.path('jobs/legacy/job.json')
            job_file.parent.mkdir(parents=True)
            job = dict(status='accepted', candidate_digest=scene_digest(ws), events=[
                {'stage':'tool_start','message':'正在执行：measure_video_actor_poses'}])
            with patch('spatial_harness.scene.scene_sanity.mediapipe_config', return_value={'model':'pose'}):
                job_file.write_text(json.dumps(job))
                self.assertEqual([r['type'] for r in check_candidate(ws)['issues']], ['pose_report_missing'])
                for fields in ({'candidate_digest':'older-scene'}, {'status':'review'}):
                    job_file.write_text(json.dumps({**job, **fields}))
                    self.assertEqual(check_candidate(ws)['issues'], [])

    def test_existing_4d_instruction_targets_only_unposed_carriers_with_person_tracks(self):
        from spatial_harness.agent.visual_edit_workflow import existing_pose_instruction
        from spatial_harness.scene.scene_sanity import pending_pose_follow
        with tempfile.TemporaryDirectory() as tmp:
            ws = Workspace(tmp)
            body = ws.path('evidence/reconstruction/body')
            body.mkdir(parents=True)
            people = [{'id': tid, 'label': 'person'} for tid in ('p0-o2', 'p0-o3')]
            (body.parent/'manifest.json').write_text(json.dumps({'objects': people}))
            actors = [{'asset_id': 'opponent-p0-o2', 'pooh_actor': True},
                      {'asset_id': 'hero', 'pooh_actor': True, 'pooh_pose_track': 'p0-o3', 'pooh_follow_frames': 8},
                      {'asset_id': 'unbound', 'pooh_actor': True}]
            glb(ws.path('work/scene.glb'), [], actor_extras=actors)
            with patch('spatial_harness.scene.scene_sanity.mediapipe_config', return_value=None):
                self.assertEqual(existing_pose_instruction(ws), '')
                (body/'manifest.json').write_text(json.dumps({'tracks': {'p0-o2':'body/p0-o2.json'}}))
                expected = [{'carrier': 'opponent-p0-o2__carrier', 'track': 'p0-o2'}]
                self.assertEqual(pending_pose_follow(ws), expected)
                instruction = existing_pose_instruction(ws)
                self.assertIn(json.dumps(expected), instruction)
                self.assertIn('measure_video_actor_poses', instruction)
                self.assertIn('previs_person.follow()', instruction)
            (body/'manifest.json').unlink()
            with patch('spatial_harness.scene.scene_sanity.mediapipe_config', return_value={'model':'pose'}):
                self.assertEqual(pending_pose_follow(ws), expected)

    def test_pose_follow_coverage_uses_each_exported_actors_own_observations(self):
        with tempfile.TemporaryDirectory() as tmp:
            ws = Workspace(tmp)
            body = ws.path('evidence/reconstruction/body')
            body.mkdir(parents=True)
            manifest = body / 'manifest.json'
            manifest.write_text('{"tracks": {}}')
            actors = [{'asset_id': name, 'pooh_actor': True} for name in ('lead', 'extra')]
            tracks = [{'id': name, 'frames': [{'frame_index': i, 'mask': f'{i}.png'} for i in range(n)]}
                      for name, n in [('lead', 6), ('extra', 2)]]
            (body.parent / 'manifest.json').write_text(json.dumps({'objects': tracks}))
            report = ws.path('work/poses.json')
            report.write_text(json.dumps({'frames': {'lead': {}, 'extra': {}}}))
            digest = hashlib.sha256(report.read_bytes()).hexdigest()
            for meta, keyed in zip(actors, (3, 2)):
                counts = dict.fromkeys(MEDIAPIPE, keyed)
                counts['shin_L'] = 1
                meta.update(pooh_pose_report='work/poses.json', pooh_pose_report_sha256=digest,
                            pooh_follow_frames=keyed, pooh_follow_limb_frames=json.dumps(counts))
            def issues():
                glb(ws.path('work/scene.glb'), [], actor_extras=actors)
                return check_candidate(ws)['issues']
            found = issues()
            self.assertEqual([(x['type'], x['track'], x['missing_parts']) for x in found],
                             [('pose_not_followed', 'lead', ['shin_L'])])
            self.assertEqual(found[0]['observed_frames'], 6)
            manifest.unlink()
            with patch('spatial_harness.scene.scene_sanity.mediapipe_config', return_value={'model': 'configured'}):
                actors[0]['pooh_follow_limb_frames'] = json.dumps(dict.fromkeys(MEDIAPIPE, 3))
                self.assertEqual(issues(), [])
                report.write_bytes(report.read_bytes() + b' ')
                self.assertEqual([(x['type'], x['track']) for x in issues()],
                                 [('pose_report_modified', 'lead'), ('pose_report_modified', 'extra')])
                actors[:] = [{'asset_id': 'lead', 'pooh_actor': True}]
                missing, = issues()
                self.assertEqual(missing['type'], 'pose_not_followed')
                self.assertEqual(set(missing['missing_parts']), set(MEDIAPIPE))
                actors[0]['asset_id'] = 'hero-lead'
                missing, = issues()
                self.assertEqual((missing['track'],missing['observed_frames']), ('lead',6))
            with patch('spatial_harness.scene.scene_sanity.mediapipe_config', return_value=None):
                self.assertEqual(issues(), [])

    def run_scene(self, objects, **kw):
        with tempfile.TemporaryDirectory() as d:
            glb(Path(d) / 's.glb', [(n, *box(lo, hi)) for n, lo, hi in objects], **kw)
            return check(Path(d) / 's.glb')

    def test_stationary_wardrobe_on_planted_carrier(self):
        from spatial_harness.previs.previs_wardrobe_sanity import stationary_wardrobe
        from spatial_harness.scene.scene_sanity import _matrix

        nodes = [{'name':'Lead', 'extras':{'pooh_actor':True}, 'children':[1, 2, 3]},
                 {'name':'Lead__head', 'mesh':0}, {'name':'Loose hair', 'mesh':0},
                 {'name':'Fitted fringe', 'mesh':1, 'skin':0}, {'name':'Floor', 'mesh':0},
                 {'name':'Overlapping collar', 'mesh':0, 'extras':{'pooh_previs_part':'collar'}},
                 {'name':'Distant prop', 'mesh':0, 'translation':[10, 0, 0]},
                 {'name':'Door jamb.001', 'mesh':0}, {'name':'Furniture', 'extras':{'asset_label':'Set'}, 'children':[9]},
                 {'name':'Chair', 'mesh':0, 'extras':{'pooh_previs_part':'old tag'}}]
        doc = {'nodes':nodes, 'scenes':[{'nodes':[0, 4, 5, 6, 7, 8]}],
               'meshes':[{'primitives':[{'attributes':{'POSITION':0}}]},
                         {'primitives':[{'attributes':{'POSITION':0, 'JOINTS_0':1, 'WEIGHTS_0':2}}]}],
               'accessors':[{'min':[-.1, 0, -.1], 'max':[.1, .2, .1]}],
               'skins':[{'joints':[1]}],
               'animations':[{'channels':[{'sampler':i,'target':{'node':i,'path':'translation'}} for i in (0,1)],
                              'samplers':[{'input':3,'output':4}, {'input':3,'output':5}]}]}
        data = {1:np.zeros((2,4)), 2:np.ones((2,4))*.25, 3:np.array([[0],[1],[2]]),
                4:np.zeros((3,3)), 5:np.array([[0,0,0],[.2,0,0],[0,0,0]])}
        doc['animations'] = [dict(doc['animations'][0], name=n) for n in ('walk', 'turn')]
        issues = stationary_wardrobe(doc, data.__getitem__, _matrix)
        self.assertEqual(sorted(i['objects'] for i in issues), [['Loose hair'], ['Overlapping collar']])
        self.assertEqual(issues[0]['clips'], ['turn', 'walk'])
        doc['scenes'][0]['nodes'].remove(8)
        nodes[0]['children'].append(8)
        self.assertEqual(len(stationary_wardrobe(doc, data.__getitem__, _matrix)), 2)
        nodes[0]['children'].remove(2)
        doc['scenes'][0]['nodes'].remove(5)
        nodes[1]['children'] = [2,5]
        self.assertEqual(stationary_wardrobe(doc, data.__getitem__, _matrix), [])

    def test_floating_sunk_and_a_planted_post(self):
        r = self.run_scene([('Floor', (-10, -.1, -10), (10, 0, 10)), ('Crate', (0, .3, 0), (1, 1.3, 1)), ('Bench', (3, -.3, 3), (5, .5, 4)),
                            ('Post', (-3, -.4, -3), (-2.9, 1.2, -2.9)), ('Table', (-6, 0, 0), (-5, .8, 1))])
        kinds = {(i['type'], i['objects'][0]): i['metres'] for i in r['issues']}
        self.assertAlmostEqual(kinds[('floating', 'Crate')], .3, 2)
        self.assertAlmostEqual(kinds[('sunk', 'Bench')], .3, 2)
        self.assertNotIn(('sunk', 'Post'), kinds)      # a thin upright piece may be planted
        self.assertFalse(any('Table' in k[1] for k in kinds))   # standing on the floor is fine

    def test_resting_on_something_is_not_floating(self):
        r = self.run_scene([('Floor', (-10, -.1, -10), (10, 0, 10)), ('Table', (0, 0, 0), (1, .8, 1)), ('Lamp', (.4, .8, .4), (.6, 1.2, .6))])
        self.assertEqual(r['issues'], [])

    def test_ground_pieces_that_do_not_meet_at_one_level(self):
        r = self.run_scene([('Path', (0, -.1, -10), (2, 0, 10)), ('Meadow', (2, -1.1, -10), (12, -1, 10))])
        step = [i for i in r['issues'] if i['type'] == 'ground_step']
        self.assertEqual(len(step), 1); self.assertAlmostEqual(step[0]['metres'], 1.0, 1); self.assertEqual(step[0]['objects'], ['Path', 'Meadow'])

    def test_far_background_and_animated_pieces_are_left_alone(self):
        r = self.run_scene([('Floor', (-10, -.1, -10), (10, 0, 10)), ('Skyline ground', (100, -5.1, 100), (140, -5, 140)), ('Tower', (110, -9, 110), (115, 20, 115)),
                            ('Jumper', (0, 1, 0), (.5, 2.7, .5))], cameras=[(0, 1.6, 5)], animated=['Jumper'])
        self.assertEqual(r['issues'], [])


if __name__ == '__main__':
    unittest.main()
