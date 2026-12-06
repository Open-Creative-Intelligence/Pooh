"""Experimental fixed-endpoint pole continuity. Requires numpy; not an anatomical/contact solver."""
import numpy as np

def stabilize(joints, lengths, times, max_pole_speed_deg_s, resets=()):
    """Preserve root/end and two lengths; bound pole twist after minimal axis transport.

    joints: (N,3,3), lengths: (2,), times: strictly increasing seconds.
    resets: first sample of each shot/identity segment. Threshold is caller supplied.
    Raises for unreachable targets or unresolved antiparallel chain-axis changes.
    """
    p=np.asarray(joints,float);L=np.asarray(lengths,float);t=np.asarray(times,float)
    if p.ndim!=3 or p.shape[1:]!=(3,3) or len(p)<1 or L.shape!=(2,) or t.shape!=(len(p),):raise ValueError('Invalid shape')
    if not np.isfinite(p).all() or not np.isfinite(L).all() or not np.isfinite(t).all() or np.any(L<=0) or np.any(np.diff(t)<=0):raise ValueError('Invalid values/time')
    if not np.isfinite(max_pole_speed_deg_s) or max_pole_speed_deg_s<=0:raise ValueError('Explicit positive speed required')
    resets=set(resets)|{0}
    if any(not isinstance(i,(int,np.integer)) or i<0 or i>=len(p) for i in resets):raise ValueError('Invalid reset')
    out=p.copy();previous=None;old_axis=None;records=[];eps=L.sum()*1e-8
    for i,(a,b,c) in enumerate(p):
        v=c-a;distance=np.linalg.norm(v)
        if distance<=eps or distance>L.sum()+eps or distance<abs(L[0]-L[1])-eps:raise ValueError(f'Unreachable/degenerate target at {i}')
        u=v/distance;along=(L[0]**2-L[1]**2+distance**2)/(2*distance);height=np.sqrt(max(0.,L[0]**2-along**2))
        observed=b-a-u*np.dot(b-a,u);norm=np.linalg.norm(observed)
        if i in resets:
            if norm<=eps:raise ValueError(f'Initial/reset straight chain needs a non-collinear pole seed at {i}')
            pole=observed/norm;angle=0.;applied=0.
        else:
            cross=np.cross(old_axis,u);cos=float(np.clip(np.dot(old_axis,u),-1,1))
            if cos<-1+1e-7:raise ValueError(f'Antiparallel axis at {i}; audit identity/shot then reset with a pole')
            transported=previous+np.cross(cross,previous)+np.cross(cross,np.cross(cross,previous))/(1+cos)
            transported-=u*np.dot(transported,u);transported/=np.linalg.norm(transported)
            # At near extension the observed bend direction is ill-conditioned.
            if height/L.sum()<1e-3 or norm<=eps:angle=0.
            else:
                observed/=norm;angle=np.arctan2(np.dot(u,np.cross(transported,observed)),np.clip(np.dot(transported,observed),-1,1))
            cap=np.radians(max_pole_speed_deg_s)*(t[i]-t[i-1]);applied=float(np.clip(angle,-cap,cap))
            pole=transported*np.cos(applied)+np.cross(u,transported)*np.sin(applied)
        out[i,1]=a+u*along+pole*height;previous=pole;old_axis=u
        records.append({'frame':i,'requested_twist_deg':float(np.degrees(angle)),'applied_twist_deg':float(np.degrees(applied)),'limited':bool(abs(angle-applied)>1e-8)})
    return out,records
