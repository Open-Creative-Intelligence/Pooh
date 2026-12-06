"""Exercise metric thresholds and support phases on an animated Blender hierarchy."""
from pathlib import Path
import sys

import bpy

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'skills/pooh-world/scripts'))
from check_motion_clipping import run

bpy.ops.wm.read_factory_settings(use_empty=True)
scene = bpy.context.scene
scene.frame_start, scene.frame_end = 1, 7
scene.render.fps = 24
actor = bpy.data.objects.new('Walker', None)
scene.collection.objects.link(actor)


def box(name, position, dimensions):
    bpy.ops.mesh.primitive_cube_add(size=1, location=position)
    obj = bpy.context.object
    obj.name, obj.dimensions = name, dimensions
    return obj


foot = box('Left sole', (0, 0, .05), (.14, .12, .10))
foot.parent = actor
floor = box('Floor', (0, 0, -.15), (12, 4, .3))
wall = box('Wall', (2, 0, .05), (.30, .8, .45))
for i,(x,z) in enumerate([(0,0),(0,.045),(0,.08),(0,.08),(0,-.04),(2,0),(8,0)]):
    actor.location = (x,0,z)
    actor.keyframe_insert(data_path='location',frame=i+1)
plan = dict(frames=[dict(source_index=i,pts=2+i/24) for i in range(7)],
            source_frame_count=7,origin_seconds=2,frame_at_origin=1,
            subjects={'Walker':dict(feet=['Left sole'],grounded=[[0,2],[4,6]],airborne=[[3,3]])},
            solids=['Floor','Wall'],supports=['Floor'],metres_per_unit=1.,scale_basis='Constructed in metres.')
doc = run(plan)
rows = [f['actors']['Walker'] for f in doc['frames']]
assert doc['coverage']['every_source_frame']
assert [r['lowest_foot']['status'] for r in rows] == [
    'within_tolerance','within_tolerance','fail_floating','airborne','fail_below_support','within_tolerance','no_support_hit']
assert any(h['part']=='Left sole' and h['object']=='Wall' and h['status']=='fail' for h in rows[5]['interiors'])
assert doc['status']=='fail'
unitless = run({**plan, 'metres_per_unit':None})
assert unitless['status']=='unverified' and unitless['failures']==0
assert unitless['frames'][5]['actors']['Walker']['interiors'][0]['status']=='scale_unknown'
part = run({**plan, 'frames':plan['frames'][:1]})
assert part['status']=='unverified' and not part['coverage']['covers_both_ends']
ungated = run({**plan, 'subjects':{'Walker':{'feet':['Left sole']}},'frames':plan['frames'][2:3]})
assert ungated['frames'][0]['actors']['Walker']['lowest_foot']['status']=='support_phase_unknown'
sheet = box('Thin panel', (2,0,.05), (.012,.07,.06))
thin = run({**plan,'frames':plan['frames'][5:6],'solids':['Thin panel'],'supports':[]})
contacts = thin['frames'][0]['actors']['Walker']['interiors']
assert contacts and all(0 < h['depth_m'] <= .00601 and h['status']=='within_tolerance' for h in contacts)
print('PASS: inherited motion, metric solid depth, floor contact, grounded float, airborne phase, buried sole, missing support, scale and incomplete coverage.')
