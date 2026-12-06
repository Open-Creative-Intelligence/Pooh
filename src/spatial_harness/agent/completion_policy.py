"""Guidance and traceable proposal metadata; no inferred geometry is certified here."""

GUIDANCE = (
    'Complete-scene workflow: inventory visible environment, actors, props and major openings from images/video; '
    'build a complete editable volumetric blockout and playable candidate early, then refine locally. '
    'Point-cloud absence is missing evidence, never proof of empty space or a hole. '
    'In the model-authored evidence packet distinguish observed_surface, occluded, unobserved, '
    'reconstruction_failed, confirmed_opening and unknown for each relevant region. These are hypotheses '
    'unless directly supported; do not guess the cause of missing data. '
    'Record source frames, image support, point reliability, completion rationale, inferred parts and next check. '
    'Use image-supported geometry where scans are sparse. For unseen structure use minimal editable provisional '
    'completion consistent with visible boundaries, preserve real door/window openings, and label assumptions. '
    'Never delete geometry or create an opening solely because points or masks are absent. '
    'Classify point reliability as reliable/partial/unreliable/unknown with a reason tied to the local region, '
    'identity, timestamp and camera. Only explicitly reliable current measurements may add point priority; '
    'partial or conflicting measurements remain diagnostics, not a mandatory fit. '
    'Segmentation supports identity, silhouette and occlusion; it does not define final topology or hidden surfaces. '
    'Keep static background fixed; retain stable volumetric objects across animation frames. '
    'Review source-view composition, silhouette, object relations and motion at matching times; also inspect '
    'a free view for missing thickness, background gaps and intersections. Render success is not acceptance. '
    'When calibration is unavailable, use source frames and render_scene_preview with a clearly labeled estimated '
    'camera; do not invent a reconstruction manifest or block the whole video-only task on prepare_feedback_pair. '
    'After a meaningful correction record what changed, what evidence helped or misled, unresolved assumptions '
    'and a next check in the project method; do not promote a single successful example into a universal rule. '
)


def assessment(observation):
    """Optional fields preserve legacy callers; unknown evidence adds no point weight."""
    choices = {
        'region_status': ('unknown', {'observed_surface', 'occluded', 'unobserved', 'reconstruction_failed', 'confirmed_opening', 'unknown'}),
        'visual_support': ('unknown', {'visible_surface', 'visible_opening', 'visible_absence', 'not_visible', 'unknown'}),
        'proposed_action': ('adjust', {'adjust', 'complete', 'remove', 'create_opening', 'inspect'}),
        'point_reliability': ('unknown', {'reliable', 'partial', 'unreliable', 'unknown'}),
    }
    result = {}
    for field, (default, allowed) in choices.items():
        value = observation.get(field, default)
        if not isinstance(value, str) or value not in allowed:
            raise ValueError('Invalid '+field)
        result[field] = value
    for field in ('point_reliability_reason', 'completion_basis'):
        value = observation.get(field, '')
        if not isinstance(value, str) or len(value) > 1200:
            raise ValueError('Use bounded '+field)
        result[field] = value
    reasons = []
    action, visual = result['proposed_action'], result['visual_support']
    if (action == 'create_opening' and visual != 'visible_opening') or (action == 'remove' and visual not in {'visible_opening', 'visible_absence'}):
        reasons.append('opening_or_removal_needs_positive_image_evidence')
    if action == 'complete':
        if visual in {'visible_opening', 'visible_absence'} or result['region_status'] == 'confirmed_opening':
            reasons.append('preserve_observed_opening')
        if visual != 'visible_surface' and not result['completion_basis'].strip():
            reasons.append('completion_needs_explicit_hypothesis')
    if action == 'inspect':
        reasons.append('inspection_requested')
    result['provisional_completion'] = action == 'complete' and visual != 'visible_surface'
    result['reliability_is_model_assessed_not_verified'] = True
    result['point_priority_eligible'] = result['point_reliability'] == 'reliable' and bool(result['point_reliability_reason'].strip())
    return result, reasons
