"""Real Blender check for skills/pooh-world/scripts/sculpt_strokes.py.

Run (absolute Blender path; a relative one breaks brush assets after the chdir): <blender 4.5> --background --factory-startup --python tests/blender_sculpt_strokes_smoke.py
Opens a saved scene the way the workbench worker does (load_ui=False), sculpts a rotated, scaled, off-centre
object with several brushes, and checks that strokes change the mesh where aimed, the object returns to its place,
other objects stay untouched, protected vertices are honoured and an unknown brush is rejected."""
import math, tempfile
from pathlib import Path
import bpy
from mathutils import Vector

ROOT = Path(__file__).resolve().parents[1]
bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.ops.mesh.primitive_uv_sphere_add(segments=64, ring_count=32, location=(1.2, -0.4, 0.8), rotation=(0.3, 0.5, 1.1))
ball = bpy.context.object; ball.name = 'Ball'; ball.scale = (0.2, 0.25, 0.3)
bpy.ops.mesh.primitive_cube_add(location=(-1, 0, 0)); bpy.context.object.name = 'Other'
path = Path(tempfile.mkdtemp()) / 'scene.blend'
bpy.ops.wm.save_as_mainfile(filepath=str(path))
bpy.ops.wm.open_mainfile(filepath=str(path), load_ui=False)   # same as the worker
import json, os
os.chdir(tempfile.mkdtemp())   # the worker runs scripts from the job workspace; the log goes to work/
exec(open(ROOT / 'skills/pooh-world/scripts/sculpt_strokes.py').read())

ball = bpy.data.objects['Ball']; other = bpy.data.objects['Other']
matrix = [list(r) for r in ball.matrix_world]; other_before = [v.co.copy() for v in other.data.vertices]
side = ball.matrix_world @ Vector((1, 0, 0))   # a point on the surface, away from the view centre
for brush, direction in (('clay strips', 'ADD'), ('draw', 'SUBTRACT'), ('inflate', 'ADD'), ('smooth', None)):
    rec = stroke('Ball', [side + Vector((0, 0, 0.03)), side, side - Vector((0, 0, 0.03))], brush=brush,
                 radius=0.06, strength=0.4, direction=direction)
    assert rec['ok'] and rec['moved'] > 3, (brush, rec)
assert all(abs(a - b) < 1e-9 for ra, rb in zip(ball.matrix_world, matrix) for a, b in zip(ra, rb)), 'object not restored'
assert all((v.co - b).length < 1e-12 for v, b in zip(other.data.vertices, other_before)), 'other object changed'

# where it lands: a draw stroke on the +X side must not move the -X side
far = [v.index for v in ball.data.vertices if v.co.x < -0.5]
rec = stroke('Ball', [side], brush='draw', radius=0.05, strength=0.5, direction='ADD', protect=far)
assert rec['ok'] and rec['protected_max_displacement'] == 0, rec

# grab with protection, then a stroke over protected vertices is undone
top = ball.matrix_world @ Vector((0, 0, 1))
rec = stroke('Ball', [top], brush='grab', radius=0.06, strength=1.0, grab_offset=(0.03, 0, 0))
assert rec['ok'] and rec['moved'] > 3, rec
before = [v.co.copy() for v in ball.data.vertices]
near_top = [v.index for v in ball.data.vertices if v.co.z > 0.9]
rec = stroke('Ball', [top], brush='grab', radius=0.3, strength=1.0, grab_offset=(0.03, 0, 0), protect=near_top)
assert rec.get('reverted') and 'protected vertices moved' in rec['problems'], rec
assert all((v.co - b).length < 1e-9 for v, b in zip(ball.data.vertices, before)), 'not reverted'

try:
    stroke('Ball', [side], brush='no such brush')
    raise SystemExit('unknown brush accepted')
except ValueError:
    pass
# the job log: every stroke with the object's total change since its first stroke, plus explicit skips
skip('Other', 'painted by accident')
log = [json.loads(line) for line in open('work/sculpt-log.jsonl')]
strokes = [e for e in log if e.get('object') == 'Ball']
assert len(strokes) == 7 and all(e['size'] > 0.3 for e in strokes), strokes[:1]
assert strokes[-1]['total_max_displacement'] >= max(e['max_displacement'] for e in strokes[:-1]) * 0.5, strokes[-1]
assert abs(strokes[0]['total_max_displacement'] - strokes[0]['max_displacement']) < 1e-6
assert log[-1] == {'object': 'Other', 'skipped': True, 'reason': 'painted by accident'}, log[-1]
print('SCULPT STROKES OK')
