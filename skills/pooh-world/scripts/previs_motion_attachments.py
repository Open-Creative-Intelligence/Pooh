"""Bind loose wardrobe in the imported rest pose and audit evaluated motion in world space."""
import re

import bmesh
import bpy
from mathutils import Vector

import previs_person as person
from previs_motion_scene import bounds, is_ground, meshes


BODY = (*person.BODY, *(f'{segment}_{side}' for segment in person.LIMB for side in ('L', 'R')))
LABELS = (
    (r'hair|fringe|side[ _-]?lock|bangs|\bear\b|wig|头发|发束|刘海|耳朵', ('head',)),
    (r'sheath|scabbard|belt|sash|\bbow\b|waist|刀鞘|带鞘|腰带|腰封', ('hips',)),
    (r'sleeve|cuff|袖', ('upper_arm', 'forearm')),
    (r'trouser|pants|hakama|裤', ('thigh', 'shin')),
    (r'jacket|coat|collar|robe|shirt|tunic|外衣|上衣|衣领', ('chest',)),
)


def parents(obj):
    obj = obj.parent
    while obj is not None:
        yield obj
        obj = obj.parent


def center(obj):
    lo, hi = bounds([obj])
    return (lo + hi) * .5


def overlaps(box, other):
    return all(box[0][i] <= other[1][i] and box[1][i] >= other[0][i] for i in range(3))


def label(obj):
    return obj.name + ' ' + str(obj.get('asset_label', ''))


def wardrobe(root, parts, height, reserved=()):
    """Inventory independently of parenting, before changing the starting silhouette."""
    anatomy = {parts[k]: k for k in BODY}
    box = bounds(anatomy)
    result = {}
    for obj in bpy.context.scene.objects:
        if obj.type != 'MESH' or obj in anatomy or not obj.data.vertices:
            continue
        chain = [obj, *parents(obj)]
        if any(n in reserved for n in chain) or any(n.get('pooh_actor') and n != root for n in chain):
            continue
        owned = root in chain
        if owned:
            chain = chain[:chain.index(root)]
        if any(n in (parts.get('head_bar'), parts.get('chest_bar')) for n in chain):
            continue
        labels = ' '.join(label(n) for n in chain)
        if is_ground(labels):
            continue
        # Keep a sheathed assembly intact, including its grip, guard and end cap.
        owner = next((n for n in reversed(chain) if re.search('sheath|scabbard|刀鞘|带鞘', label(n), re.I)), obj)
        group = next((keys for pattern, keys in LABELS if re.search(pattern, labels, re.I)), ())
        if not owned:
            lo, hi = bounds(meshes(owner) if owner != obj else [obj])
            # Anonymous support planes and stage-sized scenery can touch the actor.
            if (not overlaps((lo, hi), box) or (not group and max(hi - lo) > 2 * height)
                    or (hi.z <= box[0].z + .025 * height and hi.z - lo.z < .08 * height)):
                continue
        anchor = next((anatomy[n] for n in chain if n in anatomy), None)
        if anchor and (not group or obj.get('pooh_worn_segment') == anchor):
            targets = (anchor,)
        else:
            targets = choose_parts(center(obj), group, parts)
        result[obj] = (owner, targets)
    return result


def choose_parts(point, group, parts):
    if len(group) == 1:
        return group
    if not group:
        return (min(BODY, key=lambda k: (point - center(parts[k])).length_squared),)
    # Source labels may use screen-left. Choose the side in the actual rest pose.
    def side_distance(side):
        a, b = (center(parts[f'{k}_{side}']) for k in group)
        axis = b - a
        t = max(0, min(1, (point-a).dot(axis) / max(axis.length_squared, 1e-12)))
        return (point - (a + axis*t)).length_squared
    side = min(('L', 'R'), key=side_distance)
    return tuple(f'{k}_{side}' for k in group)


def parent_at_rest(obj, target):
    matrix = obj.matrix_world.copy()
    obj.parent = target
    obj.matrix_parent_inverse = target.matrix_world.inverted_safe()
    obj.matrix_world = matrix


def cut_section(obj, plane, normal, keep_lower):
    mesh = obj.data.copy()
    bm = bmesh.new()
    try:
        bm.from_mesh(mesh)
        # glTF may duplicate vertices along flat normals and UV seams.
        geom = [*bm.verts, *bm.edges, *bm.faces]
        cut = bmesh.ops.bisect_plane(bm, geom=geom, plane_co=plane, plane_no=normal,
                                     clear_outer=keep_lower, clear_inner=not keep_lower, dist=1e-8)
        edges = [e for e in cut['geom_cut'] if isinstance(e, bmesh.types.BMEdge) and e.is_boundary]
        if edges:
            verts = {v for edge in edges for v in edge.verts}
            tolerance = max((v.co - plane).length for v in verts) * 1e-5
            bmesh.ops.remove_doubles(bm, verts=list(verts), dist=tolerance)
            rim = [e for e in bm.edges if e.is_boundary and
                   all(abs((v.co-plane).dot(normal)) < max(1e-7, tolerance) for v in e.verts)]
            bmesh.ops.holes_fill(bm, edges=rim)
        bm.to_mesh(mesh)
        mesh.update()
    finally:
        bm.free()
    return mesh


def fit_limb(obj, targets, parts, height):
    first, second = (center(parts[k]) for k in targets)
    axis = (second - first).normalized()
    joint = (first + second) * .5
    matrix = obj.matrix_world.copy()
    along = [(matrix @ v.co - joint).dot(axis) for v in obj.data.vertices]
    # A cuff or short trouser section fits on one segment. Long pieces need both.
    if min(along) >= -.04*height or max(along) <= .04*height or not axis.length:
        near = min(targets, key=lambda k: (center(obj) - center(parts[k])).length_squared)
        return [(obj, near)]
    # Two closed, slightly overlapping sections keep the coarse silhouette through a bend.
    inverse = matrix.inverted_safe()
    normal = (matrix.to_3x3().transposed() @ axis).normalized()
    overlap = axis * (.023*height)
    upper = cut_section(obj, inverse @ (joint + overlap), normal, True)
    lower = cut_section(obj, inverse @ (joint - overlap), normal, False)
    distal = obj.copy()
    distal.data = lower
    obj.users_collection[0].objects.link(distal)
    distal.name = f'{obj.name}__{targets[1]}_cloth'
    for key in ('asset_id', 'spatial_id'):
        if key in distal:
            del distal[key]
    obj.data = upper
    return [(obj, targets[0]), (distal, targets[1])]


def garment_sections(obj, targets, parts, height):
    """Recover separate pieces of a joined, morph-animated garment at its fitted pose."""
    if len(targets) != 2 or not obj.data.shape_keys:
        return [(obj, targets)]
    group = tuple(name.rsplit('_', 1)[0] for name in targets)
    trunk = 'chest' if group[0] == 'upper_arm' else 'hips'
    lateral = (center(parts[group[0]+'_R']) - center(parts[group[0]+'_L'])).normalized()
    middle = center(parts[trunk])
    deps = bpy.context.evaluated_depsgraph_get()
    mesh = bpy.data.meshes.new_from_object(obj.evaluated_get(deps), depsgraph=deps)
    bm = bmesh.new()
    try:
        bm.from_mesh(mesh)
        bmesh.ops.remove_doubles(bm, verts=list(bm.verts), dist=1e-8)
        bm.verts.index_update()
        remaining = set(bm.verts)
        buckets = {}
        while remaining:
            stack = [remaining.pop()]
            island = []
            while stack:
                v = stack.pop()
                island.append(v)
                for edge in v.link_edges:
                    other = edge.other_vert(v)
                    if other in remaining:
                        remaining.remove(other)
                        stack.append(other)
            points = [obj.matrix_world @ v.co for v in island]
            mid = sum(points, Vector()) / len(points)
            side = [(pt-middle).dot(lateral) for pt in points]
            central = min(side) < -.035*height and max(side) > .035*height and abs((mid-middle).dot(lateral)) < .075*height
            owner = (trunk,) if central else choose_parts(mid, group, parts)
            buckets.setdefault(owner, set()).update(v.index for v in island)
        if len(buckets) < 2:
            return [(obj, targets)]
        sections = []
        for owner, indices in sorted(buckets.items()):
            piece = bm.copy()
            try:
                bmesh.ops.delete(piece, geom=[v for v in piece.verts if v.index not in indices], context='VERTS')
                data = mesh.copy()
                piece.to_mesh(data)
                data.update()
            finally:
                piece.free()
            section = obj if not sections else obj.copy()
            if section != obj:
                obj.users_collection[0].objects.link(section)
                section.name = f'{obj.name}__{owner[0]}_cloth'
                for key in ('asset_id','spatial_id'):
                    if key in section:
                        del section[key]
            section.data = data
            sections.append((section, owner))
        return sections
    finally:
        bm.free()
        bpy.data.meshes.remove(mesh)


def bind(root, parts, inventory, height):
    expected = {obj.name: targets[0] for obj, (_, targets) in inventory.items()}
    external = set()
    for obj, (owner, _) in inventory.items():
        if root in parents(obj):
            continue
        node = obj
        while node != owner:
            external.add(node)
            node = node.parent
        external.add(owner)

    # An imported mesh can also be the transform parent of unrelated scenery.
    # Keep those children in the set when taking just the mesh onto the actor.
    for obj in external:
        outside = next((p for p in parents(obj) if p not in external), None)
        for child in list(obj.children):
            if child not in external:
                matrix = child.matrix_world.copy()
                child.parent = outside
                child.matrix_world = matrix

    for obj, (owner, targets) in inventory.items():
        if len(targets) == 1 and parts[targets[0]] in parents(obj):
            continue
        if len(targets) == 2:
            for piece, joints in garment_sections(obj, targets, parts, height):
                sections = fit_limb(piece, joints, parts, height) if len(joints) == 2 else [(piece, joints[0])]
                for section, target in sections:
                    parent_at_rest(section, parts[target])
                    section['pooh_worn_segment'] = target
                    expected[section.name] = target
        elif owner.parent != parts[targets[0]]:
            parent_at_rest(owner, parts[targets[0]])
    bpy.context.view_layer.update()
    return {obj.name for obj in external}, expected


def motion_check(scene, parts, expected, height, frames):
    """Compare actual world-space corners, including pure rotations and return-to-start gestures."""
    if not expected:
        return [], {}
    objects = {name: bpy.data.objects[name] for name in expected}
    drivers = {key: parts[key] for key in BODY}
    rest = {}
    travel = {}
    for frame in frames:
        scene.frame_set(frame)
        for obj in (*drivers.values(), *objects.values()):
            points = [obj.matrix_world @ Vector(obj.bound_box[i]) for i in (0, 2, 5, 7)]
            if obj not in rest:
                rest[obj] = points
                travel[obj] = 0.
            else:
                travel[obj] = max(travel[obj], max((a-b).length for a, b in zip(points, rest[obj])))
    details = {}
    stuck = []
    body_moved = max(travel[obj] for obj in drivers.values()) > .001 * height
    for name, key in expected.items():
        moved = travel[objects[name]] / height
        driver = travel[drivers[key]] / height
        details[name] = dict(body_part=key, movement_in_heights=round(moved, 6),
                             body_movement_in_heights=round(driver, 6))
        # A planted limb may legitimately stay still. A loose overlapping mesh may not.
        attached = drivers[key] in parents(objects[name])
        if moved < .0001 and (driver > .001 or (body_moved and not attached)):
            stuck.append(name)
    return sorted(stuck), details
