"""Check the procedural white-model people in the active exported glTF scene."""
import json
import numpy as np

from spatial_harness.paths import skill_root
from spatial_harness.previs.previs_wardrobe_sanity import BODY


def source_has_people(ws):
    manifest = ws.path('evidence/reconstruction/manifest.json')
    if not manifest.is_file():
        return False
    for obj in json.loads(manifest.read_text()).get('objects', []):
        hint = obj.get('planning_hint') or {}
        if hint.get('independent_asset') is False or hint.get('purpose') == 'temporary_occluder':
            continue
        labels = {str(x).strip().casefold() for x in (obj.get('label'), hint.get('sam_prompt'))}
        frames = obj.get('frames') or []
        if frames and (labels & {'person', 'people', 'human', '人', '人物'} or any(f.get('pose') for f in frames)):
            return True
    return False


def _proportions(doc, accessor, world, root, parts, reference, name):
    """Measure extents along each part's own axes. Rotating a posed limb preserves its lengths."""
    nodes = doc['nodes']
    measurements = []
    for part, matches in parts.items():
        spec = reference.get(part.removesuffix('_L').removesuffix('_R'))
        if spec is None:
            continue
        for i, _ in matches:
            bounds = []
            for primitive in doc['meshes'][nodes[i]['mesh']]['primitives']:
                position = primitive['attributes'].get('POSITION')
                if position is None:
                    continue
                acc = doc['accessors'][position]
                if 'min' in acc and 'max' in acc:
                    bounds.append((acc['min'], acc['max']))
                elif acc.get('count', 0):
                    points = accessor(position)
                    bounds.append((points.min(axis=0), points.max(axis=0)))
            if bounds:
                lo, hi = np.asarray(bounds).transpose(1, 0, 2)
                extent = (hi.max(axis=0) - lo.min(axis=0)) * np.linalg.norm(world[i][:3, :3], axis=0)
                # glTF X,Y,Z correspond to Blender width, height, depth.
                measurements.append((part, extent[[0, 2, 1]], np.asarray(spec)))
    if not measurements:
        return []
    height = nodes[root]['extras'].get('pooh_person_height')
    if type(height) in (int, float) and np.isfinite(height) and height > 0:
        height *= np.linalg.norm(world[root][:3, 1])
    else:
        # Legacy carriers lack the build height. A median across dimensions gives a scale-independent baseline.
        height = np.median([actual / spec for _, actual, spec in measurements])
    if height <= 0:
        return []
    deviations = []
    for part, actual, spec in measurements:
        for axis, value, expected in zip(('width', 'depth', 'height'), actual, height * spec):
            ratio = float(value / expected)
            if ratio > 1.300001 or ratio < 1 / 1.300001:
                deviations.append({'part': part, 'axis': axis, 'actual': float(value), 'expected': float(expected),
                                   'ratio': round(ratio, 4)})
    if not deviations:
        return []
    axes = {'width': '宽', 'depth': '厚', 'height': '高'}
    details = '、'.join(f"{d['part']} {axes[d['axis']]}为标准的 {d['ratio']:.2f} 倍" for d in deviations)
    return [{'type': 'person_proportions', 'objects': [name], 'actor': name, 'deviations': deviations,
             'text': f'「{name}」人偶比例偏差：' + details}]


def check_people(doc, expected=False, *, accessor=None, world=None):
    nodes = doc.get('nodes', [])
    people = {}

    def visit(i, owner=None, parent=None):
        node = nodes[i]
        meta = node.get('extras') or {}
        if meta.get('pooh_actor'):
            owner = i
            people[i] = {}
        elif owner is not None and 'mesh' in node:
            part = meta.get('pooh_previs_part')
            if not part:
                prefix = nodes[owner].get('name', '').removesuffix('__carrier') + '__'
                name = node.get('name', '')
                if name.startswith(prefix):
                    part = name[len(prefix):]
            if part:
                people[owner].setdefault(part, []).append((i, parent))
        for child in node.get('children', []):
            visit(child, owner, i)

    for root in doc['scenes'][doc.get('scene', 0)].get('nodes', []):
        visit(root)
    if not people and expected:
        return [{'type': 'missing_previs_actor', 'objects': [],
                 'text': '输入有人物分割，白模中没有可识别的标准人偶。请核对是否需要建人，并在导出时保留自定义属性。'}]

    issues = []
    standards = None
    for root, parts in people.items():
        actor = nodes[root]
        meta = actor['extras']
        # Older actors have tagged parts or prefixed names but no saved tier.
        tier = meta.get('pooh_geometry_tier') or ('full' if 'hips' in parts else 'two' if 'head' in parts else 'one')
        body = {'one': {'chest'}, 'two': {'chest', 'head'}, 'full': BODY}.get(tier)
        name = meta.get('asset_label') or actor.get('name', str(root))
        if accessor is not None and parts and body is not None:
            if standards is None:
                standards = json.loads((skill_root() / 'references/modeling/person-dimensions.json').read_text())
            issues.extend(_proportions(doc, accessor, world, root, parts, standards[tier], name))
        if expected is None:
            continue
        problems = []
        if body is None:
            problems.append('无法识别人物档位')
        else:
            colours = {}
            marks = {part + '_bar': part for part in body & {'chest', 'head'}}
            identity = meta.get('pooh_identity_material') or actor.get('name', '').removesuffix('__carrier') + '__identity'
            for part in sorted(body | marks.keys()):
                matches = parts.get(part, [])
                if len(matches) != 1:
                    problems.append(part + (' 缺失' if not matches else ' 重复'))
                    continue
                i, parent = matches[0]
                wanted = identity
                if part in marks:
                    wanted = 'Previs facing marks'
                    if parent not in {j for j, _ in parts.get(marks[part], [])}:
                        problems.append(part + ' 未随对应部位运动')
                primitives = doc['meshes'][nodes[i]['mesh']].get('primitives', [])
                materials = [doc['materials'][p['material']] for p in primitives if 'material' in p]
                if not materials or len(materials) != len(primitives) or any(m.get('name') != wanted for m in materials):
                    problems.append(part + ' 缺少身份色或朝向标记材质')
                else:
                    pbr = materials[0].get('pbrMetallicRoughness', {})
                    colours[part] = pbr.get('baseColorFactor', [1, 1, 1, 1])[:3]
            for mark, owner in marks.items():
                if mark in colours and owner in colours and colours[mark] == colours[owner]:
                    problems.append(mark + ' 与身体同色，无法区分正面')
        if problems:
            issues.append({'type': 'previs_actor_structure', 'objects': [name],
                           'text': f'「{name}」人物导出检查：' + '、'.join(problems)})
    return issues
