"""Fixed-size articulated motion, independent of species and Blender.

This repairs representation instability, not incorrect observations. It preserves
the measured root and segment directions, including fast motion. Depth ambiguity
and the resulting endpoint residuals must still be reviewed against source images.
"""
import numpy as np


def transported_basis(direction, previous=None):
    """Local Y follows direction; transport roll instead of choosing a new up axis."""
    y = np.asarray(direction, dtype=float)
    length = np.linalg.norm(y)
    if not np.isfinite(y).all() or length < 1e-8:
        raise ValueError('Collapsed/nonfinite segment: obtain better motion evidence')
    y = y / length
    if previous is None:
        axis = np.eye(3)[np.argmin(np.abs(y))]
        x = axis - y * np.dot(axis, y)
    else:
        old = np.asarray(previous)
        cross = np.cross(old[:, 1], y)
        c = np.clip(np.dot(old[:, 1], y), -1., 1.)
        if c < -1 + 1e-10:
            # An exact half-turn has no observed roll. Keep the previous X axis;
            # report large steps separately, never infer a random new roll.
            x = old[:, 0].copy()
        else:
            k = np.array([[0, -cross[2], cross[1]], [cross[2], 0, -cross[0]],
                          [-cross[1], cross[0], 0]])
            x = (np.eye(3) + k + k @ k / (1 + c)) @ old[:, 0]
        x -= y * np.dot(x, y)
    x /= np.linalg.norm(x)
    return np.column_stack([x, y, np.cross(x, y)])


def solve(points, bones, reference_index=0, break_before=()):
    """Return fixed-length heads/tails and transported rotations.

    bones: parent-first (name, start_joint, end_joint, parent_name or None).
    Nonterminal attachments retain a fixed offset in their parent's local frame.
    break_before contains sample indices starting a new shot/identity segment.
    No interpolation, speed cap, or source timestamp change is performed here.
    """
    points = np.asarray(points, dtype=float)
    if points.ndim != 3 or points.shape[2] != 3 or not len(points):
        raise ValueError('Expected nonempty frames x joints x 3')
    if not 0 <= reference_index < len(points):
        raise ValueError('Invalid reference frame')
    seen = set()
    for name, a, b, parent in bones:
        if name in seen or parent is not None and parent not in seen:
            raise ValueError('Unique bones in parent-first order required')
        if not 0 <= a < points.shape[1] or not 0 <= b < points.shape[1]:
            raise ValueError('Joint index outside observations')
        seen.add(name)
    if not bones or not np.isfinite(points[:, sorted({v for _, a, b, _ in bones for v in (a,b)})]).all():
        raise ValueError('Missing observed joints')
    cuts = set(break_before)
    if any(type(i) is not int or not 0 <= i < len(points) for i in cuts):
        raise ValueError('Invalid shot boundary')
    lengths = {}
    reference = {}
    offsets = {}
    by_name = {row[0]: row for row in bones}
    for name, a, b, parent in bones:
        vectors = points[:, b] - points[:, a]
        norms = np.linalg.norm(vectors, axis=1)
        if np.min(norms) < 1e-8:
            raise ValueError('Collapsed observed segment: ' + name)
        lengths[name] = float(np.median(norms))
        reference[name] = transported_basis(vectors[reference_index])
        if parent:
            parent_end = by_name[parent][2]
            offsets[name] = reference[parent].T @ (points[reference_index, a] - points[reference_index, parent_end])
    heads = np.empty((len(points), len(bones), 3))
    tails = np.empty_like(heads)
    rotations = np.empty((len(points), len(bones), 3, 3))
    indices = {b[0]: i for i, b in enumerate(bones)}
    previous = dict(reference)
    errors = []
    for t, row in enumerate(points):
        if t in cuts:
            previous = dict(reference)
        for j, (name, a, b, parent) in enumerate(bones):
            rotation = transported_basis(row[b] - row[a], previous[name])
            previous[name] = rotation
            head = row[a] if parent is None else tails[t, indices[parent]] + rotations[t, indices[parent]] @ offsets[name]
            heads[t, j] = head
            tails[t, j] = head + rotation[:, 1] * lengths[name]
            rotations[t, j] = rotation
            errors.append(float(np.linalg.norm(tails[t, j] - row[b])))
    return {'heads': heads, 'tails': tails, 'rotations': rotations,
            'lengths': lengths, 'endpoint_residual_max': max(errors),
            'endpoint_residual_median': float(np.median(errors)),
            'motion_verified': False}
