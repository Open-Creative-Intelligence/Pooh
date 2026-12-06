"""Blender-only animation of existing coded meshes. Evidence never becomes the mesh."""
import json
import math
from pathlib import Path
import bpy
import numpy as np
from mathutils import Matrix, Vector
from spatial_harness.reconstruction.motion import read_points, nearest, TO_BLENDER


def parts(names):
    if not names or len(set(names))!=len(names):raise ValueError('Declare unique mesh part names')
    objects=[bpy.data.objects.get(n) for n in names]
    if any(o is None or o.type!='MESH' for o in objects):raise ValueError('All targets must be existing mesh parts')
    if any(o.animation_data or o.data.shape_keys or any(m.type=='ARMATURE' for m in o.modifiers) for o in objects):
        raise ValueError('Existing animation/rig must be removed explicitly before rebinding')
    if sum(len(o.data.vertices) for o in objects)>50000:raise ValueError('Use at most 50,000 vertices for this experimental animation fit')
    return objects


def keytime(seconds,origin,fps):return 1+(seconds-origin)*fps


def linear(idblock):
    if idblock.animation_data and idblock.animation_data.action:
        for curve in idblock.animation_data.action.fcurves:
            for point in curve.keyframe_points:point.interpolation='LINEAR'


def bind(root, plan):
    root=Path(root);names=plan['parts'];objects=parts(names);mode=plan['mode'];fps=plan['fps']
    report=json.loads((root/plan['report']).read_text());rows=report['frames']
    manifest=json.loads((root/'evidence/reconstruction/manifest.json').read_text())
    obj=next(o for o in manifest['objects'] if o['id']==report['object_id'])
    if mode=='rigid' and not report['registration_passed']:raise ValueError('Rigid registration failed; do not animate rejected frames')
    origin=manifest['frames'][0]['time_seconds']
    # All objects share the same scene time origin and FPS.
    scene=bpy.context.scene
    if scene.get('spatial_motion_fps') not in (None,fps):raise ValueError('All scene tracks must use the same FPS')
    scene['spatial_motion_fps']=fps;scene.render.fps=fps;scene.render.fps_base=1
    name=plan['root_name']
    if name in bpy.data.objects:raise ValueError('Animation root already exists')
    base_matrices={o.name:o.matrix_world.copy() for o in objects}
    metadata={'object_id':obj['id'],'mode':mode,'motion_verified':False,'frames':len(rows),'parts':names}
    if mode=='skeleton':
        animate_skeleton(root,obj,objects,name,origin,fps)
    else:
        parent=bpy.data.objects.new(name,None);scene.collection.objects.link(parent)
        parent['asset_id']=obj['id'];parent['asset_label']=obj['label'];parent['motion_estimate']=mode
        for o in objects:o.parent=parent;o.matrix_world=base_matrices[o.name]
        if mode=='deform':animate_deformation(root,obj,report,objects,origin,fps)
        previous=None
        for r in rows:
            if 'matrix' not in r:raise ValueError('Missing frame registration')
            parent.matrix_world=Matrix(r['matrix']);parent.rotation_mode='QUATERNION'
            if previous is not None and parent.rotation_quaternion.dot(previous)<0:parent.rotation_quaternion.negate()
            previous=parent.rotation_quaternion.copy();frame=keytime(r['time_seconds'],origin,fps)
            parent.keyframe_insert('location',frame=frame);parent.keyframe_insert('rotation_quaternion',frame=frame)
        linear(parent)
    scene.frame_start=1;scene.frame_end=max(scene.frame_end if scene.get('spatial_motion_bound') else 1,
        math.ceil(keytime(rows[-1]['time_seconds'],origin,fps)))
    scene['spatial_motion_bound']=True;scene.frame_set(1)
    metadata['root']=name;metadata['time_origin_seconds']=origin;metadata['fps']=fps
    (root/plan['result']).write_text(json.dumps(metadata,indent=2))


def animate_deformation(root,obj,report,objects,origin,fps):
    """Transfer a bounded displacement field to coded topology; hidden regions stay unchanged."""
    source_frame=next(f for f in obj['frames'] if f['frame_index']==obj['representative_frame'])
    def load(f):return read_points(root/'evidence/reconstruction'/f['path'])@TO_BLENDER.T
    source=load(source_frame);scale=np.linalg.norm(np.ptp(source,axis=0))
    lookup={f['frame_index']:f for f in obj['frames']};fields=[]
    for r in report['frames']:
        if 'matrix' not in r or r['coverage']<.5 or r['relative_error']>.12:raise ValueError('Insufficient registration for deformation')
        m=np.asarray(r['matrix']);target=(load(lookup[r['frame_index']])-m[:3,3])@m[:3,:3]
        i,d=nearest(source,target);displacement=target[i]-source
        displacement[d>scale*.15]=0
        if r['frame_index']==obj['representative_frame']:displacement[:]=0
        fields.append(displacement)
    for o in objects:
        basis=o.shape_key_add(name='Basis');world=np.array([o.matrix_world@v.co for v in o.data.vertices]);inv=np.linalg.inv(np.array(o.matrix_world))[:3,:3]
        # Fixed nearest neighbours of the canonical shape: topology and associations persist.
        indices=[];weights=[]
        for chunk in np.array_split(world,max(1,int(np.ceil(len(world)/128)))):
            d=((chunk[:,None]-source[None])**2).sum(-1);idx=np.argpartition(d,3,axis=1)[:,:4]
            ds=np.take_along_axis(d,idx,axis=1);w=1/np.maximum(ds,scale**2*1e-8);w/=w.sum(1,keepdims=True)
            w[np.min(ds,axis=1)>(scale*.15)**2]=0;indices.extend(idx);weights.extend(w)
        indices=np.array(indices);weights=np.array(weights)
        for j,(r,field) in enumerate(zip(report['frames'],fields)):
            key=o.shape_key_add(name=f'Estimated_{j:03}');delta=(field[indices]*weights[:,:,None]).sum(1)@inv.T
            for v,b,d in zip(key.data,basis.data,delta):v.co=b.co+Vector(d)
            for k,row in enumerate(report['frames']):
                key.value=1. if k==j else 0.;key.keyframe_insert('value',frame=keytime(row['time_seconds'],origin,fps))
        linear(o.data.shape_keys)


BONES=[('spine',33,34,None),('neck',34,0,'spine'),
       ('upper_arm.L',11,13,'spine'),('forearm.L',13,15,'upper_arm.L'),
       ('upper_arm.R',12,14,'spine'),('forearm.R',14,16,'upper_arm.R'),
       ('thigh.L',23,25,'spine'),('shin.L',25,27,'thigh.L'),('foot.L',27,31,'shin.L'),
       ('thigh.R',24,26,'spine'),('shin.R',26,28,'thigh.R'),('foot.R',28,32,'shin.R')]


def pose_points(path):
    p=json.loads(path.read_text());a=np.asarray(p['joints'],dtype=float)
    required={0,11,12,13,14,15,16,23,24,25,26,27,28,31,32}
    if a.shape!=(33,3) or not np.isfinite(a[list(required)]).all():raise ValueError('Required skeleton joints are missing; do not invent a pose')
    a=np.nan_to_num(a)
    a=a@TO_BLENDER.T
    return np.concatenate([a,[(a[23]+a[24])/2,(a[11]+a[12])/2]])


def animate_skeleton(root,obj,objects,name,origin,fps):
    if any(not f.get('pose') for f in obj['frames']):raise ValueError('Run GPU worker with --pose-model and a person prompt; all frames require pose evidence')
    frames=sorted(obj['frames'],key=lambda f:f['time_seconds']);points=[pose_points(root/'evidence/reconstruction'/f['pose']) for f in frames]
    base=points[next(i for i,f in enumerate(frames) if f['frame_index']==obj['representative_frame'])]
    # Surface-depth lifting is approximate: reject collapsed/jittering limb lengths.
    for _,a,b,_ in BONES:
        length=np.linalg.norm(base[b]-base[a])
        if length<1e-6 or any(abs(np.linalg.norm(p[b]-p[a])/length-1)>.3 for p in points):raise ValueError('Unstable joint lengths; need better pose/depth evidence')
    from spatial_harness.blender.stable_animation_blender import create_rig
    rig, stability = create_rig(name, points, BONES,
        [keytime(f['time_seconds'], origin, fps) for f in frames],
        next(i for i,f in enumerate(frames) if f['frame_index']==obj['representative_frame']))
    rig['motion_estimate']='depth_lifted_pose';rig['asset_id']=obj['id'];rig['asset_label']=obj['label']
    rig['stability_endpoint_residual_max']=stability['endpoint_residual_max']
    for o in objects:
        if any(bone in o.vertex_groups for bone,_,_,_ in BONES):raise ValueError('Conflicting vertex groups')
        vertices=np.array([o.matrix_world@v.co for v in o.data.vertices]);distances=[]
        for _,a,b,_ in BONES:
            vec=base[b]-base[a];u=np.clip((vertices-base[a])@vec/(vec@vec),0,1)
            distances.append(np.linalg.norm(vertices-(base[a]+u[:,None]*vec),axis=1))
        d=np.array(distances).T;closest=np.argsort(d,axis=1)[:,:4];weights=1/np.maximum(np.take_along_axis(d,closest,axis=1),1e-6)**2;weights/=weights.sum(1,keepdims=True)
        groups=[o.vertex_groups.new(name=bone) for bone,_,_,_ in BONES]
        for v,(ids,ws) in enumerate(zip(closest,weights)):
            for idx,w in zip(ids,ws):groups[idx].add([v],float(w),'REPLACE')
        world=o.matrix_world.copy();o.parent=rig;o.matrix_world=world
        mod=o.modifiers.new('EstimatedSkeleton','ARMATURE');mod.object=rig


def validate(root,plan):
    """Evaluate every sampled time; compare coded surfaces to observed cloud support."""
    root=Path(root);m=json.loads((root/'evidence/reconstruction/manifest.json').read_text())
    obj=next(o for o in m['objects'] if o['id']==plan['object_id']);scene=bpy.context.scene;old=scene.frame_current;old_subframe=scene.frame_subframe
    if plan.get('mode')=='agent_script':
        import hashlib
        if plan.get('source_manifest_sha256')!=hashlib.sha256((root/'evidence/reconstruction/manifest.json').read_bytes()).hexdigest():
            raise ValueError('Source evidence changed; revalidate the authored animation plan')
        targets=[bpy.data.objects.get(n) for n in plan['parts']+plan.get('rig_names',[])]
        if any(o is None for o in targets):raise ValueError('Declared animation objects missing')
        if not any(o.animation_data and o.animation_data.action or o.type=='MESH' and o.data.shape_keys and o.data.shape_keys.animation_data for o in targets):
            raise ValueError('Authored script produced no animation; a static mesh is not a completed motion task')
        if abs(scene.render.fps/scene.render.fps_base-plan['fps'])>1e-6:raise ValueError('Animation FPS differs from shared timeline')
    origin=m['frames'][0]['time_seconds'];rows=[]
    try:
        for f in obj['frames']:
            t=keytime(f['time_seconds'],origin,plan['fps']);scene.frame_set(int(t),subframe=t%1);dg=bpy.context.evaluated_depsgraph_get();vertices=[]
            for name in plan['parts']:
                o=bpy.data.objects[name].evaluated_get(dg);mesh=o.to_mesh()
                vertices.extend([o.matrix_world@v.co for v in mesh.vertices]);o.to_mesh_clear()
            a=np.asarray(vertices);cloud=read_points(root/'evidence/reconstruction'/f['path'])@TO_BLENDER.T
            scale=float(np.linalg.norm(np.ptp(cloud,axis=0)))
            if not len(a) or not np.isfinite(a).all():raise ValueError('Invalid animated mesh')
            a=a[np.linspace(0,len(a)-1,min(len(a),1600),dtype=int)];_,d=nearest(cloud,a)
            error=float(np.median(d)/max(scale,1e-8));coverage=float(np.mean(d<scale*.1))
            rows.append({'time_seconds':f['time_seconds'],'relative_cloud_to_vertex_error':error,'observed_coverage':coverage,'passed':error<.08 and coverage>.65})
    finally:scene.frame_set(old,subframe=old_subframe)
    from spatial_harness.blender.animation_stability_blender import inspect
    stability=inspect(plan['parts']+plan.get('rig_names',[]),
        keytime(rows[0]['time_seconds'],origin,plan['fps']),
        keytime(rows[-1]['time_seconds'],origin,plan['fps']),plan['fps'],origin)
    report={'sampling_check_passed':all(f['passed'] for f in rows) and stability['structural_passed'],
        'animation_stability':stability,'motion_verified':False,'frames':rows,
        'warning':'Observed-cloud to sampled mesh vertices only, not a surface-distance or held-out visual fidelity proof. Sparse topology can fail this diagnostic.'}
    (root/plan['validation']).write_text(json.dumps(report,indent=2));return report
