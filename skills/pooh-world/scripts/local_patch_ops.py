"""Explicit, bounded mesh edits in object-local coordinates; not Blender brushes.

Call on a copied candidate mesh. Weights describe a reviewed surface region,
not an image mask or an automatic nearest-point selection. No remeshing occurs.
"""
import math
from mathutils import Vector


def feather(distance, inner, outer):
    if not 0 <= inner < outer:
        raise ValueError('Require 0 <= inner < outer')
    t = max(0., min(1., (distance - inner) / (outer - inner)))
    return 1. - t * t * (3. - 2. * t)


def _validate(mesh, weights, max_step):
    if len(weights) != len(mesh.vertices):
        raise ValueError('Weights must match current mesh vertex order')
    if not math.isfinite(max_step) or max_step <= 0:
        raise ValueError('max_step must be finite and positive')
    if any(not math.isfinite(w) or not 0 <= w <= 1 for w in weights):
        raise ValueError('Weights must be finite in [0, 1]')


def _commit(mesh, deltas, weights, max_step):
    moved = 0
    largest = 0.
    for v, delta, weight in zip(mesh.vertices, deltas, weights):
        if delta.length > max_step:
            delta *= max_step / delta.length
        delta *= weight
        if delta.length:
            v.co += delta
            moved += 1
            largest = max(largest, delta.length)
    mesh.update()
    return {'moved_vertices': moved, 'max_displacement_local': largest}


def masked_transform(mesh, weights, transform, max_step):
    """Blend explicit 4x4 transform (including pivot) with untouched geometry."""
    _validate(mesh, weights, max_step)
    if any(not math.isfinite(x) for row in transform for x in row):
        raise ValueError('Non-finite transform')
    deltas = [(transform @ v.co) - v.co for v in mesh.vertices]
    return _commit(mesh, deltas, weights, max_step)


def polish_plane(mesh, weights, plane_point, plane_normal, strength, max_step):
    """Move along a reviewed plane normal only; not a shrink/smooth operator.

    Plane must describe a locally planar patch. Exclude curved features, cavity
    walls, silhouette, thin opposite surfaces and intentional discontinuities.
    """
    _validate(mesh, weights, max_step)
    p, n = Vector(plane_point), Vector(plane_normal)
    if any(not math.isfinite(x) for x in (*p, *n)) or n.length < 1e-12:
        raise ValueError('Require finite plane and nonzero normal')
    if not math.isfinite(strength) or not 0 <= strength <= 1:
        raise ValueError('strength must be in [0, 1]')
    n.normalize()
    deltas = [-strength * (v.co - p).dot(n) * n for v in mesh.vertices]
    return _commit(mesh, deltas, weights, max_step)


def connected_weights(mesh, seeds, allowed, inner, outer):
    """Edge-length falloff inside an explicitly allowed surface region.

    An edge-graph approximation, not exact surface geodesics or semantic picking.
    Opposite/disconnected surfaces are not reached just because they are nearby.
    Recompute after topology edits. Distances are object-local.
    """
    import heapq
    n = len(mesh.vertices)
    allowed, seeds = set(allowed), set(seeds)
    if not seeds or not seeds <= allowed:
        raise ValueError('Seeds must be nonempty and within allowed vertices')
    if any(not isinstance(i, int) or i < 0 or i >= n for i in allowed):
        raise ValueError('Invalid vertex index')
    if not all(math.isfinite(x) for x in (inner, outer)) or not 0 <= inner < outer:
        raise ValueError('Require finite 0 <= inner < outer')
    adjacency = [[] for _ in range(n)]
    for edge in mesh.edges:
        a, b = edge.vertices
        if a in allowed and b in allowed:
            length = (mesh.vertices[a].co - mesh.vertices[b].co).length
            adjacency[a].append((b, length))
            adjacency[b].append((a, length))
    distances = [float('inf')] * n
    queue = []
    for i in seeds:
        distances[i] = 0.
        heapq.heappush(queue, (0., i))
    while queue:
        distance, i = heapq.heappop(queue)
        if distance != distances[i] or distance >= outer:
            continue
        for j, length in adjacency[i]:
            candidate = distance + length
            if candidate < distances[j] and candidate < outer:
                distances[j] = candidate
                heapq.heappush(queue, (candidate, j))
    return [feather(d, inner, outer) if math.isfinite(d) else 0. for d in distances]


def relax_patch(mesh, weights, protected, strength, iterations, max_step):
    """Simultaneous neighbor averaging, pinned boundaries and total displacement cap.

    Explicit protected vertices should include silhouette/crease/contact anchors.
    Open or nonmanifold edge endpoints are also pinned automatically. Does not
    preserve volume, prevent self-intersection, or recover missing topology.
    """
    _validate(mesh, weights, max_step)
    if not math.isfinite(strength) or not 0 <= strength <= 1:
        raise ValueError('strength must be in [0, 1]')
    if not isinstance(iterations, int) or not 1 <= iterations <= 100:
        raise ValueError('iterations must be an integer in [1, 100]')
    n = len(mesh.vertices)
    protected = set(protected)
    if any(not isinstance(i, int) or i < 0 or i >= n for i in protected):
        raise ValueError('Invalid protected vertex index')
    counts = {}
    for polygon in mesh.polygons:
        for edge in polygon.edge_keys:
            edge = tuple(sorted(edge))
            counts[edge] = counts.get(edge, 0) + 1
    adjacency = [[] for _ in range(n)]
    for edge in mesh.edges:
        a, b = edge.vertices
        adjacency[a].append(b)
        adjacency[b].append(a)
        if counts.get(tuple(sorted((a, b))), 0) != 2:
            protected.update((a, b))
    original = [v.co.copy() for v in mesh.vertices]
    current = [v.copy() for v in original]
    for _ in range(iterations):
        updated = [v.copy() for v in current]
        for i, neighbors in enumerate(adjacency):
            if i in protected or not neighbors or weights[i] == 0:
                continue
            mean = sum((current[j] for j in neighbors), Vector()) / len(neighbors)
            candidate = current[i] + strength * weights[i] * (mean - current[i])
            delta = candidate - original[i]
            if delta.length > max_step:
                delta *= max_step / delta.length
            updated[i] = original[i] + delta
        current = updated
    deltas = [a-b for a, b in zip(current, original)]
    return _commit(mesh, deltas, [1.] * n, max_step)
