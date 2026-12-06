import unittest
from spatial_harness.scene.grounded_checks import evaluate,decision,validate_requirements,signature
class GroundedTests(unittest.TestCase):
    def requirement(self,**kwargs):return dict(kind='bounds',object='Chair',target=[0,0,0,1,1,1],evidence='Synthetic known box',hard=False,tolerance=.1,**kwargs)
    def test_improving_soft_residual_and_regression(self):
        r=[self.requirement()]
        before=evaluate(r,[{'known':True,'value':[1,0,0,2,1,1]}]);after=evaluate(r,[{'known':True,'value':[.5,0,0,1.5,1,1]}])
        self.assertTrue(decision(before,after)[0]);self.assertFalse(decision(after,before)[0]);self.assertFalse(decision(before,before)[0])
    def test_unknown_never_hard_pass(self):
        r=[dict(kind='exists',object='Chair',evidence='Required')];a=evaluate(r,[{'known':False}]);self.assertFalse(a['hard_pass']);self.assertFalse(a['all_pass']);self.assertFalse(decision(a,a)[0])
    def test_missing_exists_cannot_be_hidden_by_tolerance(self):
        a=evaluate([dict(kind='exists',object='Chair',evidence='Required',tolerance=100)],[{'known':True,'exists':False}]);self.assertFalse(a['hard_pass'])
    def test_reject_malformed_targets_and_missing_rows(self):
        r=self.requirement();r['target']=[1,0,0,0,1,1]
        with self.assertRaises(ValueError):validate_requirements([r])
        with self.assertRaises(ValueError):evaluate([self.requirement()],[])
    def test_signatures_change_with_scene(self):
        self.assertNotEqual(signature({'x':1}),signature({'x':2}))
