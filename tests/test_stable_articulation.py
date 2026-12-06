import unittest
import numpy as np
from spatial_harness.previs.stable_articulation import solve, transported_basis


class StableArticulationTests(unittest.TestCase):
    def test_no_speed_cap_and_fixed_connected_lengths(self):
        # Deliberate >90-degree action must not be slowed to make checks pass.
        angles=np.deg2rad([0,100,200,300])
        points=[]
        for i,a in enumerate(angles):
            root=np.array([i*.1,0,0]); direction=np.array([np.cos(a),np.sin(a),0])
            elbow=root+direction*(1+i*.08)
            points.append([root,elbow,elbow+np.array([0,0,1+i*.04])])
        bones=[('upper',0,1,None),('lower',1,2,'upper')]
        r=solve(points,bones)
        np.testing.assert_allclose(r['heads'][:,1],r['tails'][:,0],atol=1e-10)
        for j,b in enumerate(bones):
            np.testing.assert_allclose(np.linalg.norm(r['tails'][:,j]-r['heads'][:,j],axis=1),r['lengths'][b[0]])
        np.testing.assert_allclose(r['heads'][:,0],np.array(points)[:,0])
        np.testing.assert_allclose(r['rotations'][:,0,:,1],np.column_stack([np.cos(angles),np.sin(angles),angles*0]),atol=1e-10)
        self.assertGreater(r['endpoint_residual_max'],0)

    def test_roll_stable_across_reference_antipode(self):
        previous=None; frames=[]
        for a in np.linspace(0,2*np.pi,361):
            previous=transported_basis([np.sin(a),np.cos(a),0],previous);frames.append(previous)
            np.testing.assert_allclose(previous.T@previous,np.eye(3),atol=1e-10)
            self.assertAlmostEqual(np.linalg.det(previous),1)
        steps=[np.linalg.norm(b-a) for a,b in zip(frames,frames[1:])]
        self.assertLess(max(steps),.03)

    def test_parent_attachment_and_cut_reset(self):
        p=np.array([[[0,0,0],[0,1,0],[1,1,0],[1,2,0]],[[0,0,0],[1,0,0],[1,-1,0],[2,-1,0]]],float)
        r=solve(p,[('body',0,1,None),('arm',2,3,'body')],break_before=[1])
        np.testing.assert_allclose(np.linalg.norm(r['heads'][:,1]-r['tails'][:,0],axis=1),1)
        self.assertFalse(r['motion_verified'])

    def test_reject_missing_collapsed_or_invalid_graph(self):
        for p in ([[[0,0,0],[0,0,0]]],[[[0,0,0],[float('nan'),0,0]]]):
            with self.assertRaises(ValueError):solve(p,[('a',0,1,None)])
        with self.assertRaises(ValueError):solve([[[0,0,0],[1,0,0]]],[('a',0,1,'missing')])


if __name__=='__main__':unittest.main()
