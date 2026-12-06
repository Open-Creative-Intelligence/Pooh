"""Measure declared anchors in the evaluated animation; not visual truth or collision detection."""
import json, math
from pathlib import Path
import bpy
from mathutils import Vector


def check(root, contacts, static_names):
    if not 1<=len(contacts)<=12 or len(static_names)>100:raise ValueError('Provide 1–12 contacts and up to 100 static objects')
    for c in contacts:
        for name in ('a','b'):
            if c.get(name) not in bpy.data.objects:raise ValueError('Unknown contact object')
        for name in ('local_a','local_b'):
            if len(c.get(name,[]))!=3 or not all(type(v) in (int,float) and math.isfinite(v) for v in c[name]):raise ValueError('Local anchors need finite xyz')
        if not 1<=len(c.get('times',[]))<=24 or any(type(t) not in (int,float) or not math.isfinite(t) or t<0 for t in c['times']):raise ValueError('Provide 1–24 source-relative seconds')
        if type(c.get('max_gap')) not in (int,float) or not math.isfinite(c['max_gap']) or c['max_gap']<=0:raise ValueError('Declare positive max_gap in scene units')
        if not isinstance(c.get('evidence_note'),str) or not c['evidence_note'].strip():raise ValueError('Cite observed contact interval and uncertainty')
    if any(n not in bpy.data.objects for n in static_names):raise ValueError('Unknown static object')
    scene=bpy.context.scene;old=scene.frame_current;sub=scene.frame_subframe;fps=scene.render.fps/scene.render.fps_base
    times=sorted({t for c in contacts for t in c['times']})
    if any(1+t*fps>scene.frame_end+1e-6 for t in times):raise ValueError('Contact time beyond animation end')
    rows=[];base={};drift={n:0.0 for n in static_names}
    try:
        for t in times:
            frame=1+t*fps;scene.frame_set(int(frame),subframe=frame-int(frame));dg=bpy.context.evaluated_depsgraph_get()
            for n in static_names:
                obj=bpy.data.objects[n].evaluated_get(dg)
                points=[obj.matrix_world@Vector(v) for v in obj.bound_box]
                if n not in base:base[n]=points
                drift[n]=max(drift[n],max((a-b).length for a,b in zip(points,base[n])))
            for i,c in enumerate(contacts):
                if t not in c['times']:continue
                a=bpy.data.objects[c['a']].evaluated_get(dg).matrix_world@Vector(c['local_a'])
                b=bpy.data.objects[c['b']].evaluated_get(dg).matrix_world@Vector(c['local_b'])
                gap=(a-b).length
                rows.append({'contact':i,'time_seconds':t,'a':c['a'],'b':c['b'],'gap':gap,'max_gap':c['max_gap'],'passed':gap<=c['max_gap']})
    finally:scene.frame_set(old,subframe=sub)
    report={'ok':True,'passed':all(r['passed'] for r in rows) and all(v<=1e-5 for v in drift.values()),'visual_fidelity_verified':False,'contacts':rows,'static_anchor_drift':drift,'declared_constraints':contacts,'limitations':'Checks user/model-declared local anchors and sampled times only; tolerance and contact identity are not independently verified. For deforming surfaces use driven helpers attached to actual contact points. No collision or whole-motion fidelity proof.'}
    p=Path(root)/'work/motion-contact-check.json';p.write_text(json.dumps(report,indent=2));return report
