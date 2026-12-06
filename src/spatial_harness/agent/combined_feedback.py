"""Traceable observations and conservative edit proposals; not an independent visual judge."""
import hashlib,json,math,os
from .edit_context import scene_digest
from .completion_policy import assessment


def digest(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def soft_enabled(ws):
    p=ws.path('evidence/feedback-policy.json')
    return p.exists() and json.loads(p.read_text()).get('mode')=='visual_primary_soft'

def seal_pair(ws,result):
    if not result.get('ok'):return result
    row={**result,'scene_digest':scene_digest(ws),'reference_sha256':digest(ws.path(result['reference'])),'render_sha256':digest(ws.path(result['render']))}
    key=hashlib.sha256(json.dumps(row,sort_keys=True).encode()).hexdigest()[:24]
    row['pair_id']=key;p=ws.path('work/feedback-pairs/'+key+'.json');p.write_text(json.dumps(row,indent=2));return row

def combine(ws,observations):
    if not isinstance(observations,list) or not 1<=len(observations)<=8:raise ValueError('Provide 1–8 bounded observations')
    current=scene_digest(ws);pairs={};issues=[]
    access=ws.path('logs/feedback-image-access.json')
    delivered=json.loads(access.read_text()) if access.exists() else {}
    pointfile=ws.path('work/track-constraint-check.json');point=json.loads(pointfile.read_text()) if pointfile.exists() else {}
    point_current=point.get('scene_digest')==current
    for o in observations:
        for field in ('object_name','observation','interpretation','proposed_edit','counterevidence'):
            if not isinstance(o.get(field),str) or len(o[field])>1200:raise ValueError('Separate bounded observation, interpretation, proposed edit and counterevidence')
        confidence=o.get('confidence');severity=o.get('severity')
        if type(confidence) not in (int,float) or not math.isfinite(confidence) or not 0<=confidence<=1 or type(severity)!=int or not 1<=severity<=3:raise ValueError('Confidence [0,1], severity 1–3 required')
        if o.get('camera_assessment') not in ('consistent','suspected_mismatch','unknown'):raise ValueError('Explicit camera assessment required')
        ids=o.get('pair_ids',[])
        if not isinstance(ids,list) or not 1<=len(ids)<=4 or any(not isinstance(k,str) or len(k)!=24 or any(c not in '0123456789abcdef' for c in k) for k in ids):raise ValueError('Cite 1–4 actual pair IDs')
        rows=[]
        for key in ids:
            p=ws.path('work/feedback-pairs/'+key+'.json');row=json.loads(p.read_text())
            if row['scene_digest']!=current or digest(ws.path(row['reference']))!=row['reference_sha256'] or digest(ws.path(row['render']))!=row['render_sha256']:raise ValueError('Stale or modified comparison pair; render again')
            manifest=ws.path('evidence/reconstruction/manifest.json')
            if digest(manifest)!=row['manifest_sha256']:raise ValueError('Calibration changed; render again')
            if delivered.get(row['reference'])!=row['reference_sha256'] or delivered.get(row['render'])!=row['render_sha256']:raise ValueError('Inspect both actual images with view_scene_image before reviewing a pair')
            rows.append(row);pairs[key]=row
        bbox=o.get('reference_bbox')
        if not isinstance(bbox,list) or len(bbox)!=4 or any(type(v) not in (int,float) or not math.isfinite(v) or not 0<=v<=1 for v in bbox) or not bbox[0]<bbox[2] or not bbox[1]<bbox[3]:raise ValueError('Locate the observed issue with normalized reference_bbox')
        evidence,reasons=assessment(o)
        if confidence<.75:reasons.append('low_self_reported_confidence')
        if o['camera_assessment']!='consistent':reasons.append('camera_alignment_unresolved')
        if o['counterevidence'].strip():reasons.append('conflicting_evidence')
        if len({r['frame_index'] for r in rows})<2:reasons.append('needs_temporal_corroboration')
        track=o.get('track_id');measurements=[]
        if point_current and track:
            for item in point.get('objects',[]):
                if item['track_id']==track:
                    measurements=[f for f in item['frames'] if f.get('frame_index') in {r['frame_index'] for r in rows} and 'observed_surface_coverage' in f]
        valid_measurements=[f for f in measurements if type(f['observed_surface_coverage']) in (int,float) and math.isfinite(f['observed_surface_coverage']) and 0<=f['observed_surface_coverage']<=1]
        eligible=bool(valid_measurements) and len(valid_measurements)==len(measurements) and evidence['point_priority_eligible']
        deviation=sum(1-f['observed_surface_coverage'] for f in valid_measurements)/len(valid_measurements) if eligible else None
        visual=(severity/3)*confidence
        issues.append({'raw_visual_observation':o,'region_evidence':evidence,'point_priority_applied':eligible,'point_measurements':measurements,'point_feedback_status':('reliable_model_assessed' if eligible else 'diagnostic_only') if measurements else 'unknown_or_stale','priority_score':visual,'point_deviation':deviation,'priority_is_not_quality_score':True,'missing_point_evidence_is_not_a_pass':not bool(measurements),'decision':'inspect_before_edit' if reasons else ('provisional_completion_proposal' if evidence['provisional_completion'] else 'bounded_edit_proposal'),'reasons':reasons,'next_step':'Inspect crop/adjacent frames and distinguish camera error before editing' if reasons else o['proposed_edit'],'auto_execute':False})
    issues.sort(key=lambda x:(x['priority_score'], x['point_deviation'] if x['point_deviation'] is not None else -1),reverse=True)
    result={'schema':'combined-feedback-v2','review_model':os.getenv('SPATIAL_ACTIVE_MODEL','unknown'),'reviewer_role':'coding_model_self_review_not_independent','scene_digest':current,'ranking_policy':'visual_first_reliable_points_tiebreak','issues':issues,'pairs':list(pairs.values()),'quality_verified':False,'limitations':'Visual priority and separate point diagnostics rank repair proposals only; self-reported confidence is not calibrated accuracy. Two frames are corroboration, not independent judges. Missing scan points never imply an opening. Only current measurements with explicit local reliability assessment and rationale add point priority; reliability remains model-assessed. Unknown geometric evidence adds no priority and is never treated as agreement. No score can authorize acceptance or automatic code execution.'}
    p=ws.path('work/combined-feedback.json');p.write_text(json.dumps(result,ensure_ascii=False,indent=2));return result
