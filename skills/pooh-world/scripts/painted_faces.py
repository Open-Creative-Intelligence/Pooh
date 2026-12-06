"""Map the user's painted triangles (evidence/painted-faces.json) to polygons of the objects in scene.blend.

The web viewer shows the exported GLB, which is triangulated (and may include applied modifiers), so its
triangle numbers are not Blender polygon numbers. This finds, for points inside every painted triangle, the
nearest polygon of the matching Blender object's own mesh (base mesh, world space). A quad split into two
triangles maps back to the one quad.

Usage inside Blender:
    exec(open('evidence/pooh-skill/scripts/painted_faces.py').read())
    painted = load('evidence/painted-faces.json')
    for name, hit in painted.items():
        hit['faces']     # sorted polygon indices of bpy.data.objects[name].data that were painted
        hit['partial']   # {polygon index: [[x, y, z, radius], ...]} brush dabs, Blender world coords:
                         # only that part of a large face was painted; inset/knife it before editing
        hit['max_distance'], hit['unmatched']   # check these; a large distance means the scene changed
    select(painted)     # optional: mark those polygons selected (object mode)
"""
import json
import re

import bmesh
import bpy
from mathutils import Vector
from mathutils.bvhtree import BVHTree


def to_blender(x, y, z):
    """glTF world (Y up) -> Blender world (Z up)."""
    return Vector((x, -z, y))


def _clean(name):
    return re.sub(r'[\s\[\].:/]+', '_', name or '').lower()


def _trees(objects):
    """BVH of each object's base mesh in world space; bmesh face index == mesh polygon index."""
    trees = {}
    for obj in objects:
        bm = bmesh.new()
        bm.from_mesh(obj.data)
        bm.transform(obj.matrix_world)
        bm.faces.ensure_lookup_table()
        trees[obj.name] = (BVHTree.FromBMesh(bm), obj.dimensions.length or 1.0)
        bm.free()
    return trees


def _candidates(entry, meshes):
    wanted = {_clean(entry.get('name')), _clean(entry.get('mesh_name'))} - {''}
    named = [o for o in meshes if _clean(o.name) in wanted or _clean(o.data.name) in wanted]
    if not named:  # multi-material GLB children are named like "Chair_1"; match their parent name
        stripped = {re.sub(r'_\d+$', '', w) for w in wanted}
        named = [o for o in meshes if _clean(o.name) in stripped]
    return named or meshes


def _nearest(point, trees, names):
    best = None
    for name in names:
        tree, size = trees[name]
        hit = tree.find_nearest(point)
        if hit[0] is not None and (best is None or hit[3] < best[2]):
            best = (name, hit[2], hit[3], size)
    return best


def load(path='evidence/painted-faces.json', tolerance=0.02):
    """tolerance is a fraction of each object's size; samples farther than that are counted as unmatched."""
    data = json.loads(open(path).read())
    bpy.context.view_layer.update()  # matrix_world is stale after a script moves objects
    meshes = [o for o in bpy.data.objects if o.type == 'MESH']
    trees = _trees(meshes)
    result = {}

    def record(name):
        return result.setdefault(name, {'faces': set(), 'partial': {}, 'max_distance': 0.0, 'unmatched': 0})

    for entry in data.get('objects', []):
        names = [o.name for o in _candidates(entry, meshes)]
        for tri in entry.get('triangles', []):
            a, b, c = (to_blender(*tri[i:i + 3]) for i in (0, 3, 6))
            centre = (a + b + c) / 3
            for p in (centre, centre.lerp(a, 1 / 3), centre.lerp(b, 1 / 3), centre.lerp(c, 1 / 3)):
                hit = _nearest(p, trees, names)
                if hit is None:
                    continue
                name, face, dist, size = hit
                r = record(name)
                if dist > tolerance * size:
                    r['unmatched'] += 1
                    continue
                r['faces'].add(face)
                r['max_distance'] = max(r['max_distance'], dist)
        for part in entry.get('partial', []):
            for x, y, z, radius in part.get('dabs', []):
                p = to_blender(x, y, z)
                hit = _nearest(p, trees, names)
                if hit is None:
                    continue
                name, face, dist, size = hit
                r = record(name)
                if dist > tolerance * size:
                    r['unmatched'] += 1
                    continue
                r['partial'].setdefault(face, []).append([p.x, p.y, p.z, radius])
                r['max_distance'] = max(r['max_distance'], dist)
    for r in result.values():
        r['faces'] = sorted(r['faces'])
    return result


def select(painted):
    """Select exactly the painted polygons (whole faces and partially painted faces) in object mode."""
    for name, hit in painted.items():
        mesh = bpy.data.objects[name].data
        chosen = set(hit['faces']) | set(hit['partial'])
        for poly in mesh.polygons:
            poly.select = poly.index in chosen
        mesh.update()
