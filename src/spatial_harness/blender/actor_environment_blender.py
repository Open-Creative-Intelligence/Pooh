"""Read the evaluated candidate, write measurements and render its worst animation frames."""
import json
from pathlib import Path
import sys
from collections import Counter, defaultdict

import bpy
import numpy as np
from mathutils import Vector

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from spatial_harness.previs.actor_environment_report import aggregate, infer_binding


def bbox(obj, cam):
    from previs_settle import project
    corners = [obj.matrix_world @ Vector(v) for v in obj.bound_box]
    depths = [-(cam.matrix_world.inverted() @ point).z for point in corners]
    near = cam.data.clip_start
    visible = [point for point,depth in zip(corners,depths) if depth>=near]
    # Clip the twelve box edges. Dropping corners behind the lens misplaces the
    # annotation for a floor extending behind the camera.
    for i,j in ((0,1),(1,2),(2,3),(3,0),(4,5),(5,6),(6,7),(7,4),(0,4),(1,5),(2,6),(3,7)):
        if (depths[i] < near) != (depths[j] < near):
            visible.append(corners[i].lerp(corners[j],(near-depths[i])/(depths[j]-depths[i])))
    points = [project(cam,p) for p in visible]
    xy = [p for p in points if p is not None]
    if not xy:
        return None
    return [min(x for x,y in xy), min(y for x,y in xy), max(x for x,y in xy), max(y for x,y in xy)]


def part_visible(body, target, actor, camera, mask, height, deps):
    from previs_settle import project, lineage
    if not camera or not mask.get('box'):
        return False
    center = body.matrix_world @ (sum((Vector(p) for p in body.bound_box),Vector())/8)
    uv = project(camera, center)
    l,t,r,b = mask['box']
    if not uv or not l-.015 <= uv[0] <= r+.015 or not t-.015 <= uv[1] <= b+.015:
        return False
    eye = camera.matrix_world.translation
    ray = center-eye
    hit, _, _, _, front, _ = bpy.context.scene.ray_cast(deps,eye,ray.normalized(),distance=max(0.,ray.length-.025*height))
    return not hit or front==target or actor in lineage(front)


class Props:
    """Bind a whole prop to its marked hand or one initially near, co-moving hand."""
    def __init__(self, scene, actors):
        from previs_settle import lineage
        self.groups = defaultdict(list)
        self.explicit = {}
        self.inferred = {}
        self.grips = {}
        self.samples = {}
        self.started = {}
        self.history = {}
        hands = {obj:(c,k) for c,parts in actors.items() for k,obj in parts.items() if k in ('hand_L','hand_R')}
        for obj in scene.objects:
            if obj.type != 'MESH' or obj.get('pooh_previs_part'):
                continue
            chain = list(lineage(obj))
            hand = next((o for o in chain if o in hands),None)
            marked = next((o for o in chain if o.get('pooh_held_by') or o.get('held_by')),None)
            # A hand can hold a labelled assembly with several child meshes.
            ancestors = chain[:chain.index(hand)] if hand else chain
            root = marked or next((o for o in ancestors if o.get('asset_label')),None)
            if hand and root:
                self.explicit[root] = (*hands[hand],'parent')
            elif any(o in actors for o in chain):
                continue
            root = root or obj
            self.groups[root].append(obj)
            if root in self.explicit:
                continue
            owner = root.get('pooh_held_by') or root.get('held_by')
            side = str(root.get('pooh_held_hand') or root.get('held_hand') or '')
            label = str(root.get('asset_label',''))
            for hand,(c,k) in hands.items():
                aliases = [v for v in (c.name,c.get('asset_id'),c.get('asset_label')) if v]
                if ((owner in aliases and side in (k,k[-1],hand.name)) or
                        (any(a in label for a in aliases) and (k in label or ('左手' if k.endswith('L') else '右手') in label))):
                    self.explicit[root] = (c,k,'annotation')
                    break

    def check(self, frame, shot, by_name, actors, heights, deps, before):
        from previs_intersections import FrameMesh
        records = []
        for root,objects in self.groups.items():
            identity = shot,root.name
            binding = self.explicit.get(root) or self.inferred.get(identity)
            if not binding and (before or frame-self.started.get(identity,frame)>7):
                continue
            nearest = []
            for actor,height in heights.items():
                for key in ('hand_L','hand_R'):
                    if key not in actors[actor] or binding and binding[:2]!=(actor,key):
                        continue
                    hand = actors[actor][key].matrix_world.translation.copy()
                    closest = None
                    for obj in objects:
                        if obj.hide_render:
                            continue
                        mesh = by_name.get(obj.name) or FrameMesh(obj,deps,root.name,False,None)
                        point = np.asarray(hand)
                        if not binding and (max(mesh.hi-mesh.lo)>1.3*height or
                                np.linalg.norm(np.maximum(0,np.maximum(mesh.lo-point,point-mesh.hi)))>.12*height):
                            continue
                        mesh.build()
                        if mesh.tree:
                            hit,_,_,distance = mesh.tree.find_nearest(hand)
                            if hit is not None and (closest is None or distance < closest[0]):
                                closest = (distance,hit,obj)
                    if closest:
                        nearest.append((closest[0]/height,actor,key,hand,height,*closest[1:]))
            if not nearest:
                continue
            fraction,actor,key,hand,height,point,obj = min(nearest,key=lambda x:x[0])
            if not binding:
                self.started.setdefault(identity,frame)
                prev = self.history.get(identity)
                samples = self.samples.setdefault(identity,[])
                if prev and prev[0]==frame-1 and prev[1:3]==(actor,key):
                    moved = hand-prev[3]
                    predicted = root.matrix_world @ prev[4]
                    samples.append((fraction,moved.length/height,(predicted-hand).length/height))
                    if infer_binding(samples):
                        binding = self.inferred[identity] = (actor,key,'inferred')
                else:
                    samples.clear()
                self.history[identity] = frame,actor,key,hand,root.matrix_world.inverted_safe() @ hand
            if binding:
                if identity not in self.grips and fraction < .08 and not before:
                    self.grips[identity] = (obj,obj.matrix_world.inverted_safe() @ point)
                grip = self.grips.get(identity)
                drift = (grip[0].matrix_world @ grip[1]-hand).length if grip else 0.
                if max(fraction,drift/height) > .16:
                    records.append((actor,key,obj.name,max(fraction*height,drift),binding[2]))
        return records


def inspect_scene(plan):
    from previs_intersections import FrameMesh, depth_in_solid
    from previs_settle import Environment, actor_parts, observation, route_masks

    scene = bpy.context.scene
    camera = next((o for o in scene.objects if o.type=='CAMERA' and o.get('pooh_source')=='video'), None)
    actors = {o:actor_parts(o) for o in scene.objects if o.get('pooh_actor')}
    env = Environment(scene)
    props = Props(scene, actors)
    envelopes, cuts, receipt = {}, {}, {}
    for actor in actors:
        track = actor.get('pooh_settle_track') or actor.get('pooh_pose_track') or actor.get('source_track') or actor.get('asset_id')
        envelopes[actor], cuts[actor] = route_masks(track,actor,scene,plan['workspace'])
        receipt[actor] = json.loads(actor.get('pooh_settle_samples','{}'))
    result, prior = [], []
    unverified = defaultdict(list)
    states = Counter()
    shot = 0
    boundaries = set.union(set(m.frame for m in scene.timeline_markers if m.camera), *cuts.values())
    def measure(frame, before=False):
        deps = bpy.context.evaluated_depsgraph_get()
        meshes = env.meshes(deps)
        by_name = {m.name:m for m in meshes}
        observations = []
        heights = {}
        prop_flags = {}
        for actor, parts in actors.items():
            record = receipt[actor].get(str(frame), {})
            mask = envelopes[actor].get(frame,{})
            if not mask and record.get('source_box'):
                mask = dict(box=record['source_box'], source_index=record.get('source_index'))
            saved_state = record.get('status')
            if record.get('reason')=='scaled_out_of_scene' or (not mask and saved_state in (None,'unknown','airborne')):
                if not before:
                    state = saved_state or 'unknown'
                    states[state] += 1
                    unverified[(actor.name,state)].append(frame)
                continue
            row, probes = observation(parts, camera, mask, meshes)
            state = saved_state or row['status']
            contact_visible = state not in ('unknown','airborne')
            if not before:
                states[state] += 1
                if not contact_visible:
                    unverified[(actor.name,state)].append(frame)
            if not row['height']:
                continue
            height = row['height']
            def flag(kind, key, target, distance, reason=None, binding=None, *,
                     actor=actor, parts=parts, mask=mask, record=record, height=height):
                obj = scene.objects.get(target) if target else None
                body = parts.get(key) or parts.get(key.replace('knee_', 'shin_'))
                if mask and body and kind in ('actor_penetration','prop_detached'):
                    if not part_visible(body, obj, actor, camera, mask, height, deps):
                        if not before:
                            unverified[(actor.name,'occluded_'+key)].append(frame)
                        return
                source = mask.get('source_index',record.get('source_index'))
                contact_uv = None
                if body and camera and target in by_name:
                    mesh = by_name[target]
                    mesh.build()
                    if mesh.tree is not None:
                        from previs_settle import project
                        center = body.matrix_world @ (sum((Vector(p) for p in body.bound_box),Vector())/8)
                        near = mesh.tree.find_nearest(center)[0]
                        if near is not None:
                            contact_uv = project(camera,near)
                observations.append(dict(type=kind, actor=actor.name, actor_label=actor.get('asset_label',actor.name),
                    part=key, object=target, object_label=env.labels.get(target) or (obj.get('asset_label',obj.name) if obj else None),
                    frame=frame, source_index=source, shot=shot, severity_units=distance,
                    severity_ratio=distance/height if distance is not None else None, reason=reason,binding=binding,
                    part_box=bbox(body,camera) if body and camera else None, object_box=bbox(obj,camera) if obj and camera else None,
                    source_box=mask.get('box'),object_contact=contact_uv))
            if contact_visible and row['mode']=='sitting' and (row['gap'] is None or row['gap'] > .18*height):
                flag('seat_unsupported', 'hips', row['object'], row['gap'], 'no_near_seat')
            elif contact_visible and (row['status']=='support_far' or (not before and saved_state in ('support_far','offset_jump'))):
                flag('settle_failed',row['part'],row['object'],abs(row['gap']) if row['gap'] is not None else None,
                     'offset_jump' if saved_state=='offset_jump' else 'support_far')
            feet = [k for k in probes if k.startswith('foot_')]
            if row['mode']=='standing':
                feet = [row['part']] if row['part'] in feet else []
            elif row['mode'] != 'sitting':
                feet = []
            for k in feet if contact_visible else ():
                gap = probes[k]['gap']
                if gap is not None and abs(gap) > .065*height:
                    flag('foot_floating' if gap>0 else 'foot_sunk', k, probes[k]['hit'][1].name, abs(gap))
            for key,obj in parts.items():
                if obj.type != 'MESH' or key.endswith('_bar') or obj.hide_render:
                    continue
                part = FrameMesh(obj,deps,actor.name,True,key)
                for mesh in meshes:
                    if not env.labels[mesh.name]:
                        continue
                    overlap = np.minimum(part.hi,mesh.hi)-np.maximum(part.lo,mesh.lo)
                    if np.min(overlap) <= 1e-6*height:
                        continue
                    if key.startswith(('foot_','shin_')) and not contact_visible and any(
                            probe['hit'] and (probe['hit'][1].name==mesh.name or
                            mesh.lo[2] <= probe['hit'][0].z <= mesh.hi[2]+.035*height)
                            for k,probe in probes.items() if k.startswith('foot_')):
                        continue
                    part.build()
                    mesh.build()
                    if part.tree is None or mesh.tree is None or not mesh.closed:
                        continue
                    threshold = .035*height
                    depth = depth_in_solid(part,mesh,1e-6*height,threshold)
                    if depth > threshold:
                        flag('actor_penetration',key,mesh.name,depth)
            heights[actor] = height
            prop_flags[actor] = flag
        for actor,key,target,amount,binding in props.check(frame,shot,by_name,actors,heights,deps,before):
            prop_flags[actor]('prop_detached',key,target,amount,binding=binding)
        return observations
    for start in range(scene.frame_start,scene.frame_end+1,24):
        for frame in range(start,min(start+24,scene.frame_end+1)):
            scene.frame_set(frame)
            if frame in boundaries:
                shot += 1
            current = measure(frame)
            result.extend(current)
            corrected = [(a,r[str(frame)]['local_delta']) for a,r in receipt.items() if r.get(str(frame),{}).get('offset')]
            if corrected and plan.get('baseline', True):
                for actor,delta in corrected:
                    actor.location -= Vector(delta)
                bpy.context.view_layer.update()
                prior.extend(measure(frame,True))
            else:
                prior.extend(current)
    total = scene.frame_end-scene.frame_start+1
    issues, summary = aggregate(result,total)
    before_issues, _ = aggregate(prior,total)
    counts = {a.name:{k:a.get(k) for k in ('pooh_settle_frames','pooh_settle_airborne','pooh_settle_max_offset',
              'pooh_settle_max_offset_ratio','pooh_settle_modes')} for a in actors}
    # Keep model-only contacts inspectable even when source feet are cropped, occluded
    # or untracked. They never contribute to the confirmed issue counts.
    hidden = []
    rejected = []
    for actor, samples in receipt.items():
        for rec in samples.values():
            if rec['status'] in ('offset_jump','support_far'):
                rejected.append({k:rec[k] for k in ('frame','status','part','gap','height')} | {'actor':actor.name})
            if rec['status'] != 'unknown' or not rec['height']:
                continue
            foot = rec.get('support_foot')
            if not foot or foot['gap'] is None or abs(foot['gap']) <= .065*rec['height']:
                continue
            hidden.append(dict(type='foot_sunk' if foot['gap'] < 0 else 'foot_floating', actor=actor.name,
                     actor_label=actor.get('asset_label',actor.name), part=foot['part'], object=foot['object'],
                     object_label=env.labels.get(foot['object']),frame=rec['frame'], shot=rec['shot'],
                     severity_units=abs(foot['gap']),severity_ratio=abs(foot['gap'])/rec['height'],
                     reason='source_contact_unknown'))
    model_only, _ = aggregate(hidden,total)
    unknown = []
    for (actor,state), frames in unverified.items():
        spans = []
        for f in sorted(set(frames)):
            if spans and spans[-1][1]+1==f:
                spans[-1][1] = f
            else:
                spans.append([f,f])
        unknown.append(dict(actor=actor,status=state,frames=spans))
    # For clean clips show a frame on which the fitter actually acted.
    strongest = max((r for history in receipt.values() for r in history.values()),
                    key=lambda r:abs(r['offset'])/(r['height'] or 1),default={})
    frame = plan.get('comparison_frame')
    if frame is None:
        if issues:
            frame = issues[0]['worst_frame']
        elif strongest.get('offset'):
            frame = strongest['frame']
        else:
            observed = {f for masks in envelopes.values() for f in masks}
            counts_by_frame = Counter(r['frame'] for r in hidden)
            frame = max(sorted(observed),key=lambda f:counts_by_frame[f],default=scene.frame_start)
    source_index = next((r[frame]['source_index'] for r in envelopes.values() if frame in r),None)
    images = render(scene,camera,actors,issues,frame,Path(plan['out']))
    return dict(schema='pooh-actor-environment-v1',issues=issues,summary=summary,frames=total,frame_start=scene.frame_start,
                before_count=len(before_issues),before_settle_issues=before_issues,after_count=len(issues),settle=counts,unverified=unknown,unverified_contacts=model_only,rejected_settle_samples=rejected,
                observation_counts=dict(states),comparison_frame=frame,comparison_source_index=source_index,images=images)


def contact_section(scene, actors, camera, path):
    """Low camera with the opaque set removed. Crossbars are measured BVH surfaces."""
    from previs_settle import Environment, lineage, pose, support
    meshes = Environment(scene).meshes(bpy.context.evaluated_depsgraph_get())
    markers = []
    for parts in actors.values():
        geom = pose(parts)
        if not geom:
            continue
        height,_,feet,anchors,bottoms = geom
        for key in dict.fromkeys([*feet,*anchors,*(k for k in bottoms if k.startswith('shin_'))]):
            point = bottoms[key]
            hit = support(point,height,meshes)
            if not hit:
                continue
            at,mesh = hit
            normal = mesh.tree.find_nearest(at)[1]
            if normal is None:
                continue
            across = camera.matrix_world.to_3x3().col[0]
            across = (across-normal*across.dot(normal)).normalized()
            # Orthographic projection is unchanged by an offset towards the lens.
            front = camera.matrix_world.to_3x3().col[2]*height*.12
            markers.append((at+front-across*height*.12,at+front+across*height*.12,height*.006,False))
            if point.z < at.z-.025*height:
                markers.append((point+front,at+front,height*.012,True))
    hidden = [obj for obj in scene.objects if obj.type=='MESH' and not obj.hide_render
              and not any(o in actors for o in lineage(obj))]
    for obj in hidden:
        obj.hide_render=True
    additions = []
    try:
        mats=[]
        for color in ((1.,.72,.1,1.),(1.,.025,.015,1.)):
            mat=bpy.data.materials.new('Contact review marker')
            mat.diffuse_color=color
            mats.append(mat)
        for a,b,radius,buried in markers:
            delta=b-a
            if delta.length<=1e-9:
                continue
            bpy.ops.mesh.primitive_cylinder_add(vertices=8,radius=radius,depth=delta.length,location=(a+b)/2)
            obj=bpy.context.object
            obj.rotation_euler=delta.to_track_quat('Z','Y').to_euler()
            obj.data.materials.append(mats[int(buried)])
            additions.append(obj)
        scene.camera=camera
        scene.render.filepath=str(path)
        bpy.ops.render.render(write_still=True)
    finally:
        for obj in additions:
            bpy.data.objects.remove(obj,do_unlink=True)
        for obj in hidden:
            obj.hide_render=False


def render(scene, camera, actors, issues, frame, out):
    from bpy_extras.object_utils import world_to_camera_view
    scene.render.engine = 'BLENDER_WORKBENCH'
    render = scene.render
    render.use_border = render.use_crop_to_border = False
    render.image_settings.file_format='PNG'
    render.resolution_percentage = min(100,max(1,round(100*720/max(render.resolution_x,render.resolution_y))))
    scene.display.shading.color_type='MATERIAL'
    scene.display.shading.light='STUDIO'
    images = {}
    if camera:
        scene.camera=camera
        for f in sorted({frame,*(r['worst_frame'] for r in issues)}):
            scene.frame_set(f)
            scene.camera=camera
            path=out/f'camera-{f}.png'
            render.filepath=str(path)
            bpy.ops.render.render(write_still=True)
            images[str(f)] = path.name
    scene.frame_set(frame)
    points = [obj.matrix_world @ Vector(p) for parts in actors.values() for obj in parts.values() if obj.type=='MESH'
              and not obj.hide_render for p in obj.bound_box]
    if points:
        xyz=np.array(points)
        lo,hi = xyz.min(0),xyz.max(0)
        span=max(1e-4,float(max(hi-lo)))
        target=Vector((lo+hi)/2)
        data=bpy.data.cameras.new('Contact review camera')
        cam=bpy.data.objects.new(data.name,data)
        scene.collection.objects.link(cam)
        from previs_settle import Environment, pose, support
        meshes = Environment(scene).meshes(bpy.context.evaluated_depsgraph_get())
        surfaces = []
        for parts in actors.values():
            geom = pose(parts)
            if not geom:
                continue
            height,_,feet,anchors,bottoms = geom
            contact = support(bottoms[(feet or anchors)[0]], height, meshes)
            if contact:
                point,mesh = contact
                normal = mesh.tree.find_nearest(point)[1]
                if normal and abs(normal.z)>.45:
                    surfaces.append((point.copy(),normal if normal.z>0 else -normal,height))
        up = Vector((0,0,1))
        anchor = Vector((target.x,target.y,lo[2]))
        clearance = .20*span
        if surfaces:
            up = Vector(np.median([list(n) for _,n,_ in surfaces],axis=0)).normalized()
            offset = float(np.median([p.dot(up) for p,_,_ in surfaces]))
            anchor = target - up*(up.dot(target)-offset)
            clearance = .35*float(np.median([h for _,_,h in surfaces]))
        across = Vector((.32,-1,0))
        across = (across-up*across.dot(up)).normalized()
        cam.location = anchor + across*(2*span) - up*clearance
        cam.rotation_euler=(target-cam.location).to_track_quat('-Z','Y').to_euler()
        data.type='ORTHO'
        data.ortho_scale=span*2
        data.clip_start=span*.0001
        data.clip_end=span*20
        scene.camera=cam
        for _ in range(3):
            bpy.context.view_layer.update()
            uv=[world_to_camera_view(scene,cam,p) for p in points]
            extent=max(max(abs(v.x-.5),abs(v.y-.5)) for v in uv)*2
            data.ortho_scale *= max(.1,extent*1.15)
        render.filepath=str(out/'below-floor.png')
        bpy.ops.render.render(write_still=True)
        images['below_floor']='below-floor.png'
        contact_section(scene,actors,cam,out/'contact-section.png')
        images['contact_section']='contact-section.png'
        (out/'below-camera.json').write_text(json.dumps(dict(matrix=[list(v) for v in cam.matrix_world],
               scale=data.ortho_scale,near=data.clip_start,far=data.clip_end)))
    return images


if __name__=='__main__':
    plan=json.loads(Path(sys.argv[sys.argv.index('--')+1]).read_bytes())
    sys.path.insert(0,plan['scripts'])
    if plan.get('import_glb'):
        bpy.ops.wm.read_factory_settings(use_empty=True)
        import struct
        with Path(plan['import_glb']).open('rb') as stream:
            size = struct.unpack_from('<I',stream.read(20),12)[0]
            nodes = json.loads(stream.read(size)).get('nodes',[])
        metadata = [n['extras'] for n in nodes if n.get('extras',{}).get('pooh_settle_fps')]
        scene = bpy.context.scene
        if metadata:
            fps = metadata[0]['pooh_settle_fps']
            scene.render.fps = max(1,round(fps))
            scene.render.fps_base = scene.render.fps / fps
        bpy.ops.import_scene.gltf(filepath=plan['import_glb'])
        frames = [int(f) for m in metadata for f in json.loads(m.get('pooh_settle_samples','{}'))]
        if frames:
            scene.frame_start,scene.frame_end = min(frames),max(frames)
        elif bpy.data.actions:
            scene.frame_start = int(min(a.frame_range[0] for a in bpy.data.actions))
            scene.frame_end = int(np.ceil(max(a.frame_range[1] for a in bpy.data.actions)))
        else:
            scene.frame_end = scene.frame_start
    result=inspect_scene(plan)
    (Path(plan['out'])/'measurements.json').write_text(json.dumps(result,allow_nan=False))

