"""Build the standard Pooh previs person in Blender from procedural geometry.

    import previs_person as pp
    parts = pp.build('p0-o0', height=1.75, index=0)          # index picks the identity colour: 0 blue, 1 red, ...
    pp.stand(parts, height=1.75, at=(0, 0, 0), facing_deg=0)  # an upright rest pose; then pose/animate the parts
    # Use the unchanged path returned by measure_video_actor_poses, relative to the job workspace.
    result = pp.follow(parts, report_path, "p0-o0", bpy.data.objects["Video source"])
    print(result["sources"], result["limb_frames"])  # keyed SAM 3D Body and MediaPipe 3D observations

Parts (all children of `<prefix>__carrier`, an empty you place or parent to a root): hips, chest, head (egg),
upper_arm_L/R, forearm_L/R, hand_L/R (egg), thigh_L/R, shin_L/R, foot_L/R, plus the facing marks chest_bar (child of
chest) and head_bar (child of head) on the front (+Y of the part). Sizes are fractions of the requested height.
Materials: `<prefix>__identity` (one saturated colour per person), `Previs facing marks`, and `Previs props gold` for what
the person holds (see prop()). Blender is Z up; the person faces +Y before stand() turns it.
"""
import json
import math
from pathlib import Path

import bpy

# Stable initial identity colours in actor-index order.
COLOURS = [(.04, .30, .92), (.93, .12, .055), (.05, .62, .20), (.52, .16, .86), (.00, .62, .70), (.88, .10, .58)]
MARKS = (.94, .94, .94)
GOLD = (.97, .64, .045)

# Width, depth and height in fractions of the upright figure's height, shared with the GLB audit.
DIMENSIONS = json.loads((Path(__file__).resolve().parents[1] / 'references/modeling/person-dimensions.json').read_text())
BODY = {name: tuple(DIMENSIONS['full'][name]) for name in ('hips', 'chest', 'head')}
LIMB = {name: tuple(dims) for name, dims in DIMENSIONS['full'].items() if name not in BODY}
BARS = {'chest_bar': ('chest', (.19, .010, .031), .078, .054), 'head_bar': ('head', (.10, .023, .021), .058, .017)}
EGGS = {'head', 'hand'}


def material(name, rgb):
    m = bpy.data.materials.get(name) or bpy.data.materials.new(name)
    m.diffuse_color = (*rgb, 1)
    m.use_nodes = True
    m.node_tree.nodes.get('Principled BSDF').inputs['Base Color'].default_value = (*rgb, 1)
    return m


def _block(name, dims, mat, parent, egg=False):
    if egg:
        bpy.ops.mesh.primitive_uv_sphere_add(segments=12, ring_count=8, radius=.5)
    else:
        bpy.ops.mesh.primitive_cube_add(size=1)
    o = bpy.context.object
    o.name = name
    o.data.name = name
    for v in o.data.vertices:
        for i, d in enumerate(dims):
            v.co[i] *= d
    o.data.materials.append(mat)
    o.parent = parent
    return o


def choose_representation(requested='auto', *, action=None, crowd=False, frame_fraction=None):
    """frame_fraction is projected person height divided by shot height."""
    if requested not in ('auto', 'one', 'two', 'full'):
        raise ValueError('Unknown person representation')
    if requested != 'auto':
        return requested
    if action not in (None, 'stand', 'walk', 'mix') or (frame_fraction is not None and frame_fraction >= .35):
        return 'full'
    if crowd and (frame_fraction is None or frame_fraction <= .12):
        return 'one'
    return 'two' if crowd or action in ('stand', 'walk') else 'full'


def build(prefix, height=1.75, index=0, parent=None, *, representation='auto', action=None, crowd=False, frame_fraction=None):
    """Set height in scene units from a scale reference. Preserve part sizes and scale only the whole figure uniformly."""
    H = float(height)
    if not math.isfinite(H) or H <= 0:
        raise ValueError('Person height must be positive and finite in reconstruction units')
    ident = material(f'{prefix}__identity', COLOURS[index % len(COLOURS)])
    marks = material('Previs facing marks', MARKS)
    carrier = bpy.data.objects.new(f'{prefix}__carrier', None)
    bpy.context.scene.collection.objects.link(carrier)
    carrier.parent = parent
    carrier['asset_label'] = prefix          # the director stage selects a person as one thing
    carrier['pooh_actor'] = True
    # The human-readable display label can change independently of the paint or track ID.
    carrier['pooh_identity_material'] = ident.name
    tier = choose_representation(representation, action=action, crowd=crowd, frame_fraction=frame_fraction)
    carrier['pooh_representation'] = representation
    carrier['pooh_geometry_tier'] = tier
    carrier['pooh_person_height'] = H
    carrier['pooh_follow_source_indices'] = '[]'
    carrier['pooh_crowd_member'] = crowd
    if action is not None:
        carrier['pooh_action'] = action
    parts = {'carrier': carrier}
    if tier == 'one':
        bpy.ops.mesh.primitive_cylinder_add(vertices=16, radius=DIMENSIONS['one']['chest'][0]*H/2, depth=H)
        chest = bpy.context.object
        chest.name = f'{prefix}__chest'
        chest.parent = carrier
        chest.data.materials.append(ident)
        parts['chest'] = chest
    body = {'full': BODY, 'two': DIMENSIONS['two'], 'one': {}}[tier]
    for n, d in body.items():
        parts[n] = _block(f'{prefix}__{n}', tuple(H * x for x in d), ident, carrier, n in EGGS)
    for side in ('L', 'R') if tier == 'full' else ():
        for n, d in LIMB.items():
            parts[f'{n}_{side}'] = _block(f'{prefix}__{n}_{side}', tuple(H * x for x in d), ident, carrier, n in EGGS)
    for n, (on, d, forward, up) in BARS.items():
        if on not in parts:
            continue
        if tier != 'full':
            forward = (.14 if tier == 'one' else .095) if on == 'chest' else .080
            up = .22 if on == 'chest' else 0
        bar = _block(f'{prefix}__{n}', tuple(H * x for x in d), marks, parts[on])
        bar.location = (0, H * forward, H * up)   # on the front of the chest / head, fixed to it
        parts[n] = bar
    for name, obj in parts.items():
        if name != 'carrier':
            obj['pooh_previs_part'] = name
    return parts


def prop(prefix, name, dims, holder):
    """Something the person holds, in gold, parented to a part (usually a hand); dims in metres."""
    obj = _block(f'{prefix}__{name}', dims, material('Previs props gold', GOLD), holder)
    obj['asset_label'] = name
    root = holder
    while root and not root.get('pooh_actor'):
        root = root.parent
    if root and holder.get('pooh_previs_part') in ('hand_L','hand_R'):
        obj['pooh_held_by'] = root.name
        obj['pooh_held_hand'] = holder['pooh_previs_part']
    return obj


def stand(parts, height=1.75, at=(0, 0, 0), facing_deg=0.0):
    """An upright rest pose with the feet on z = at[2], facing +Y turned by facing_deg about Z."""
    H = float(height)
    c = parts['carrier']
    c.location = at
    c.rotation_euler = (0, 0, math.radians(facing_deg))
    if 'hips' not in parts:
        parts['chest'].location.z = H*(.405 if 'head' in parts else .5)
        if 'head' in parts:
            parts['head'].location.z = H*.905
        return parts
    hip = H * .52
    parts['hips'].location = (0, 0, hip)
    parts['chest'].location = (0, 0, hip + H * .235)
    parts['head'].location = (0, 0, hip + H * .421)
    shoulder_z = hip + H * .235 + H * .295 / 2 - H * .03
    for side, s in (('L', -1), ('R', 1)):
        x_arm = s * (H * .272 / 2 + H * .075 / 2)
        z = shoulder_z
        for n in ('upper_arm', 'forearm', 'hand'):
            length = H * LIMB[n][2]
            parts[f'{n}_{side}'].location = (x_arm, 0, z - length / 2)
            z -= length
        x_leg = s * H * .06
        z = hip - H * .15 / 2
        for n in ('thigh', 'shin'):
            length = H * LIMB[n][2]
            parts[f'{n}_{side}'].location = (x_leg, 0, z - length / 2)
            z -= length
        parts[f'foot_{side}'].location = (x_leg, H * .04, H * LIMB['foot'][2] / 2)
    return parts


# ---- following observed poses (measure_video_actor_poses) -------------------------------------------------------
# Limb chains from their joint, in order; each block's long axis is local -Z from its proximal end (feet: local +Y).
CHAINS = {side: {'arm': ('upper_arm', 'forearm', 'hand'), 'leg': ('thigh', 'shin', 'foot')} for side in ('L', 'R')}


def _frame_basis(front, up):
    """Rotation whose local +Y is front and +Z is up (right-handed, X = person's right). None when degenerate."""
    from mathutils import Matrix
    f = front.normalized()
    u = up - f * up.dot(f)
    if u.length < 1e-6:
        return None
    u.normalize()
    r = f.cross(u)
    return Matrix((r, f, u)).transposed()


def _along(direction, front):
    """Rotation taking local -Z onto direction, with local +Y kept as near to the body's front as possible."""
    from mathutils import Matrix, Vector
    z = -direction.normalized()
    y = front - z * front.dot(z)
    if y.length < 1e-4:
        y = Vector((0, 0, 1)) - z * z.z
    y.normalize()
    return Matrix((y.cross(z), y, z)).transposed()


def _fitted_pose(parts):
    """Capture an animated mannequin's existing sockets and directions in carrier space before writing keys."""
    from mathutils import Vector
    chest = parts['chest']
    basis = chest.matrix_basis.to_quaternion().to_matrix()
    sockets, directions = {}, {}
    for side in CHAINS:
        upper = parts[f'upper_arm_{side}']
        top = max(corner[2] for corner in upper.bound_box)
        sockets[side] = upper.matrix_basis @ Vector((0, 0, top))
        for chain in CHAINS[side].values():
            for segment in chain:
                key = f'{segment}_{side}'
                obj = parts[key]
                if obj.animation_data and obj.animation_data.action:
                    axis = (0, 1, 0) if segment == 'foot' else (0, 0, -1)
                    directions[key] = obj.matrix_basis.to_quaternion() @ Vector(axis)
    return dict(chest=chest.location.copy(), basis=basis, sockets=sockets, directions=directions,
                hips=parts['hips'].matrix_basis.to_quaternion().to_matrix(), head=parts['head'].location.copy(),
                head_basis=parts['head'].matrix_basis.to_quaternion().to_matrix())


def _shoulder_roll(prior, camera_from_carrier, target, perspective):
    """Roll the fitted trunk by the observed image-line change, keeping its existing facing and anchor."""
    from mathutils import Matrix, Vector
    if target is None:
        return Matrix.Identity(3)
    projected = []
    for side in ('L', 'R'):
        p = camera_from_carrier @ prior['sockets'][side]
        if perspective and p.z >= -1e-6:
            return Matrix.Identity(3)
        projected.append(Vector((p.x, -p.y)) / (-p.z if perspective else 1))
    line = projected[1] - projected[0]
    if line.length < 1e-6:
        return Matrix.Identity(3)
    angle = math.atan2(target[1], target[0]) - math.atan2(line.y, line.x)
    angle = (angle + math.pi / 2) % math.pi - math.pi / 2
    axis = camera_from_carrier.to_3x3().inverted() @ Vector((0, 0, -1))
    return Matrix.Rotation(angle, 3, axis.normalized())


def follow(parts, report_path, track, camera, *, sources=('sam3d_body', 'mediapipe_3d'),
           frame_of=lambda i: i + 1, every=1, height=None):
    """Key a full figure from a measure_video_actor_poses file in the job workspace.

    Directions are taken in that frame's OpenCV camera and placed through
    `camera` (the scene's source camera at the same frame), so the scene's own axes and units are used. The carrier keeps
    its position and turn (set those from routes); hips stay where stand() put them; chest, head and every limb segment
    are placed joint to joint and keyed. The report selects SAM 3D Body first on each frame, with MediaPipe 3D as
    fallback. Only selected 3D sources are eligible. Returns keyed indices, skipped count and source and limb counts.
    """
    import hashlib
    import json
    import os
    from pathlib import Path
    from mathutils import Matrix, Vector
    if 'upper_arm_L' not in parts:
        raise ValueError('follow() needs a full figure: build(..., representation="full")')
    if not isinstance(report_path, (str, Path)):
        raise ValueError('Pass the original pose report file path returned by measure_video_actor_poses')
    path = Path(report_path)
    token = path.stem.removeprefix('poses-')
    if (path.parent.name != 'motion-observations' or path.name != f'poses-{token}.json'
            or len(token) not in (32, 64) or any(c not in '0123456789abcdef' for c in token)):
        raise ValueError('Pass the original measure_video_actor_poses report path')
    raw = path.read_bytes()
    digest = hashlib.sha256(raw).hexdigest()
    if len(token) == 64 and path.stem != 'poses-' + digest:
        raise ValueError('Pose report checksum mismatch')
    frames = json.loads(raw)['frames'][track]
    counts = {f'{name}_{side}': 0 for side, chains in CHAINS.items() for chain in chains.values() for name in chain}
    sam_counts = dict.fromkeys(counts, 0)
    carrier = parts['carrier']
    H = float(height or carrier.get('pooh_person_height', 1.75))
    scene = bpy.context.scene
    cv_to_blender_cam = Matrix(((1, 0, 0), (0, -1, 0), (0, 0, -1)))   # OpenCV camera axes -> Blender camera axes
    allowed = {'sam3d_body', 'mediapipe_3d'}.intersection(sources)
    source_counts = {}
    support_history = json.loads(carrier.get('pooh_follow_part_evidence', '{}'))
    keyed, skipped = [], 0
    indices = sorted(int(k) for k in frames)[::max(1, int(every))]
    fitted = {}
    chest_animation = parts['chest'].animation_data
    if chest_animation and chest_animation.action and 'sam3d_body' in allowed:
        # Snapshot first so newly inserted keys cannot change the prior at the following source index.
        for index in indices:
            row = frames[str(index)]
            if (row.get('source') == 'sam3d_body' and row.get('status') == 'observed'
                    and row.get('projection_evidence', {}).get('parts', {}).get('spine_up') == 'inferred'):
                scene.frame_set(frame_of(index))
                fitted[index] = _fitted_pose(parts)
    for index in indices:
        row = frames[str(index)]
        source = row.get('source')
        if row.get('status') != 'observed' or source not in allowed:
            skipped += 1
            continue
        frame = frame_of(index)
        scene.frame_set(frame)
        to_local = carrier.matrix_world.to_3x3().inverted() @ camera.matrix_world.to_3x3() @ cv_to_blender_cam
        d = {name: (to_local @ Vector(v['camera'])).normalized() for name, v in row['parts'].items() if v}
        support = row.get('projection_evidence', {}).get('parts') if source == 'sam3d_body' else None
        front, up = d.get('chest_front'), d.get('spine_up')
        torso = _frame_basis(front, up) if front is not None and up is not None else None
        prior = fitted.get(index)
        rig_prior = set()
        if prior:
            roll = _shoulder_roll(prior, camera.matrix_world.inverted() @ carrier.matrix_world,
                                  row['projection_evidence'].get('shoulder_image_direction'), camera.data.type != 'ORTHO')
            torso = roll @ prior['basis']
            front, up = torso.col[1], torso.col[2]
            rig_prior.update(('hips', 'chest'))
            for name, direction in prior['directions'].items():
                if name in d and support[name] == 'inferred':
                    d[name] = direction
                    rig_prior.add(name)
        if torso is None and support and any(name in counts or name == 'head_front' for name in d):
            # Anchor usable limbs on the current rig when the estimated trunk basis is degenerate.
            torso = parts['chest'].matrix_basis.to_quaternion().to_matrix()
            front, up = torso.col[1], torso.col[2]
            support = {**support, 'chest_front': 'inferred', 'spine_up': 'inferred'}
        if torso is None:
            skipped += 1
            continue
        hips = parts['hips']
        hip = hips.location.copy()
        placements = {'hips': (hip, torso), 'chest': (hip + up.normalized() * H * .235, torso)}
        head_front = d.get('head_front')
        head_rot = _frame_basis(head_front, up) if head_front is not None else None
        placements['head'] = (hip + up.normalized() * H * .421, head_rot or torso)
        if prior:
            placements['hips'] = (hip, prior['hips'])
            placements['chest'] = (prior['chest'], torso)
            if support['head_front'] == 'inferred':
                head_rot = roll @ prior['head_basis']
                rig_prior.add('head')
            placements['head'] = (prior['chest'] + roll @ (prior['head'] - prior['chest']), head_rot or torso)
        chest_at = placements['chest'][0]
        for side, s in (('L', -1), ('R', 1)):
            joints = {'arm': chest_at + torso @ Vector((s * (H * .272 / 2 + H * .075 / 2), 0, H * .295 / 2 - H * .03)),
                      'leg': hip + placements['hips'][1] @ Vector((s * H * .06, 0, -H * .075))}
            if prior:
                joints['arm'] = chest_at + roll @ (prior['sockets'][side] - chest_at)
            for limb, chain in CHAINS[side].items():
                joint = joints[limb]
                for name in chain:
                    key = f'{name}_{side}'
                    v = d.get(key)
                    if v is None:
                        break                       # an unseen segment stops the chain; later ones stay as they were
                    if name == 'foot':
                        rot = _along(v, front) @ Matrix.Rotation(-1.5707963, 3, 'X')   # foot length is local +Y
                        placements[key] = (joint + v * H * LIMB['foot'][1] * .3, rot)
                        break
                    length = H * LIMB[name][2]
                    placements[key] = (joint + v * length / 2, _along(v, front))
                    joint = joint + v * length
        for name, (at, rot) in placements.items():
            obj = parts[name]
            obj.rotation_mode = 'QUATERNION'
            obj.location = at
            obj.rotation_quaternion = rot.to_quaternion()
            obj.keyframe_insert('location', frame=frame)
            if not obj.keyframe_insert('rotation_quaternion', frame=frame):
                raise ValueError(f'Could not key {name} at {frame}')
            if name in counts:
                counts[name] += 1
                if source == 'sam3d_body':
                    sam_counts[name] += 1
        keyed.append(index)
        support_history.pop(str(index), None)
        if support:
            trunk = 'mask_supported_2d' if all(support[p] == 'mask_supported_2d' for p in
                                               ('chest_front', 'spine_up')) else 'inferred'
            labels = {**support, 'hips': trunk, 'chest': trunk,
                      'head': support['head_front'] if head_rot is not None else 'inferred'}
            support_history[str(index)] = {label: sorted(p for p in placements if labels[p] == label)
                                           for label in ('mask_supported_2d', 'inferred')}
            support_history[str(index)]['shoulder_line'] = support['shoulder_line']
            if rig_prior:
                support_history[str(index)]['existing_pose_prior'] = sorted(rig_prior.intersection(placements))
        source_counts[source] = source_counts.get(source, 0) + 1
    # One actor may follow distinct tracks on either side of a cut. Keep source-index coverage across calls.
    if 'pooh_follow_source_indices' not in carrier:
        carrier['pooh_follow_history_partial'] = True  # older exports retained only their last call
    previous = json.loads(carrier.get('pooh_follow_source_indices', carrier.get('pooh_pose_times', '{}')))
    carrier['pooh_follow_source_indices'] = json.dumps(sorted(set(map(int, previous)).union(keyed)))
    carrier['pooh_follow_part_evidence'] = json.dumps(support_history, separators=(',', ':'))
    carrier['pooh_pose_times'] = json.dumps({i: frame_of(i) * scene.render.fps_base / scene.render.fps for i in keyed})
    absolute = path.absolute()
    carrier['pooh_pose_report'] = (str(absolute.relative_to(absolute.parents[2])) if absolute.parent.parent.name == 'work'
                                   else os.path.relpath(path))
    carrier['pooh_pose_report_sha256'] = digest
    if keyed:
        intervals = json.loads(carrier.get('pooh_follow_track_ranges','{}'))
        span = [frame_of(min(keyed)),frame_of(max(keyed))]
        if span not in intervals.setdefault(track,[]):
            intervals[track].append(span)
        carrier['pooh_follow_track_ranges'] = json.dumps(intervals)
    carrier['pooh_follow_frames'] = len(keyed)
    carrier['pooh_follow_sources'] = json.dumps(source_counts)
    carrier['pooh_follow_limb_frames'] = json.dumps(counts)
    carrier['pooh_pose_sha256'] = digest
    carrier['pooh_pose_track'] = track
    carrier['pooh_pose_key_counts'] = sam_counts
    return {'keyed': keyed, 'skipped': skipped, 'sources': source_counts, 'limb_frames': counts}


def settle(parts, track, camera=None, *, source_masks=None, cut_frames=(), workspace=None):
    """Fit carrier height from registered SAM route masks at the scene's animation frames."""
    from previs_settle import settle as fit
    return fit(parts, track, camera, source_masks=source_masks, cut_frames=cut_frames, workspace=workspace)
