"""Compare meshes of two scenes against a base. Run inside Blender:

    blender --background --factory-startup --python scripts/compare_scenes.py -- <a.blend> <b.blend> <base.blend>

Prints RESULT {json}: objects changed from base, and the largest per-object vertex difference between a and b (mm).
"""
import bpy, sys, json
a, b, base = sys.argv[sys.argv.index('--') + 1:]
def load(path):
    bpy.ops.wm.open_mainfile(filepath=path, load_ui=False)
    dg = bpy.context.evaluated_depsgraph_get(); out = {}
    for o in bpy.data.objects:
        if o.type != 'MESH': continue
        m = o.evaluated_get(dg).to_mesh(); out[o.name] = [tuple(o.matrix_world @ v.co) for v in m.vertices]; o.evaluated_get(dg).to_mesh_clear()
    return out
A, B, C = load(a), load(b), load(base)
d = lambda p, q: max((sum((x - y) ** 2 for x, y in zip(u, v)) ** .5 for u, v in zip(p, q)), default=0)
changed = [n for n in C if n in A and d(A[n], C[n]) > 1e-6]
rows = {n: (round(d(A[n], C[n]) * 1000, 2), round(d(A[n], B[n]) * 1000, 4) if n in B and len(A[n]) == len(B[n]) else 'mismatch') for n in changed}
print('RESULT', json.dumps({'objects': len(A), 'changed_vs_base': len(changed), 'only_in_one': sorted(set(A) ^ set(B)),
      'max_diff_replay_vs_accepted_mm': max((v[1] for v in rows.values() if v[1] != 'mismatch'), default=0), 'rows': rows}))
