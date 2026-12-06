"""Native sculpt strokes from a script, on the object's existing mesh (Blender 4.5, background session).

Handles everything references/sculpt/native-sculpt-execution.md requires: 3D-view context, undo initialisation,
brush asset, unified size/strength off, scene-locked radius, turning the object to face the view so the mouse
projection lands on the intended surface, restoring the object afterwards, and measuring what actually changed.

Usage inside a Blender script run by the workbench:

    exec(open('evidence/pooh-skill/scripts/sculpt_strokes.py').read())
    rec = stroke('Palm', [(x, y, z), (x2, y2, z2)], brush='Clay Strips', radius=0.012, strength=0.15)
    rec['moved'], rec['max_displacement'], rec['protected_max_displacement'], rec['ok']

- points: world coordinates on or near the surface, in stroke order (they are snapped to the nearest surface).
- radius: world units. strength: the brush strength (start small, see "Strength is not total displacement").
- direction: 'ADD' / 'SUBTRACT' for brushes that have it (Draw, Clay Strips, Draw Sharp, Inflate, Crease); ignored
  for Grab/Smooth.
- grab_offset: for brush='Grab', a world-space vector the surface is pulled along.
- protect: vertex indices or a vertex group name whose vertices must not move; their maximum displacement is
  reported (and the stroke is undone when it exceeds protect_tolerance).

Returns a record dict. ok is False when nothing moved, the stroke missed the surface, or protected vertices moved;
in that case the mesh is restored to its state before the stroke. Never replace a mesh wholesale to "sculpt" it.

Every stroke is appended to work/sculpt-log.jsonl with total_max_displacement (change since the object's first
stroke in this job) and size (largest dimension). After a sculpt request the workbench checks every selected object:
its total change must reach 2 % of its size, or it must be declared with skip(name, reason) (e.g. painted by
accident). Objects that fail are sent back to you to keep sculpting.
"""
import bpy
import bmesh
from mathutils import Matrix, Vector
from mathutils.bvhtree import BVHTree
from bpy_extras.view3d_utils import location_3d_to_region_2d

# Short names -> Blender 4.5 Essentials sculpt brush assets. Any exact asset name also works.
BRUSHES = {
    'draw': 'Draw', 'draw sharp': 'Draw Sharp', 'clay': 'Clay', 'clay strips': 'Clay Strips', 'clay thumb': 'Clay Thumb',
    'layer': 'Layer', 'inflate': 'Inflate/Deflate', 'blob': 'Blob', 'crease': 'Crease Sharp',
    'crease polish': 'Crease Polish', 'smooth': 'Smooth', 'flatten': 'Flatten/Contrast', 'fill': 'Fill/Deepen',
    'scrape': 'Scrape/Fill', 'pinch': 'Pinch/Magnify', 'grab': 'Grab', 'elastic grab': 'Elastic Grab',
    'snake hook': 'Snake Hook', 'thumb': 'Thumb', 'nudge': 'Nudge', 'pose': 'Pose', 'relax': 'Relax Slide',
}
SCULPT_LOG = []
CURRENT_STAGE = [None]


def stage(name):
    """Label the following strokes (e.g. 'large form', 'volume', 'grooves'); the label is logged with each stroke."""
    CURRENT_STAGE[0] = str(name)


def _view3d():
    screen = bpy.context.screen
    if screen is None:
        raise RuntimeError('No screen in this Blender session; native sculpt needs a 3D view')
    for area in screen.areas:
        if area.type == 'VIEW_3D':
            region = next(r for r in area.regions if r.type == 'WINDOW')
            return area, region, area.spaces.active.region_3d
    raise RuntimeError('No 3D view in this Blender session; native sculpt needs one')


def _evaluated_positions(obj):
    dg = bpy.context.evaluated_depsgraph_get()
    mesh = obj.evaluated_get(dg).to_mesh()
    try:
        return [v.co.copy() for v in mesh.vertices]
    finally:
        obj.evaluated_get(dg).to_mesh_clear()


def _surface(obj):
    bm = bmesh.new()
    bm.from_object(obj, bpy.context.evaluated_depsgraph_get())
    bm.transform(obj.matrix_world)
    tree = BVHTree.FromBMesh(bm)
    bm.faces.ensure_lookup_table()
    centers = [f.calc_center_median() for f in bm.faces]
    bm.free()
    return tree, centers


def _protected(obj, protect):
    if protect is None:
        return []
    if isinstance(protect, str):
        group = obj.vertex_groups.get(protect)
        if group is None:
            raise ValueError(f'No vertex group {protect!r} on {obj.name}')
        return [v.index for v in obj.data.vertices if any(g.group == group.index and g.weight > 0 for g in v.groups)]
    return [int(i) for i in protect]


class _Occluded(Exception):
    pass


def stroke(name, points, brush='Draw', radius=0.01, strength=0.2, direction=None, grab_offset=None,
           protect=None, protect_tolerance=1e-5, samples_per_unit=None):
    obj = bpy.data.objects[name]
    if obj.type != 'MESH':
        raise ValueError(f'{name} is not a mesh')
    if bpy.app.version < (4, 3, 0):
        raise RuntimeError('Native sculpt via brush assets needs Blender 4.3+; report it as unavailable')
    if not points:
        raise ValueError('points must contain at least one world-space position')
    area, region, rv = _view3d()
    scene = bpy.context.scene
    tree, centers = _surface(obj)

    # Snap the path onto the surface.
    snapped, hits = [], []
    for p in points:
        hit = tree.find_nearest(Vector(p))
        if hit[0] is None:
            raise ValueError(f'Point {p} has no nearby surface on {name}')
        # A ray through an exact vertex or edge can slip between faces and the brush then finds no surface:
        # move the point a little into the face it lies on.
        snapped.append(hit[0].lerp(centers[hit[2]], 0.15))
        hits.append(hit)
    mid = sum(snapped, Vector()) / len(snapped)

    # Which way to face the view: the stroke points must be the first surface a view ray meets, or the brush lands
    # on another part of the object (or nowhere). On coarse or thin parts a single face normal can point well away
    # from the surrounding surface, and a normal averaged over a brush wider than the part mixes in its far side, so
    # try both, near-surface averages first, and keep the first orientation from which every point is visible.
    def averaged(reach):
        total = Vector()
        for hit in hits:
            near = tree.find_nearest_range(hit[0], reach) or [hit]
            total += sum((h[1] * max(1.0 - h[3] / reach, 0.05) for h in near), Vector())
        return total
    candidates = [averaged(radius * 0.35), sum((h[1] for h in hits), Vector()), averaged(radius)]
    normal = None
    for candidate in candidates:
        if candidate.length < 1e-9:
            continue
        candidate = candidate.normalized()
        far = 4 * max(obj.dimensions)
        if all((lambda h: h[0] is not None and (h[0] - q).length < 0.3 * radius)(tree.ray_cast(q + candidate * far, -candidate))
               for q in snapped):
            normal = candidate
            break
    occluded = normal is None
    if occluded:
        normal = next((c.normalized() for c in candidates if c.length > 1e-9), Vector((0, 0, 1)))

    grab_in_plane = None
    drag = None
    if grab_offset is not None and Vector(grab_offset).length > 0:
        # Grab-type brushes move the surface along the mouse path in the view plane: drag in small steps, keeping
        # only the part of the offset parallel to the surface (the rest is lost anyway and a path leaving the plane
        # makes the stroke catch nothing).
        off = Vector(grab_offset)
        flat = off - off.project(normal)
        grab_in_plane = flat.length / off.length
        drag = [snapped[0] + flat * (i / 12) for i in range(13)]

    # Turn the object so the stroke area faces the viewer and sits at the view centre.
    forward = rv.view_rotation @ Vector((0, 0, -1))
    rot = normal.rotation_difference(-forward).to_matrix().to_4x4()
    # Also scale it up so the stroke area fills a good part of the view: in a large scene a few-centimetre part
    # covers only a few pixels and the stroke can miss it. Brush radius and displacement are in local units, so the
    # temporary scale does not change the result. (Changing the view instead needs region_3d.update(), which
    # crashes background Blender.)
    extent = max([radius] + [(p - mid).length for p in (drag or snapped)])
    zoom = min(max(rv.view_distance / (6 * extent), 1.0), 1e4)
    place = Matrix.Translation(rv.view_location) @ rot @ Matrix.Scale(zoom, 4) @ Matrix.Translation(-mid)
    original = obj.matrix_world.copy()
    # Restore the exact channels afterwards (writing matrix_world back would re-decompose it with rounding).
    saved = (obj.location.copy(), obj.rotation_mode, obj.rotation_euler.copy(), obj.rotation_quaternion.copy(),
             obj.rotation_axis_angle[:], obj.scale.copy(), obj.matrix_parent_inverse.copy())
    scale = max(original.to_scale()) or 1.0
    protected = _protected(obj, protect)

    prev_active = bpy.context.view_layer.objects.active
    prev_mode = obj.mode
    for o in bpy.context.selected_objects:
        o.select_set(False)
    obj.select_set(True)
    bpy.context.view_layer.objects.active = obj
    before = _evaluated_positions(obj)
    base_before = [v.co.copy() for v in obj.data.vertices]
    record = {'object': name, 'stage': CURRENT_STAGE[0], 'brush': None, 'zoom': zoom, 'grab_in_plane': grab_in_plane, 'radius_world': radius, 'radius_local': radius / scale,
              'strength': strength, 'direction': direction, 'points': [list(map(float, p)) for p in snapped]}
    try:
        obj.matrix_world = place @ original
        bpy.context.view_layer.update()
        with bpy.context.temp_override(area=area, region=region, active_object=obj, object=obj):
            bpy.ops.ed.undo_push(message='pooh sculpt stroke')
            if obj.mode != 'SCULPT':
                bpy.ops.object.mode_set(mode='SCULPT')
            label = BRUSHES.get(brush.lower(), brush)
            try:
                bpy.ops.brush.asset_activate(asset_library_type='ESSENTIALS',
                                             relative_asset_identifier=f'brushes/essentials_brushes-mesh_sculpt.blend/Brush/{label}')
            except RuntimeError:
                raise ValueError(f'Unknown sculpt brush {brush!r}; use one of {sorted(BRUSHES)} or an exact Essentials name')
            ts = bpy.context.tool_settings
            ts.unified_paint_settings.use_unified_size = False
            ts.unified_paint_settings.use_unified_strength = False
            b = ts.sculpt.brush
            record['brush'] = b.name
            b.size = 50
            b.use_locked_size = 'SCENE'
            b.unprojected_radius = radius / scale
            b.strength = strength
            if direction is not None:
                # Brushes name their directions differently (Inflate: INFLATE/DEFLATE, Crease: ...); the RNA enum
                # list is not reliable per brush, so try the equivalents.
                options = {'ADD': ['ADD', 'INFLATE', 'CONTRAST', 'DEEPEN'], 'SUBTRACT': ['SUBTRACT', 'DEFLATE', 'FLATTEN', 'FILL']}
                for candidate in options.get(direction.upper(), [direction.upper()]):
                    try:
                        b.direction = candidate
                        record['direction'] = candidate
                        break
                    except (TypeError, AttributeError):
                        continue
                else:
                    record['direction_ignored'] = f'{b.name} has no direction like {direction!r}'
            placed = [place @ p for p in (drag or snapped)]
            path, misses = [], 0
            for i, p in enumerate(placed):
                mouse = location_3d_to_region_2d(region, rv, p)
                if mouse is None:
                    misses += 1
                    continue
                path.append(dict(name='s', location=p, mouse=mouse, mouse_event=mouse, pressure=1.0, size=b.size,
                                 time=i * 0.04, is_start=(i == 0), x_tilt=0.0, y_tilt=0.0))
            if not path:
                raise RuntimeError('The stroke projects outside the 3D view')
            # Is the start of the stroke the first surface the view ray meets? If another part of the same object is
            # in front of it, the brush would land there (or nowhere): report instead of stroking.
            from bpy_extras.view3d_utils import region_2d_to_origin_3d, region_2d_to_vector_3d
            bm_check = bmesh.new()
            bm_check.from_object(obj, bpy.context.evaluated_depsgraph_get())
            bm_check.transform(obj.matrix_world)
            first = BVHTree.FromBMesh(bm_check).ray_cast(region_2d_to_origin_3d(region, rv, path[0]['mouse']),
                                                          region_2d_to_vector_3d(region, rv, path[0]['mouse']))
            bm_check.free()
            if occluded or first[0] is None or (first[0] - path[0]['location']).length > 0.3 * radius * zoom:
                record['occluded'] = True
                raise _Occluded()
            result = bpy.ops.sculpt.brush_stroke(stroke=path, override_location=True)
            record['operator'] = sorted(result)
            record['projection_misses'] = misses
            bpy.ops.object.mode_set(mode='OBJECT')
    except _Occluded:
        pass
    finally:
        if obj.mode != 'OBJECT':
            with bpy.context.temp_override(area=area, region=region, active_object=obj, object=obj):
                bpy.ops.object.mode_set(mode='OBJECT')
        (obj.location, obj.rotation_mode, obj.rotation_euler, obj.rotation_quaternion, obj.rotation_axis_angle,
         obj.scale, obj.matrix_parent_inverse) = saved
        bpy.context.view_layer.update()
        if prev_active is not None:
            bpy.context.view_layer.objects.active = prev_active

    after = _evaluated_positions(obj)
    world = original.to_3x3()
    if len(after) == len(before):
        disp = [(world @ (a - b)).length for a, b in zip(after, before)]
    else:  # topology changed (dyntopo/remesh): compare the base mesh only
        disp = [(world @ (v.co - b)).length for v, b in zip(obj.data.vertices, base_before)]
        record['note'] = 'vertex count changed; displacement measured on the base mesh'
    moved = [d for d in disp if d > 1e-7]
    record['moved'] = len(moved)
    record['max_displacement'] = max(moved, default=0.0)
    record['mean_displacement'] = sum(moved) / len(moved) if moved else 0.0
    record['protected_max_displacement'] = max((disp[i] for i in protected if i < len(disp)), default=0.0)
    problems = []
    if record.get('occluded'):
        problems.append('stroke start is hidden behind another part of this object '
                        'pick a point on a more open part of the surface')
    elif not moved:
        problems.append('nothing moved: check the radius, strength and that the points are on the visible surface')
    if grab_in_plane is not None and grab_in_plane < 0.35:
        problems.append('grab_offset runs mostly along the surface normal at the stroke point (Grab drags in the '
                        'view plane): stroke from a point whose surface is parallel to the pull, or use draw/inflate')
    if record['protected_max_displacement'] > protect_tolerance:
        problems.append('protected vertices moved')
    record['ok'] = not problems
    record['problems'] = problems
    if 'protected vertices moved' in problems and len(base_before) == len(obj.data.vertices):
        for v, co in zip(obj.data.vertices, base_before):  # undo the stroke on the base mesh
            v.co = co
        obj.data.update()
        record['reverted'] = True
        if any(m.type == 'MULTIRES' for m in obj.modifiers):
            record['note'] = 'Multires displacement is not reverted by restoring base vertices; roll back the checkpoint'
    # Total change of this object since its first stroke in this job: the workbench checks it after the job.
    if record.get('reverted'):
        after = _evaluated_positions(obj)
    record['size'] = max(obj.dimensions)
    record['total_max_displacement'] = _total_change(obj, before, after, world)
    SCULPT_LOG.append(record)
    _log(record)
    print('SCULPT', record['object'], record['brush'], 'moved', record['moved'],
          'max %.5f' % record['max_displacement'], 'total %.5f / size %.4f' % (record['total_max_displacement'], record['size']),
          'ok' if record['ok'] else problems)
    return record


LOG_PATH = 'work/sculpt-log.jsonl'
BASELINE_DIR = 'work/sculpt-baseline'


def _log(entry):
    import json, os
    os.makedirs(os.path.dirname(LOG_PATH), exist_ok=True)
    keep = {k: v for k, v in entry.items() if k != 'points'}
    with open(LOG_PATH, 'a') as f:
        f.write(json.dumps(keep, default=float) + '\n')


def _total_change(obj, before, after, world):
    """Largest world-space change of any vertex since the object's first stroke in this job."""
    import json, os, re
    os.makedirs(BASELINE_DIR, exist_ok=True)
    path = os.path.join(BASELINE_DIR, re.sub(r'[^0-9A-Za-z_-]', '_', obj.name) + '.json')
    if not os.path.exists(path):  # first stroke on this object: its state before the stroke is the baseline
        with open(path, 'w') as f:
            json.dump({'object': obj.name, 'co': [round(c, 7) for v in before for c in v]}, f)
    with open(path) as f:
        flat = json.load(f)['co']
    if len(flat) != 3 * len(after):
        return max((r.get('max_displacement', 0.0) for r in SCULPT_LOG if r['object'] == obj.name), default=0.0)
    return max(((world @ (a - Vector(flat[3 * i:3 * i + 3]))).length for i, a in enumerate(after)), default=0.0)


def skip(name, reason):
    """Declare a selected object deliberately left unsculpted (e.g. painted by accident); shown to the user."""
    if not reason or not str(reason).strip():
        raise ValueError('skip needs a reason the user can read')
    entry = {'object': name, 'skipped': True, 'reason': str(reason)[:300]}
    _log(entry)
    print('SCULPT SKIP', name, reason)
    return entry
