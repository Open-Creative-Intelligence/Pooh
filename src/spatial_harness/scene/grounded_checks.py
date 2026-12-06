"""Deterministic reference constraints; scores are residuals, not perceptual quality."""
import hashlib
import json
import math

KINDS = {'exists', 'bounds', 'projected_bbox', 'support', 'depth_order'}

def signature(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, allow_nan=False).encode()).hexdigest()

def validate_requirements(requirements):
    if not isinstance(requirements, list) or not 1 <= len(requirements) <= 40:
        raise ValueError('Provide 1–40 measured requirements')
    for r in requirements:
        if r.get('kind') not in KINDS or not isinstance(r.get('object'), str) or not r['object']:
            raise ValueError('Each requirement needs a supported kind and exact object name')
        if not isinstance(r.get('evidence'), str) or not r['evidence'].strip():
            raise ValueError('Describe evidence and uncertainty; never label guessed coordinates as measurements')
        if not isinstance(r.get('hard',True),bool):raise ValueError('hard must be boolean')
        margin=r.get('margin',0.)
        if not isinstance(margin,(float,int)) or not math.isfinite(margin) or margin<0:raise ValueError('margin must be finite and nonnegative')
        tol = r.get('tolerance', .05)
        if not isinstance(tol, (float, int)) or not math.isfinite(tol) or tol <= 0:
            raise ValueError('Positive finite tolerance required')
        if r['kind'] in ('bounds', 'projected_bbox'):
            n = 6 if r['kind'] == 'bounds' else 4
            a = r.get('target')
            if not isinstance(a, list) or len(a) != n or any(not isinstance(x, (int,float)) or not math.isfinite(x) for x in a):
                raise ValueError('Invalid target coordinates')
            if any(a[i] >= a[i+n//2] for i in range(n//2)):
                raise ValueError('Target minimum must be below maximum')
            if n == 4 and any(x < 0 or x > 1 for x in a):
                raise ValueError('Image targets must be normalized top-left XYXY')
        if r['kind'] in ('projected_bbox','depth_order') and not r.get('camera'):
            raise ValueError('Declare an existing reference-aligned camera')
        if r['kind'] in ('support','depth_order') and not r.get('other'):
            raise ValueError('Declare the comparison object')
    return requirements

def evaluate(requirements, measurements):
    validate_requirements(requirements)
    if len(requirements)!=len(measurements):raise ValueError('Missing measurement rows')
    rows=[]
    for r,m in zip(requirements,measurements):
        error=None
        if not m.get('known'):
            status='unknown'
        else:
            kind=r['kind']
            if kind=='exists': error=0. if m['exists'] else 1.
            elif kind in ('bounds','projected_bbox'):error=max(abs(a-b) for a,b in zip(m['value'],r['target']))
            elif kind=='support':error=max(abs(m['gap']),m['horizontal_gap'])
            elif kind=='depth_order':error=max(0.,m['depth']-m['other_depth']+r.get('margin',0.))
            status=('pass' if m['exists'] else 'fail') if kind=='exists' else ('pass' if error <= r.get('tolerance',.05) else 'fail')
        rows.append({'kind':r['kind'],'object':r['object'],'status':status,'hard':r.get('hard',True),
                     'residual':error,'normalized_residual':None if error is None else error/r.get('tolerance',.05),
                     'measurement':m,'evidence':r['evidence']})
    known=[r['normalized_residual'] for r in rows if r['normalized_residual'] is not None]
    return {'requirements':rows,'hard_pass':all(r['status']=='pass' for r in rows if r['hard']),
            'all_pass':all(r['status']=='pass' for r in rows),'unknown_count':sum(r['status']=='unknown' for r in rows),
            'score':sum(known)/len(known) if known else None,
            'limitations':['Bounding-box projections do not measure silhouette or occlusion.',
                          'Support checks use world AABBs, not contact physics.',
                          'Constraint agreement is not photographic fidelity.']}

def decision(before, after, require_improvement=True):
    if not after['hard_pass']: return False,'Hard requirement failed or evidence unavailable'
    if after['unknown_count'] > before['unknown_count']:return False,'Lost measurable evidence'
    a,b=before['score'],after['score']
    if a is not None and b is not None and b > a+1e-6:return False,'Reference residual increased'
    if require_improvement and not after['all_pass'] and (a is None or b is None or b >= a-1e-6):
        return False,'No measurable improvement; stop or revise evidence'
    return True,'Accepted against declared constraints only'
