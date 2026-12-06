"""Blender worker. Evaluate a saved scene on calibrated source rays without editing its cameras."""
import json
import math
from pathlib import Path
import sys

import bpy
import numpy as np
from mathutils.bvhtree import BVHTree
from mathutils.kdtree import KDTree


def mesh_scene(deps, to_source, excluded_tracks):
    chunks, owners, labels = [], [], {}
    for inst in deps.object_instances:
        obj = inst.object
        if obj.type != 'MESH' or obj.hide_render or obj.name == 'reference':
            continue
        lineage = [obj]
        while lineage[-1].parent:
            lineage.append(lineage[-1].parent)
        owner = next((o for o in lineage if o.get('asset_label')), lineage[-1])
        key = owner.name
        actor = any(o.get('pooh_actor') or o.get('pooh_previs_part') for o in lineage)
        asset = str(owner.get('asset_id',''))
        actor = actor or any(asset==t or asset.endswith('-'+t) for t in excluded_tracks)
        actor = actor or bool(set(str(owner.get('asset_label','')).lower().split()) & {'person','human','people'})
        if key not in labels:
            labels[key] = dict(index=len(labels), name=key, label=owner.get('asset_label', key),
                               asset_id=owner.get('asset_id',''), tagged=bool(owner.get('asset_label')), person=actor)
        data = obj.to_mesh()
        try:
            data.calc_loop_triangles()
            v = np.empty(len(data.vertices)*3,dtype=np.float32)
            data.vertices.foreach_get('co',v)
            m = to_source @ np.asarray(inst.matrix_world)
            v = v.reshape(-1,3) @ m[:3,:3].T + m[:3,3]
            faces = np.empty(len(data.loop_triangles)*3,dtype=np.int32)
            data.loop_triangles.foreach_get('vertices',faces)
            if len(faces):
                chunks.append(v[faces.reshape(-1,3)])
                owners.append(np.full(len(faces)//3,labels[key]['index']))
        finally:
            obj.to_mesh_clear()
    if not chunks:
        raise ValueError('No renderable candidate geometry')
    return np.concatenate(chunks),np.concatenate(owners),list(labels.values())


def tree(tris):
    v = tris.reshape(-1,3)
    return BVHTree.FromPolygons(v.tolist(),np.arange(len(v)).reshape(-1,3).tolist(),all_triangles=True)


def raster(bvh, owners, cal):
    # Pixel centres on the native inference grid. Render untouched evaluated meshes with clay shading.
    w,h = cal['width'],cal['height']
    stride = max(1, math.ceil(max(w,h)/700))
    e = np.asarray(cal['world_to_camera'])
    camera = -e[:3,:3].T @ e[:3,3]
    ids = np.full((math.ceil(h/stride),math.ceil(w/stride)),-1,np.int32)
    image = np.full((*ids.shape,3), (46,52,58),dtype=np.uint8)
    light = np.array([-.42,-.58,-.70])
    for j,row in enumerate(ids):
        for i in range(len(row)):
            ray = np.array([(i*stride-cal['cx'])/cal['fx'],(j*stride-cal['cy'])/cal['fy'],1]) @ e[:3,:3]
            _,normal,idx,_ = bvh.ray_cast(camera,ray)
            if idx is not None:
                row[i] = owners[idx]
                shade = 110+133*abs((e[:3,:3] @ normal) @ light)
                image[j,i] = min(250,int(shade))
    return ids,image,stride


def statistics(tris, camera, cal, all_bvh, observed, samples, tol, rng):
    if not len(tris):
        return dict(area=0,samples=0,visible=0,unsupported=0,occluded=0,outside=0,unknown=0)
    area = np.linalg.norm(np.cross(tris[:,1]-tris[:,0],tris[:,2]-tris[:,0]),axis=1)/2
    total = float(area.sum())
    counts = dict(area=total,samples=0,visible=0,unsupported=0,occluded=0,outside=0,unknown=0)
    if total <= 0:
        return counts
    # Per-object stratification. Combine counts across objects with surface-area weights.
    n = 1800
    faces = tris[rng.choice(len(tris),n,p=area/total)]
    a,b = rng.uniform(size=(2,n))
    a = np.sqrt(a)
    xyz = (1-a[:,None])*faces[:,0]+(a*(1-b))[:,None]*faces[:,1]+(a*b)[:,None]*faces[:,2]
    e = np.array(cal['world_to_camera'])
    p = xyz @ e[:3,:3].T + e[:3,3]
    z = p[:,2]
    uv = np.rint(p[:,:2]/np.where(abs(z)>1e-12,z,1e-12)[:,None]*[cal['fx'],cal['fy']]+[cal['cx'],cal['cy']]).astype(int)
    counts['samples'] = n
    depth, people = samples['depth'], samples['excluded']
    for pt,(x,y),d in zip(xyz,uv,z):
        if not (d>0 and 0<=x<cal['width'] and 0<=y<cal['height']):
            counts['outside'] += 1
            continue
        delta = pt-camera
        _,_,_,hit = all_bvh.ray_cast(camera,delta)
        if (people[y,x] or (hit is not None and hit < np.linalg.norm(delta)-tol*.08)
                or (0<depth[y,x]<d-tol)):
            counts['occluded'] += 1
            continue
        if depth[y,x]<=0 or observed is None:
            counts['unknown'] += 1
            continue
        counts['visible'] += 1
        if observed.find(pt)[2] > tol:
            counts['unsupported'] += 1
    return counts


def run(folder):
    plan = json.loads((folder/'input.json').read_text())
    if plan.get('import_glb'):
        bpy.ops.wm.read_factory_settings(use_empty=True)
        bpy.ops.import_scene.gltf(filepath=plan['import_glb'])
    scene = bpy.context.scene
    to_source = np.linalg.inv(plan['scene_to_blender'])
    for row in plan['frames']:
        i,cal = row['source_index'],row['calibration']
        if row['time'] is not None:
            t = plan['frame_at_origin'] + row['time']*scene.render.fps/scene.render.fps_base
            if t < scene.frame_start-1 or t > scene.frame_end+.001:
                raise ValueError(f'Source frame {i} is outside the candidate timeline')
            t = max(scene.frame_start,t)
            scene.frame_set(math.floor(t),subframe=t-math.floor(t))
        tris,owners,labels = mesh_scene(bpy.context.evaluated_depsgraph_get(),to_source,plan['excluded_track_ids'])
        full = tree(tris)
        ids,image,stride = raster(full,owners,cal)
        data = dict(ids=ids,render=image,stride=stride)
        if not plan.get('silhouettes_only'):
            static = np.isin(owners,[o['index'] for o in labels if not o['person']])
            surface = tree(tris[static]) if static.any() else None
            face_owners = owners[static]
            with np.load(folder/f'source-{i}.npz',allow_pickle=False) as src:
                samples = dict(src)
            pts = samples['xyz']
            near = np.zeros(len(pts),bool)
            groups = np.full(len(pts),-1,int)
            tol = plan['threshold']
            if surface:
                for j,pt in enumerate(pts):
                    _,_,f,d = surface.find_nearest(pt)
                    if f is not None:
                        near[j],groups[j] = d<=tol,face_owners[f]
            observed = KDTree(len(pts)) if len(pts) else None
            if observed is not None:
                for j,pt in enumerate(pts):
                    observed.insert(pt,j)
                observed.balance()
            e = np.asarray(cal['world_to_camera'])
            camera = -e[:3,:3].T @ e[:3,3]
            for obj in labels:
                if obj['person']:
                    continue
                key = obj['index']
                rng = np.random.default_rng(31)
                obj['surface'] = statistics(tris[owners==key],camera,cal,full,observed,samples,tol,rng)
            data.update(near=near,groups=groups)
            if row == plan['frames'][0]:
                tagged = np.isin(owners,[o['index'] for o in labels if o['tagged'] and not o['person']])
                data.update(triangles=tris[tagged],owners=owners[tagged])
        np.savez_compressed(folder/f'candidate-{i}.npz',**data)
        (folder/f'objects-{i}.json').write_text(json.dumps(labels))


if __name__=='__main__':
    run(Path(sys.argv[-1]))
