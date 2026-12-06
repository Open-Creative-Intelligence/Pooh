"""Run with a Python environment containing numpy; synthetic invariants, not visual acceptance."""
import numpy as np
from continuous_two_bone import stabilize

def run():
    t=np.arange(101)/30;theta=np.r_[np.zeros(40),np.ones(61)*np.pi]
    p=np.zeros((101,3,3));p[:,2,0]=1.2;p[:,1]=np.stack([np.full(101,.6),.8*np.cos(theta),.8*np.sin(theta)],1)
    a,log=stabilize(p,[1,1],t,450)
    assert max(abs(x['applied_twist_deg']) for x in log)<=15.00001
    assert np.allclose(a[:,[0,2]],p[:,[0,2]])
    assert np.max(abs(np.linalg.norm(np.diff(a,axis=1),axis=2)-1))<1e-12
    Q=np.array([[0,-1,0],[1,0,0],[0,0,1]])
    b,_=stabilize(p@Q.T*3+[4,5,6],[3,3],t,450)
    assert np.allclose(b,a@Q.T*3+[4,5,6])
    # A cut does not inherit a pole from another shot.
    b,_=stabilize(p,[1,1],t,450,resets=[40]);assert np.allclose(b[40],p[40])
    s=p[:3].copy();s[1]=[[0,0,0],[1,0,0],[2,0,0]]
    b,_=stabilize(s,[1,1],t[:3],450);assert np.isfinite(b).all()
    for invalid in [np.zeros((2,3,3)),np.full((2,3,3),np.nan)]:
        try:stabilize(invalid,[1,1],t[:2],450)
        except ValueError:pass
        else:raise AssertionError('Invalid input accepted')
    print('PASS endpoints, lengths, rate bound, coordinate/scale equivariance, cut reset, extension and invalid input')
if __name__=='__main__':run()
