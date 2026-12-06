import asyncio
import json
import os
import unittest
from types import SimpleNamespace
from unittest.mock import patch
import test_scene_evidence
from spatial_harness.agent.evidence_agent import organize, validate, source_images
from spatial_harness.agent.edit_context import read

class EvidenceAgentTests(unittest.TestCase):
    def setUp(self):
        f=test_scene_evidence.SceneEvidenceTests();f.setUp();self.addCleanup(f.doCleanups);self.ws=f.ws
        self.calls=0
        p=patch.dict(os.environ,{'SPATIAL_EVIDENCE_MODEL':'','SPATIAL_EVIDENCE_VISION':'0'})
        p.start();self.addCleanup(p.stop)
    async def invoke(self,messages):
        self.calls+=1
        evidence=json.loads(messages[1]['content'][0]['text'])['evidence']
        rows=[{'id':o['id'],'inferred':[{'claim':'Possible chair','sources':[o['reference']['path']]}],
               'uncertain':['Hidden shape unknown'],'modeling_guidance':['Preserve measurements']} for o in evidence['objects']]
        return SimpleNamespace(content=json.dumps({'objects':rows}),usage_metadata={'input_tokens':100,'output_tokens':40})
    def run_agent(self,ids=None,**kw):
        return asyncio.run(organize(self.ws,ids or ['0'],invoke=self.invoke,**kw))
    def test_versions_cache_and_local_revision(self):
        first=self.run_agent(['0','1']);self.assertTrue(first['ok'])
        self.assertEqual(first['objects']['0']['observed']['observed_extent'],[1,1,1])
        self.assertTrue(self.run_agent(['0','1'])['cache_hit']);self.assertEqual(self.calls,1)
        self.assertEqual(self.run_agent(issue='Check base',base_version=1)['version'],2)
        self.assertEqual(read(self.ws,'work/evidence-agent.json')['objects']['1']['updated_version'],1)
        self.assertTrue(self.ws.path('work/evidence-reviews/v1.json').is_file())
        with self.assertRaises(ValueError):self.run_agent(issue='stale',base_version=1)
    def test_review_limit(self):
        self.run_agent();self.run_agent(issue='height',base_version=1);self.run_agent(issue='width',base_version=2)
        self.assertEqual(self.run_agent(issue='rephrased',base_version=3)['status'],'needs_user')
        self.assertEqual(self.calls,3)
    def test_invalid_output_preserves_previous_and_counts_failed_calls(self):
        self.run_agent();before=self.ws.path('work/evidence-agent.json').read_bytes()
        async def bad(_):return SimpleNamespace(content='{"objects":[]}',usage_metadata={'input_tokens':30})
        for _ in range(2):
            r=asyncio.run(organize(self.ws,['0'],issue='conflict',base_version=1,invoke=bad))
            self.assertEqual(r['status'],'review_failed')
        self.assertEqual(before,self.ws.path('work/evidence-agent.json').read_bytes())
        self.assertEqual(self.run_agent(issue='again',base_version=1)['status'],'needs_user')
        self.assertEqual(read(self.ws,'logs/evidence-agent-usage.json')['attempts'][1]['usage']['input_tokens'],30)
    def test_fake_source_and_observation_rejected(self):
        row={'id':'0','inferred':[{'claim':'real','sources':['work/scene.png']}],'uncertain':[],'modeling_guidance':[]}
        with self.assertRaises(ValueError):validate({'objects':[row]},['0'],{'0':{'evidence/a.png'}})
        row['inferred']=[];row['observed']={'height':999}
        with self.assertRaises(ValueError):validate({'objects':[row]},['0'],{'0':set()})
    def test_source_change_rejected(self):
        async def changed(messages):
            result=await self.invoke(messages);p=self.ws.path('evidence/reconstruction/manifest.json');p.write_text(p.read_text()+' ');return result
        self.assertEqual(asyncio.run(organize(self.ws,['0'],invoke=changed))['status'],'review_failed')
        self.assertFalse(self.ws.path('work/evidence-agent.json').exists())
    def test_configuration_and_registration(self):
        self.assertEqual(asyncio.run(organize(self.ws,['0']))['status'],'not_configured')
        from spatial_harness.tools import local_tools
        self.assertTrue({'organize_scene_evidence','review_scene_evidence'} <= {f.__name__ for f in local_tools(self.ws)})
    def test_cancellation(self):
        async def cancel(_):raise asyncio.CancelledError()
        with self.assertRaises(asyncio.CancelledError):asyncio.run(organize(self.ws,['0'],invoke=cancel))
        self.assertEqual(read(self.ws,'logs/evidence-agent-usage.json')['attempts'][0]['status'],'interrupted')
    def test_original_image_crop(self):
        from spatial_harness.reconstruction.scene_evidence import prepare
        blocks=source_images(self.ws,prepare(self.ws,['0']))
        self.assertEqual(blocks[1]['type'],'image_url')
        self.assertIn('evidence/reconstruction/0.png',blocks[0]['text'])

    def test_auxiliary_calls_do_not_disappear_from_total_cost(self):
        self.run_agent()
        from spatial_harness.agent.coding_runtime import run
        fake=self.ws.path('work/fake-runtime')
        fake.write_text('#!/usr/bin/env python3\nimport sys,json\nsys.stdin.read()\nprint(json.dumps({"type":"step_finish","part":{"id":"1","tokens":{"input":10,"output":4,"cache":{"read":0,"write":0}}}}))\n')
        fake.chmod(0o755)
        with patch.dict(os.environ,{'OPENAI_API_KEY':'offline-test','OPENAI_MODEL':'gpt-4.1','OPENCODE_BIN':str(fake)}):
            asyncio.run(run(self.ws,'openai','offline test',5))
        usage=read(self.ws,'logs/usage.json')
        self.assertEqual(usage['token_scope'],'coding_model_only')
        self.assertIsNone(usage['estimated_cost_usd'])
        self.assertEqual(len(usage['evidence_calls']),1)
        self.assertFalse(usage['usage_complete'])
