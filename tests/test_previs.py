import copy
import json
import unittest
from unittest.mock import patch
from types import SimpleNamespace
from test_workbench import WorkbenchTests
from spatial_harness.app.previs import Plan, parse_plan

PLAN={'schema_version':'spatial.previs.v1','characters':[{'id':'actor','name':'Actor','position':[0,0,0],'height':1.7,'yaw':0,'color':'#aaaaaa','pose':'stand'}],'shots':[{'name':'Move','duration':8,'keys':[{'time':0,'position':[0,2,10],'target':[0,1,0],'fov':45},{'time':8,'position':[0,2,5],'target':[0,1,0],'fov':45}],'tracks':[{'character_id':'actor','keys':[{'time':0,'position':[0,0,0],'yaw':350},{'time':8,'position':[2,0,0],'yaw':10}]}]}]}
class SchemaTests(unittest.TestCase):
    def test_fenced_plan(self):
        self.assertEqual(parse_plan('```json\n'+json.dumps(PLAN)+'\n```').shots[0].duration,8)
    def test_invalid_plans(self):
        for change in ('reference','time','nan','code','coordinate'):
            p=copy.deepcopy(PLAN)
            if change=='reference':p['shots'][0]['tracks'][0]['character_id']='missing'
            if change=='time':p['shots'][0]['keys'][1]['time']=0
            if change=='nan':p['characters'][0]['yaw']=float('nan')
            if change=='code':p['python']='delete scene'
            if change=='coordinate':p['characters'][0]['position'][0]=1e20
            with self.subTest(change=change),self.assertRaises(ValueError):Plan.model_validate(p)
class EndpointTests(unittest.TestCase):
    setUp=WorkbenchTests.setUp
    tearDown=WorkbenchTests.tearDown
    def test_save_preserves_project_and_assets(self):
        before=self.client.get(self.base).json()
        out=self.client.post(self.base+'/previs',json={'version':self.project['version'],'plan':PLAN},headers=self.headers)
        self.assertEqual(out.status_code,200,out.text)
        self.assertEqual(self.client.get(self.base).json(),before)
        saved=self.client.get(self.base+'/files/'+out.json()['path'])
        self.assertEqual(saved.json()['plan'],PLAN)
        self.assertEqual(self.client.post(self.base+'/previs',json={'version':'old','plan':PLAN},headers=self.headers).status_code,400)
        self.assertEqual(self.client.post(self.base+'/previs',json={'version':self.project['version'],'plan':PLAN}).status_code,403)
    def test_model_plan_single_call(self):
        calls=[]
        class Fake:
            async def ainvoke(self,messages,config):
                calls.append(messages)
                return SimpleNamespace(content=json.dumps(PLAN))
        with patch('spatial_harness.app.workbench.credential',return_value='test'),patch('spatial_harness.models.providers.make_model',return_value=Fake()):
            out=self.client.post(self.base+'/previs',json={'action':'plan','version':self.project['version'],'instruction':'move actor','context':{}},headers=self.headers)
        self.assertEqual(out.status_code,200,out.text)
        self.assertEqual(len(calls),1)
        self.assertEqual(out.json()['plan'],PLAN)
        self.assertFalse(out.json()['usage']['usage_complete'])
