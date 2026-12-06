"""Run with blender -b scene.blend --python-exit-code 1 --python this.py -- plan.json [report.json].

The plan names actor roots, actual ground/support surfaces and solid set roots in the saved scene.
See the skill's Motion clipping reference for fields and the interpretation of incomplete evidence.
"""
import json
import math
import sys
import tempfile
from pathlib import Path

import bpy
import numpy as np
from mathutils import Vector

sys.path.insert(0, str(Path(__file__).resolve().parent))
from previs_intersections import FrameMesh, depth_in_solid


def mesh_members(scene, names):
    members = set()
    for name in names:
        root = scene.objects[name]
        members.update(o.name for o in (root, *root.children_recursive) if o.type == 'MESH')
    return members


def surface_gap(foot, surfaces, up):
    """Smallest signed sole-to-support clearance along gravity on the selected support meshes."""
    evaluated = foot.obj.to_mesh()
    try:
        if evaluated is None or not evaluated.vertices:
            return None
        flat = np.empty(len(evaluated.vertices) * 3, dtype='float32')
        evaluated.vertices.foreach_get('co', flat)
        vertices = foot.to_world(flat.reshape(-1, 3))
    finally:
        foot.obj.to_mesh_clear()
    best = None
    for surface in surfaces:
        surface.build()
        if surface.tree is None:
            continue
        top = np.maximum(surface.lo * up, surface.hi * up).sum()
        margin = max(float(np.linalg.norm(surface.hi - surface.lo)) * .001, 1e-5)
        for xyz in vertices:
            height = float(xyz @ up)
            start = xyz + up * (top + margin - height)
            hit = surface.tree.ray_cast(Vector(start), Vector(-up))[0]
            if hit is None:
                continue
            gap = height - float(np.asarray(hit) @ up)
            if best is None or gap < best[0]:
                best = (gap, foot.name, surface.name)
    return best


def contains_frame(intervals, index):
    return any(first <= index <= last for first, last in intervals)


def mesh_at(obj, deps, owner, cache):
    mesh = FrameMesh(obj, deps, owner, False, obj.get('pooh_previs_part'))
    # A modifier, armature, shape key or animated mesh datablock can deform a mesh
    # without changing its world transform.
    rigid = not (obj.modifiers or obj.data.shape_keys or obj.data.animation_data)
    previous = cache.get(obj.name)
    if rigid and previous is not None and np.array_equal(mesh.matrix, previous.matrix):
        return previous
    if rigid:
        cache[obj.name] = mesh
    return mesh


def run(plan):
    scene = bpy.context.scene
    frames = plan['frames']
    subjects = plan['subjects']
    if not frames or not subjects:
        raise ValueError('Provide original frame times and the roster of moving subjects.')
    if any(not math.isfinite(f['pts']) for f in frames) or any(
            b['pts'] <= a['pts'] or b['source_index'] <= a['source_index'] for a, b in zip(frames, frames[1:])):
        raise ValueError('Source frame indices and presentation times must increase.')
    rate = scene.render.fps / scene.render.fps_base
    seconds0 = plan.get('origin_seconds', frames[0]['pts'])
    first = plan.get('frame_at_origin', 0)
    expected = plan.get('source_frame_count')
    indices = [f['source_index'] for f in frames]
    covers_ends = expected is not None and indices[0] == 0 and indices[-1] == expected-1
    largest_step = max((b['pts']-a['pts'] for a,b in zip(frames,frames[1:])), default=0.)
    every_source_frame = covers_ends and len(frames) == expected
    dense = covers_ends and (every_source_frame or largest_step <= .100001)
    metres = plan.get('metres_per_unit')
    if metres is not None and (not math.isfinite(metres) or metres <= 0 or not plan.get('scale_basis')):
        raise ValueError('A metric conversion needs a positive finite scale and its basis.')
    up = np.asarray(plan.get('up_world', [0, 0, 1]), dtype=float)
    if up.shape != (3,) or not np.isfinite(up).all() or np.linalg.norm(up) < 1e-9:
        raise ValueError('Provide a finite gravity-up vector in Blender world coordinates.')
    up /= np.linalg.norm(up)
    members = {name: mesh_members(scene, [name]) for name in subjects}
    solids = mesh_members(scene, plan['solids'])
    feet = {}
    supports = {}
    for name, spec in subjects.items():
        if not members[name] or members[name] & solids:
            raise ValueError(f'Empty or overlapping actor/set membership for {name}')
        feet[name] = set(spec.get('feet', []))
        supports[name] = set(spec.get('supports', plan.get('supports', [])))
        if not feet[name] <= members[name] or not supports[name] <= solids:
            raise ValueError(f'Feet must belong to {name} and support meshes must belong to the set.')
        for state in ('grounded', 'airborne'):
            for left, right in spec.get(state, []):
                if right < left:
                    raise ValueError(f'Invalid {state} source-frame interval for {name}')
    if sum(map(len, members.values())) != len(set.union(*members.values())):
        raise ValueError('Actor roots share mesh members')
    cache = {}
    rows = []
    failures = 0
    complete = bool(metres and solids and dense)
    for f in frames:
        i = f['source_index']
        t = first + (f['pts'] - seconds0) * rate
        if abs(t-round(t)) < .0001:
            t = round(t)
        row = dict(source_index=i, pts=f['pts'], blender_frame=t, actors={})
        rows.append(row)
        if t < scene.frame_start or t > scene.frame_end:
            row['status'] = 'outside_authored_timeline'
            complete = False
            continue
        scene.frame_set(math.floor(t), subframe=t-math.floor(t))
        deps = bpy.context.evaluated_depsgraph_get()
        def visible(name):
            return not scene.objects[name].evaluated_get(deps).hide_render
        fixed = {n: mesh_at(scene.objects[n], deps, n, cache) for n in sorted(solids) if visible(n)}
        set_parts = list(fixed.values())
        lower = np.asarray([m.lo for m in set_parts]).reshape(-1, 3)
        upper = np.asarray([m.hi for m in set_parts]).reshape(-1, 3)
        for name, spec in subjects.items():
            grounded = contains_frame(spec.get('grounded', []), i)
            airborne = contains_frame(spec.get('airborne', []), i)
            if grounded and airborne:
                raise ValueError(f'Contradictory support phase for {name} at {i}')
            parts = [mesh_at(scene.objects[n], deps, name, cache) for n in sorted(members[name])
                     if visible(n) and not n.endswith(('__head_bar','__chest_bar'))
                     and scene.objects[n].get('pooh_previs_part') not in ('head_bar','chest_bar')]
            hits, unresolved, foot_gaps = [], [], []
            relevant_supports = [fixed[n] for n in sorted(supports[name]) if n in fixed]
            for part in parts:
                eps = max(1e-9, float(np.linalg.norm(part.hi - part.lo)) * 1e-6)
                overlaps = np.minimum(part.hi, upper) - np.maximum(part.lo, lower)
                for j in np.flatnonzero(np.all(overlaps >= -eps, axis=1)):
                    solid = set_parts[j]
                    part.build()
                    solid.build()
                    if part.tree is None or solid.tree is None:
                        unresolved.append([part.name, solid.name, 'no_surface'])
                        continue
                    if not solid.closed:
                        if part.tree.overlap(solid.tree):
                            unresolved.append([part.name, solid.name, 'open_set_surface'])
                        continue
                    if np.any(overlaps[j] <= eps):
                        continue
                    depth = depth_in_solid(part, solid, eps, .02/metres if metres else eps)
                    if depth > eps:
                        findings = {'part':part.name,'object':solid.name,'kind':'inside_solid',
                                    'depth_units':depth,'status':'scale_unknown'}
                        if metres:
                            d = depth*metres
                            findings.update(depth_m=d,status='fail' if d > .02 + eps*metres else 'within_tolerance')
                        hits.append(findings)
                    elif part.tree.overlap(solid.tree):
                        unresolved.append([part.name, solid.name, 'surface_contact_depth_unresolved'])
                if part.name in feet[name]:
                    gap = surface_gap(part, relevant_supports, up)
                    if gap is not None:
                        foot_gaps.append(gap)
            visible_feet = feet[name].intersection(p.name for p in parts)
            full_support = bool(feet[name]) and len(foot_gaps) == len(feet[name])
            if foot_gaps:
                gap, part, support = min(foot_gaps)
                foot = dict(part=part, object=support, clearance_units=gap, status='scale_unknown')
                if metres:
                    d = gap*metres
                    status = 'within_tolerance'
                    if d < -.03 - 1e-7:
                        status = 'fail_below_support'
                    elif not full_support:
                        status = 'incomplete_foot_support'
                    elif d > .05 + 1e-7:
                        status = 'fail_floating' if grounded else ('airborne' if airborne else 'support_phase_unknown')
                    foot.update(clearance_m=d,status=status)
            else:
                foot = {'status':'no_support_hit' if visible_feet else 'no_identified_visible_feet'}
            issues = sum(h['status']=='fail' for h in hits) + int(foot['status'].startswith('fail'))
            failures += issues
            complete &= bool(parts and fixed and not unresolved and full_support and
                             foot['status'] not in ('support_phase_unknown','scale_unknown'))
            row['actors'][name] = dict(visible_parts=len(parts),phase='grounded' if grounded else ('airborne' if airborne else 'unknown'),
                                      interiors=hits,unresolved_contacts=unresolved,lowest_foot=foot,
                                      feet_with_support=len(foot_gaps),feet_requested=len(feet[name]))
        row['status'] = 'evaluated'
    return dict(schema='pooh-motion-clipping-v1',blend=bpy.data.filepath,
                thresholds_m={'inside_solid':.02,'floating':.05,'below_support':.03},
                metres_per_unit=metres,scale_basis=plan.get('scale_basis'),up_world=up.tolist(),
                coverage={'source_frame_count':expected,'every_source_frame':every_source_frame,
                          'max_sample_interval_s':largest_step,'covers_both_ends':covers_ends},
                subjects=list(subjects),set_meshes=len(solids),frames=rows,failures=failures,
                status='fail' if failures else ('no_threshold_exceeded_in_samples' if complete else 'unverified'),
                method='Evaluated mesh interior samples and selected support-surface rays at supplied source PTS. Depth is a lower bound. Open surfaces, between-frame crossings, and unestablished scale or support can remain unresolved.')


if __name__ == '__main__':
    args = sys.argv[sys.argv.index('--')+1:]
    report = run(json.loads(Path(args[0]).read_text()))
    target = Path(args[1]) if len(args)>1 else Path(bpy.data.filepath).with_name('motion-clipping.json')
    with tempfile.NamedTemporaryFile(mode='w',dir=target.parent,delete=False) as temporary:
        json.dump(report,temporary,ensure_ascii=False,allow_nan=False)
    Path(temporary.name).replace(target)
    print('Motion clipping', report['status'], 'frames', len(report['frames']), 'failures', report['failures'])
