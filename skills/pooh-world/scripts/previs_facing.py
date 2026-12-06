"""Read a previs actor's head and chest directions in the evaluated Blender scene."""
import math

from mathutils import Vector


def _part_name(obj):
    tag = obj.get('pooh_previs_part')
    if tag:
        return tag
    # Older scenes used the carrier prefix on both a body part and its bar.
    prefix, _, name = obj.name.rpartition('__')
    if name not in ('head_bar', 'chest_bar', 'head', 'chest') or not prefix:
        return None
    carrier = obj.parent
    while carrier is not None and not carrier.get('pooh_actor'):
        carrier = carrier.parent
    if carrier is not None and prefix in (carrier.name.removesuffix('__carrier'), carrier.get('asset_label')):
        return name
    return None


def marked_parts(objects):
    """Find each front marker and its body part within ONE actor. Ambiguity stays unknown."""
    names = {'head_bar': 'head', 'chest_bar': 'chest'}
    pairs = {}
    for marker in objects:
        part = names.get(_part_name(marker))
        owner = marker.parent
        if part and owner is not None and _part_name(owner) == part:
            pairs[part] = None if part in pairs else (owner, marker)
    return pairs


def _direction(pair, camera, depsgraph):
    if not pair:
        return None
    body, bar = (obj.evaluated_get(depsgraph).matrix_world for obj in pair)
    # The broad face of the facing marker is normal to its local Y. Its centre
    # also has a vertical offset, so centre-to-centre alone gives a false pitch.
    try:
        front = (bar.to_3x3().inverted().transposed() @ Vector((0, 1, 0))).normalized()
    except ValueError:
        return None
    offset = bar.translation - body.translation
    if not offset.length or abs(front.dot(offset.normalized())) < 1e-6:
        return None
    if front.dot(offset) < 0:
        front.negate()
    result = {'world_front': list(front), 'view_yaw_deg': None, 'view_elevation_deg': None}
    if camera is None or camera.data.type not in ('ORTHO', 'PERSP'):
        return result
    rotation = camera.matrix_world.to_quaternion()
    toward = (camera.matrix_world.translation - body.translation if camera.data.type == 'PERSP'
              else rotation @ Vector((0, 0, 1)))
    if not toward.length:
        return result
    toward.normalize()
    right = (rotation @ Vector((0, 1, 0))).cross(toward)
    if right.length < 1e-6:
        return result
    right.normalize()
    up = toward.cross(right)
    x, z = front.dot(right), front.dot(toward)
    horizontal = math.hypot(x, z)
    if horizontal > 1e-6:
        result['view_yaw_deg'] = math.degrees(math.atan2(x, z))
    result['view_elevation_deg'] = math.degrees(math.atan2(front.dot(up), horizontal))
    return result


def facing_in_view(pairs, camera, depsgraph):
    """Return candidate geometry only. Zero yaw faces the lens, positive turns to screen right."""
    view = camera.evaluated_get(depsgraph) if camera is not None else None
    return {part: _direction(pairs.get(part), view, depsgraph) for part in ('head', 'chest')}
