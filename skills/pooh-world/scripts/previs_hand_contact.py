"""Find small world-space offsets for two intersecting closed hands in an observed grip."""
import numpy as np
from mathutils import Vector
from mathutils.bvhtree import BVHTree


def _geometry(obj, depsgraph):
    evaluated = obj.evaluated_get(depsgraph)
    mesh = evaluated.to_mesh()
    try:
        mesh.calc_loop_triangles()
        vertices = np.asarray([tuple(evaluated.matrix_world @ vertex.co) for vertex in mesh.vertices])
        triangles = [tuple(face.vertices) for face in mesh.loop_triangles]
        if not triangles:
            raise ValueError(f'{obj.name} has no mesh faces')
        return vertices, triangles
    finally:
        evaluated.to_mesh_clear()


def _solid(geometry, offset):
    vertices, triangles = geometry
    points = vertices + offset
    tree = BVHTree.FromPolygons(points.tolist(), triangles, all_triangles=True)
    return tree, Vector(points.mean(axis=0))


def _intersects(first, second):
    a, centre_a = first
    b, centre_b = second
    if a.overlap(b):
        return True
    # A smaller convex hand can lie entirely inside the other with no crossing faces.
    for tree, centre in ((a, centre_b), (b, centre_a)):
        closest, normal, _, _ = tree.find_nearest(centre)
        if closest is not None and (centre - closest).dot(normal) < 0:
            return True
    return False


def _unit(vector):
    return vector / max(np.linalg.norm(vector), 1e-12)


def hand_contact_offsets(hand_a, hand_b, forearm_a, forearm_b, depsgraph):
    """Return two world offsets or None. Intended for closed, convex previs hands.

    Evaluate at the source time before calling. Apply the result to the two hands'
    spatial keys in parent coordinates, then verify contact and visible silhouettes.
    A separate or unsupported pair receives no proposed edit.
    """
    hands = [_geometry(o, depsgraph) for o in (hand_a, hand_b)]
    arms = [_solid(_geometry(o, depsgraph), 0) for o in (forearm_a, forearm_b)]
    if not _intersects(*[_solid(hand, 0) for hand in hands]):
        return None
    centres = [vertices.mean(axis=0) for vertices, _ in hands]
    apart = _unit(centres[0] - centres[1])
    towards_wrist = [_unit(np.asarray(arm[1]) - centre) for arm, centre in zip(arms, centres)]
    radius_sum = sum(np.max(np.ptp(vertices, axis=0)) / 2 for vertices, _ in hands)
    best = None
    for weight in (0., .25, .5, .75, 1.):
        directions = [_unit((1 - weight) * sign * apart + weight * back)
                      for sign, back in zip((1, -1), towards_wrist)]

        def translated(distance):
            return [_solid(hand, direction * distance / 2) for hand, direction in zip(hands, directions)]

        low, high = 0., 2 * radius_sum
        if _intersects(*translated(high)):
            continue
        for _ in range(17):
            trial = (low + high) / 2
            if _intersects(*translated(trial)):
                low = trial
            else:
                high = trial
        # Keep the very small overlap needed to preserve a visible contact after float export.
        distance = max(0., low - radius_sum * .00009)
        trial_hands = translated(distance)
        if not trial_hands[0][0].overlap(trial_hands[1][0]):
            continue
        if any(not hand[0].overlap(arm[0]) for hand, arm in zip(trial_hands, arms)):
            continue
        if best is None or distance < best[0]:
            best = distance, directions
    if best is None:
        return None
    return tuple(Vector(direction * best[0] / 2) for direction in best[1])
