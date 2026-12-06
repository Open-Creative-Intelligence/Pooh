"""Measured geometry acceptance, independent of model self-reported completion.

Thresholds are engineering defaults, not a claim of 1:1 or perceptual fidelity.
Missing rays incur full loss; each image is divided into nine fixed regions.
"""
import math


def summarize(comparisons):
    regions=[]
    for view in comparisons:
        for row in view['regions']:
            loss=row.get('loss'); coverage=row.get('within_5_percent')
            known=(row['samples']>=20 and isinstance(loss,(int,float)) and math.isfinite(loss)
                   and isinstance(coverage,(int,float)) and math.isfinite(coverage))
            regions.append({'view':view['reference_id'],**row,'known':known,
                            'passed':bool(known and coverage>=.8 and loss<=.1)})
    known=[r for r in regions if r['known']]
    verified=(len(comparisons)>=2 and bool(regions) and all(r['passed'] for r in regions))
    return {'ok':True,'verified':verified,'regions':regions,
            'mean_loss':sum(r['loss'] for r in known)/len(known) if known else None,
            'reason':'Sampled multi-view depth checks passed' if verified else 'Geometry remains unverified or mismatched',
            'thresholds':{'min_samples_per_cell':20,'min_views':2,'min_coverage_within_5_percent':.8,'max_mean_clipped_relative_error':.1},
            'limitations':'Sampled visible depth only; not appearance, topology, editable-part quality or unseen geometry.'}


def regression(before,after):
    if before.get('evidence_sha256') and before.get('evidence_sha256')!=after.get('evidence_sha256'):
        return ['Reference evidence or calibration changed during execution']
    current={(r['view'],r['cell']):r for r in after.get('regions',[])}
    issues=[]
    for old in before.get('regions',[]):
        if not old['known']:continue
        new=current.get((old['view'],old['cell']))
        if not new or not new['known']:
            issues.append(f"Lost measurement: {old['view']} cell {old['cell']}")
        elif new['loss']>old['loss']+.02 or (old['passed'] and not new['passed']):
            issues.append(f"Geometry regressed: {old['view']} cell {old['cell']}")
    return issues
