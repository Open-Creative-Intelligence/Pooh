"""Real Blender check for skills/pooh-world/scripts/painted_faces.py.

Run: <blender> --background --factory-startup --python tests/blender_painted_faces_smoke.py
Builds a rotated cube (quads) and a large floor, exports a GLB like the web viewer sees, reads the GLB's
triangles back as the browser would send them, and checks they map to the right Blender polygons."""
import json, math, os, sys, tempfile
from pathlib import Path
import bpy

ROOT = Path(__file__).resolve().parents[1]
exec(open(ROOT / 'skills/pooh-world/scripts/painted_faces.py').read())

bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.ops.mesh.primitive_cube_add(size=2, location=(3, 1, 1), rotation=(0, 0, math.radians(30)))
cube = bpy.context.object; cube.name = 'Cabinet Door'
bpy.ops.mesh.primitive_plane_add(size=20, location=(0, 0, 0))
floor = bpy.context.object; floor.name = 'Floor'

def gltf(v):  # Blender world -> glTF world, as the browser sees it
    return [round(v.x, 5), round(v.z, 5), round(-v.y, 5)]

# The browser paints triangles of the exported (triangulated) GLB. Triangulate a copy the same way.
top = max(cube.data.polygons, key=lambda p: (cube.matrix_world @ p.center).z).index
side = min(cube.data.polygons, key=lambda p: (cube.matrix_world @ p.center).x).index
cube.data.calc_loop_triangles()
tris = []
for lt in cube.data.loop_triangles:
    if lt.polygon_index in (top, side):
        pts = [cube.matrix_world @ cube.data.vertices[i].co for i in lt.vertices]
        tris.append(sum((gltf(p) for p in pts), []))
assert len(tris) == 4, len(tris)
floor.data.calc_loop_triangles()
ftri = [floor.matrix_world @ floor.data.vertices[i].co for i in floor.data.loop_triangles[0].vertices]
dab = gltf(floor.matrix_world @ floor.data.polygons[0].center + Vector((1, 1, 0)))
painted = {'objects': [
    {'name': 'Cabinet_Door', 'mesh_name': 'Cabinet_Door', 'triangles': tris, 'partial': []},   # sanitised GLB name
    {'name': 'Floor_1', 'mesh_name': 'Floor_1', 'triangles': [],                                  # multi-material child name
     'partial': [{'triangle': sum((gltf(p) for p in ftri), []), 'dabs': [dab + [0.3]]}]}]}
path = Path(tempfile.mkdtemp()) / 'painted-faces.json'
path.write_text(json.dumps(painted))

result = load(str(path))
print(json.dumps({k: {**v, 'partial': {str(i): d for i, d in v['partial'].items()}} for k, v in result.items()}, indent=1))
assert result['Cabinet Door']['faces'] == sorted({top, side}), result['Cabinet Door']['faces']
assert result['Cabinet Door']['unmatched'] == 0 and result['Cabinet Door']['max_distance'] < 1e-3
assert list(result['Floor']['partial']) == [0] and result['Floor']['faces'] == []
assert abs(result['Floor']['partial'][0][0][3] - 0.3) < 1e-9

# Moving the object after painting is caught as unmatched instead of silently picking wrong faces.
cube.location.x += 5
moved = load(str(path))
assert moved['Cabinet Door']['unmatched'] == 16 and moved['Cabinet Door']['faces'] == [], moved['Cabinet Door']
cube.location.x -= 5
select(result)
assert {p.index for p in cube.data.polygons if p.select} == {top, side}
print('painted faces smoke: OK')
