"""Object-level design and executed-source provenance for procedural scene builds.

This is a source index, not a standalone replay system or a fidelity certificate.
"""
import hashlib
import json


def design(item):
    """Optional on old plans; new agents should describe geometry before coding."""
    value = item.get('construction')
    if value is None:
        return None
    if not isinstance(value, str) or not value.strip() or len(value) > 4000:
        raise ValueError('construction must describe the procedural geometry in 1–4000 characters')
    params = item.get('parameters', {})
    if not isinstance(params, dict):
        raise ValueError('parameters must be a JSON object with explicit source units')
    try:
        encoded = json.dumps(params, allow_nan=False)
    except (ValueError, TypeError):
        raise ValueError('parameters must be finite JSON values') from None
    if len(encoded) > 16000:
        raise ValueError('Keep parameters compact; reference large point arrays by evidence path')
    evidence = item.get('evidence', '')
    inferred = item.get('inferred', '')
    if not isinstance(evidence, str) or not evidence.strip() or len(evidence) > 4000:
        raise ValueError('Describe the measurements/reference frames supporting the construction')
    if not isinstance(inferred, str) or len(inferred) > 4000:
        raise ValueError('inferred must describe uncertain completion as text')
    return {'construction': value, 'parameters': params, 'evidence': evidence, 'inferred': inferred}


def source_record(ws, path):
    p = ws.path(path)
    if not p.is_relative_to(ws.root / 'work') or p.suffix != '.py':
        raise ValueError('Program source must be a work/*.py file')
    return {'path': str(p.relative_to(ws.root)),
            'sha256': hashlib.sha256(p.read_bytes()).hexdigest()}


def report(ws):
    path = ws.path('work/scene-build.json')
    if not path.exists():
        return {'ok': False, 'reason': 'No procedural scene plan yet; call plan_scene_build'}
    data = json.loads(path.read_text())
    idx = ws.path('work/scene-index.json')
    objects = {o['name']: o for o in json.loads(idx.read_text())['objects']} if idx.exists() else {}
    sources = []
    for number, step in enumerate(data.get('steps', []), 1):
        recorded = step.get('source')
        relative = (recorded or {}).get('path') or step['checkpoint'] + '/executed-script.py'
        try:
            actual = source_record(ws, relative)
            status = ('verified' if actual['sha256'] == recorded.get('sha256') else 'changed') if recorded else 'unrecorded'
        except (ValueError, FileNotFoundError):
            actual = {'path': relative}
            status = 'missing'
        sources.append({'step': number, 'object': step['object'], 'stage': step['stage'],
                        **actual, 'integrity': status, 'observations': step.get('observations', '')})
    shared = [s['step'] for s in sources if s['object'] == 'scene']
    rows = []
    for item in data['objects']:
        missing = [p for p in item['parts'] if p not in objects]
        rows.append({'id': item['id'], 'parts': item['parts'], 'design': item.get('design'),
                     'reference_ids': item.get('reference_ids', []),
                     'completed': item['completed'],
                     'remaining': [s for s in item['stages'] if s not in item['completed']],
                     'missing_parts': missing,
                     'source_steps': [s['step'] for s in sources if s['object'] == item['id']],
                     'shared_scene_steps': shared})
    from spatial_harness.scene.modeling_workflow import pending
    result = {'schema_version': 1, 'backend': 'blender_python',
              'output_profile': 'editable_geometry', 'objects': rows, 'sources': sources,
              'remaining': pending(data),
              'source_integrity_verified': bool(sources) and all(s['integrity'] == 'verified' for s in sources),
              'declared_parts_present': bool(rows) and not any(r['missing_parts'] for r in rows),
              'geometry_verified': False, 'motion_verified': False,
              'limitations': ['Coverage is against the declared object list, not automatic discovery of every object in the input.',
                              'Sources are ordered edits that may depend on the starting scene, evidence and harness helpers; standalone replay is not verified.',
                              'Script execution and source integrity do not establish reference fidelity or correct motion.']}
    out = ws.path('work/scene-program.json')
    tmp = out.with_suffix('.tmp')
    tmp.write_text(json.dumps(result, ensure_ascii=False, indent=2))
    tmp.replace(out)
    return {'ok': True, 'manifest': 'work/scene-program.json', **result}
