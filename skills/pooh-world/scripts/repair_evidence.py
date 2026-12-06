"""Validate recorded geometry-repair evidence, not perceptual quality or provenance."""
import hashlib
import json
from pathlib import Path


def required_text(data, key):
    value = data.get(key)
    if not isinstance(value, str) or not value.strip():
        raise ValueError('Repair needs nonempty ' + key)
    return value


def validate_repair(repair):
    if not isinstance(repair, dict):
        raise ValueError('geometry_repair requires repair evidence')
    phase = repair.get('phase')
    if phase not in {'proposed', 'executed', 'reviewed_improved', 'reviewed_rejected'}:
        raise ValueError('Invalid repair phase')
    for key in ('id', 'problem', 'operation'):
        required_text(repair, key)
    targets = repair.get('targets')
    if not isinstance(targets, list) or not targets or any(not isinstance(x, str) or not x for x in targets):
        raise ValueError('Repair needs target object names')
    paths = []

    def artifact(key):
        p = Path(required_text(repair, key))
        if not p.is_absolute() or not p.is_file() or not p.stat().st_size:
            raise ValueError('Missing/nonempty absolute repair artifact: ' + key)
        paths.append(str(p))
        return p

    frames = []

    def objects(key):
        data = json.loads(artifact(key).read_text())
        if data.get('schema') != 'pooh-geometry-snapshot-v1':
            raise ValueError('Unsupported geometry snapshot')
        if type(data.get('frame')) is not int:
            raise ValueError('Snapshot requires integer frame')
        frames.append(data['frame'])
        rows = data.get('objects')
        if not isinstance(rows, dict):
            raise ValueError('Snapshot needs objects')
        for name, row in rows.items():
            if not isinstance(row, dict) or any(not isinstance(row.get(k), str) or len(row[k]) != 64 or any(c not in '0123456789abcdef' for c in row[k]) for k in ('mesh_sha256', 'world_matrix_sha256')):
                raise ValueError('Invalid geometry fingerprint: ' + name)
        return rows

    artifact('reference_image')
    if phase == 'proposed':
        return {'phase': phase, 'changed_targets': [], 'quality_verified_automatically': False}, paths
    for key in ('implementation', 'execution_log', 'candidate_asset'):
        artifact(key)
    before, after = objects('before_geometry'), objects('after_geometry')
    if frames[0] != frames[1]:
        raise ValueError('Geometry snapshots must use the same frame')
    for name in targets:
        if name not in before and name not in after:
            raise ValueError('Unknown repair target: ' + name)
    changed = [name for name in targets if before.get(name) != after.get(name)]
    if not changed:
        raise ValueError('No target geometry or transform change; record an attempt, not an executed repair')
    protected = repair.get('protected_objects', [])
    if not isinstance(protected, list) or any(not isinstance(n, str) for n in protected):
        raise ValueError('Invalid protected_objects')
    violations = [n for n in protected if n not in before or n not in after or before[n] != after[n]]
    if phase == 'reviewed_improved' and violations:
        raise ValueError('Protected geometry changed: ' + ', '.join(violations))
    if phase.startswith('reviewed_'):
        a, b = artifact('before_render'), artifact('after_render')
        if phase == 'reviewed_improved' and hashlib.sha256(a.read_bytes()).digest() == hashlib.sha256(b.read_bytes()).digest():
            raise ValueError('Comparison renders are identical; no visible improvement evidence')
        config = json.loads(artifact('render_conditions').read_text())
        if not isinstance(config.get('before'), dict) or config.get('before') != config.get('after'):
            raise ValueError('Before/after render conditions must match')
        for key in ('camera', 'lighting', 'resolution', 'frame', 'shading'):
            if key not in config['before']:
                raise ValueError('Render conditions missing ' + key)
        review = repair.get('review', {})
        if review.get('by') not in {'agent', 'human'}:
            raise ValueError('Review needs agent or human attribution')
        for key in ('reason', 'regression_check'):
            required_text(review, key)
        expected = 'accept' if phase == 'reviewed_improved' else 'reject'
        if review.get('decision') != expected:
            raise ValueError('Review decision does not match phase')
    return {'phase': phase, 'changed_targets': changed, 'protected_violations': violations,
            'quality_verified_automatically': False,
            'scope': 'Evidence completeness and recorded geometry differences; review is attributed, not machine-proven quality.'}, paths
