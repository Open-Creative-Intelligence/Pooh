import unittest
from spatial_harness.scene.asset_plan import validate_plan

class AssetPlanTests(unittest.TestCase):
    def asset(self,**kwargs):
        return {'id':'statue','label':'Statue','method':'scan_patch','min':[0,0,0],'max':[1,1,2],'reference_ids':['r'],**kwargs}
    def test_valid_mixed_plan(self):
        plan=validate_plan([self.asset(),self.asset(id='wall',method='plane_box')],['r'])
        self.assertEqual([a['method'] for a in plan],['scan_patch','plane_box'])
    def test_reject_bad_scopes_and_missing_evidence(self):
        for a in [self.asset(id='../x'),self.asset(min=[0,0,float('nan')]),self.asset(max=[0,1,2]),self.asset(reference_ids=['unknown']),self.asset(method='invent'),self.asset(thickness=-1)]:
            with self.assertRaises(ValueError):validate_plan([a],['r'])
        with self.assertRaises(ValueError):validate_plan([self.asset(),self.asset()],['r'])

    def test_partial_geometry_cannot_pass_completion(self):
        import tempfile,json
        from spatial_harness.core import Workspace
        from spatial_harness.scene.asset_plan import completion_issues
        with tempfile.TemporaryDirectory() as directory:
            ws=Workspace(directory);ws.path('work/reconstruction.json').write_text('{}')
            self.assertTrue(completion_issues(ws))
            ws.path('work/asset-plan.json').write_text('{}')
            self.assertTrue(completion_issues(ws))
            ws.path('work/asset-manifest.json').write_text(json.dumps({'ok':True,'asset_only':True,'assets':[{'open_boundary_edges':3}]}))
            self.assertTrue(any('open scan' in x for x in completion_issues(ws)))
