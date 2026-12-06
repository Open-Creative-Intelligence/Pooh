"""Blender: -b scene.blend --python capture_geometry.py -- /absolute/new.json
Read evaluated meshes at the current frame. Does not save or modify the scene.
"""
import hashlib
import json
from pathlib import Path
import sys
import bpy


def fingerprint(value):
    return hashlib.sha256(json.dumps(value, separators=(',', ':'), allow_nan=False).encode()).hexdigest()


def capture():
    graph = bpy.context.evaluated_depsgraph_get()
    rows = {}
    for obj in bpy.context.scene.objects:
        if obj.type != 'MESH':
            continue
        evaluated = obj.evaluated_get(graph)
        mesh = evaluated.to_mesh()
        try:
            vertices = [[float(x) for x in v.co] for v in mesh.vertices]
            polygons = [list(p.vertices) for p in mesh.polygons]
            rows[obj.name] = {'mesh_sha256': fingerprint([vertices, polygons]),
                              'world_matrix_sha256': fingerprint([list(row) for row in evaluated.matrix_world])}
        finally:
            evaluated.to_mesh_clear()
    return {'schema': 'pooh-geometry-snapshot-v1', 'frame': bpy.context.scene.frame_current, 'objects': rows}


if __name__ == '__main__':
    output = Path(sys.argv[sys.argv.index('--') + 1])
    if not output.is_absolute():
        raise ValueError('Use an absolute new output path')
    with output.open('x') as stream:
        json.dump(capture(), stream, indent=2)
