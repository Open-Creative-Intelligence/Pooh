"""Observed points to evaluated animated surfaces, at matching source times."""
import hashlib,json,math
from pathlib import Path
import bpy,numpy as np
from mathutils.bvhtree import BVHTree
from spatial_harness.reconstruction.motion import read_points,TO_BLENDER


def validate(root):
    root=Path(root);p=root/'work/track-constraints.json';c=json.loads(p.read_text())
    if hashlib.sha256((root/'evidence/reconstruction/manifest.json').read_bytes()).hexdigest()!=c['manifest_sha256']:raise ValueError('Evidence changed; rebuild track constraints')
    s=bpy.context.scene;old=s.frame_current;sub=s.frame_subframe;fps=s.render.fps/s.render.fps_base;reports=[]
    try:
        for obj in c['objects']:
            rows=[]
            for f in obj['frames']:
                path=(root/f['path']).resolve()
                if not path.is_relative_to((root/'evidence/reconstruction').resolve()):raise ValueError('Invalid source path')
                if hashlib.sha256(path.read_bytes()).hexdigest()!=f['sha256']:raise ValueError('Point evidence changed')
                frame=1+(f['time_seconds']-c['time_origin_seconds'])*fps
                if not 1<=frame<=s.frame_end+1e-5:rows.append({'time_seconds':f['time_seconds'],'passed':False,'reason':'animation_missing_at_observation'});continue
                s.frame_set(math.floor(frame),subframe=frame-math.floor(frame));dg=bpy.context.evaluated_depsgraph_get();vertices=[];faces=[]
                for name in obj['mesh_names']:
                    o=bpy.data.objects.get(name)
                    if o is None or o.type!='MESH':raise ValueError('Mapped mesh missing: '+name)
                    ev=o.evaluated_get(dg);mesh=ev.to_mesh()
                    try:
                        offset=len(vertices);vertices.extend(ev.matrix_world@v.co for v in mesh.vertices);faces.extend(tuple(offset+i for i in poly.vertices) for poly in mesh.polygons)
                        if len(vertices)>200000:raise ValueError('Use <=200k evaluated vertices per tracked object')
                    finally:ev.to_mesh_clear()
                if not faces:raise ValueError('No mapped surface faces')
                tree=BVHTree.FromPolygons(vertices,faces,all_triangles=False)
                pts=read_points(path,limit=800)@TO_BLENDER.T
                lo,hi=np.quantile(pts,[.05,.95],axis=0);diagonal=float(np.linalg.norm(hi-lo))
                if diagonal<1e-8:raise ValueError('Degenerate observed range')
                distances=np.array([tree.find_nearest(tuple(pt))[3] for pt in pts],dtype=float)
                tolerance=c['tolerances']['surface_distance_fraction_of_observed_diagonal']*diagonal
                coverage=float(np.mean(distances<=tolerance));arr=np.array(vertices)
                rows.append({'time_seconds':f['time_seconds'],'frame_index':f['frame_index'],'observed_surface_coverage':coverage,'median_surface_error':float(np.median(distances)),'p90_surface_error':float(np.quantile(distances,.9)),'tolerance_scene_units':tolerance,'mesh_bounds_blender':[arr.min(0).tolist(),arr.max(0).tolist()],'observed_center_blender':f['observed_center_blender'],'passed':coverage>=c['tolerances']['min_observed_coverage']})
            reports.append({'track_id':obj['track_id'],'identity_status':obj['identity_status'],'passed':all(r['passed'] for r in rows) and not obj['missing_frame_indices'],'missing_frame_indices':obj['missing_frame_indices'],'frames':rows})
    finally:s.frame_set(old,subframe=sub)
    result={'ok':True,'passed':all(o['passed'] for o in reports),'visual_fidelity_verified':False,'objects':reports,'limitations':c['limitations']+' One-way sampled point-to-surface check can be passed by excessive enclosing geometry; inspect calibrated images too.'}
    (root/'work/track-constraint-check.json').write_text(json.dumps(result,indent=2));return result
