import copy
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from starlette.testclient import TestClient
from spatial_harness.agent import director_runtime
from spatial_harness.app.motion import NeedsCorrection, validate
from spatial_harness.app.workbench import create_app

PLAN = {'actor':'Lead__carrier','camera':{'position':[1,1,1],'target':[0,0,0],'fov':45},
        'beats':[{'action':'vault the wall','template':'vault','target':{'node':'Wall'},'start':0,'end':2,
                  'speed':1,'body':'travel','head':45,'contacts':[{'limb':'hand_L','at':{'node':'Wall'},'from':.34,'to':.68}]}]}


class MotionTests(unittest.TestCase):
    def test_beats_and_fallback(self):
        self.assertIs(validate(PLAN),PLAN)
        for changes in ({'start':-1},{'end':float('nan')},{'contacts':[{'limb':'eyes'}]},{'head':{}},{'target':{}}):
            p=copy.deepcopy(PLAN);p['beats'][0].update(changes)
            with self.assertRaises(ValueError):validate(p)
        p=copy.deepcopy(PLAN);p['beats'][0].update(template='poses',action='catch a falling hat')
        with self.assertRaises(NeedsCorrection):validate(p)
        pose=dict(hip=.5,lean=12,hand_L=[-.2,.3,.5],hand_R=[.2,.3,.5],foot_L=[-.1,0,.03],foot_R=[.1,0,.03])
        p['beats'][0]['poses']=[dict(pose,at=0),dict(pose,at=1)]
        validate(p)

    def test_director_uses_the_motion_skill_for_a_selected_person(self):
        guide = (Path(__file__).resolve().parents[1] /
                 'skills/pooh-world/references/motion/director-beats.md').read_text()
        self.assertEqual(director_runtime.directing_rules({'context': {}}), director_runtime.RULES)
        selected = {'context': {'scene_people': [{'node': 'any carrier'}]}}
        self.assertIn(guide, director_runtime.directing_rules(selected))

    def test_authored_keys_compile_independently_of_the_action_name(self):
        pose = dict(hip=.48, lean=10, hand_L=[-.15,.1,.5], hand_R=[.15,.1,.5],
                    foot_L=[-.06,.03,.029], foot_R=[.06,.03,.029])
        for template in (None, 'shield_eyes', 'stand'):
            p = copy.deepcopy(PLAN)
            b = p['beats'][0]
            b.pop('template')
            if template:
                b['template'] = template
            b.update(action='shield the eyes', arrival='near',
                     poses=[dict(pose,at=0),dict(pose,at=1,hand_R=[.14,.12,.95])])
            validate(p)
            self.assertEqual(b['template'], 'poses')
            self.assertEqual(b['action'], 'shield the eyes')
        b['arrival'] = 'unknown'
        with self.assertRaises(ValueError):
            validate(p)

    def test_correction_uses_own_branch_and_original_version(self):
        with tempfile.TemporaryDirectory() as tmp, TestClient(create_app(Path(tmp),allow_execution=True)) as client:
            headers={'x-workbench-token':client.get('/api/bootstrap').json()['token']}
            project=client.post('/api/studio/projects',headers=headers,json={'title':'motion'}).json()
            project['model']='work/scene.glb'
            root=Path(tmp)/project['id'];(root/'work/scene.glb').write_bytes(b'original')
            (root/'project.json').write_text(json.dumps(project))
            url=f"/api/projects/{project['id']}/motion"
            p=copy.deepcopy(PLAN);p['beats'][0]['template']='poses'
            with patch('spatial_harness.app.motion.find_blender',return_value='/unused'):
                self.assertEqual(client.post(url,headers=headers,json={'plan':p,'version':'stale'}).status_code,409)
                take=client.post(url,headers=headers,json={'plan':p,'version':project['version']})
            self.assertEqual(take.status_code,200,take.text)
            self.assertFalse(take.json()['passed'])
            report=json.loads((root/take.json()['report']).read_text())
            self.assertEqual(report['source'],'work/scene.glb')
            jid=client.post(url+'/'+take.json()['id']+'/correction',headers=headers,json={'instruction':'catch the hat'}).json()['id']
            job=json.loads((root/'jobs'/jid/'job.json').read_text())
            self.assertTrue(job['motion_repair_only'])
            self.assertEqual((root/'jobs'/jid/'branch/work/scene.glb').read_bytes(),b'original')
            self.assertEqual((root/'work/scene.glb').read_bytes(),b'original')
            self.assertEqual(json.loads((root/'project.json').read_text())['version'],project['version'])
            jobs=f"/api/projects/{project['id']}/jobs/{jid}"
            self.assertEqual(client.post(jobs,headers=headers,json={'action':'accept'}).status_code,400)
            self.assertEqual(client.post(jobs,headers=headers,json={'action':'reject'}).json()['status'],'rejected')

