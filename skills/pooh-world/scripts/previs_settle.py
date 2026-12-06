"""Blender world-space support queries and carrier-only animation edits."""
from collections import Counter
import json
import os
from pathlib import Path
from statistics import median

import bpy
import numpy as np
from bpy_extras.object_utils import world_to_camera_view
from mathutils import Vector

from previs_intersections import FrameMesh
from previs_support import classify, contact, mask_state, replacement, smooth


def lineage(obj):
    while obj:
        yield obj
        obj = obj.parent


def actor_parts(carrier):
    parts = {'carrier': carrier}
    segments = {f'{limb}_{side}' for limb in ('thigh','shin','foot','hand','forearm','upper_arm') for side in ('L','R')}
    for obj in carrier.children_recursive:
        if obj.type != 'MESH':
            continue
        # Older standard figures predate the part property.
        key = obj.get('pooh_previs_part') or obj.name.rsplit('__', 1)[-1]
        if key in ('hips', 'chest', 'head') or key in segments:
            parts.setdefault(key, obj)
    return parts


class Environment:
    def __init__(self, scene):
        self.static = {}
        self.dynamic = []
        self.labels = {}
        self.roots = {}
        deps = bpy.context.evaluated_depsgraph_get()
        for obj in scene.objects:
            if obj.type != 'MESH':
                continue
            chain = list(lineage(obj))
            # Labelled held assemblies are independent assets even when parented to a hand.
            root = None
            for node in chain:
                if node.get('pooh_actor') or node.get('pooh_previs_part'):
                    break
                if node.get('asset_label') or node.get('pooh_held_by') or node.get('held_by'):
                    root = node
                    break
            if root is None and any(o.get('pooh_actor') or o.get('pooh_previs_part') for o in chain):
                continue
            root = root or obj
            self.labels[obj.name] = root.get('asset_label')
            self.roots[obj.name] = root
            if (obj.modifiers or obj.data.shape_keys or obj.data.animation_data or
                    any(o.animation_data or o.constraints for o in chain)):
                self.dynamic.append(obj)
            elif not obj.hide_render:
                self.static[obj.name] = FrameMesh(obj, deps, root.name, False, None)

    def meshes(self, deps):
        return [*self.static.values(), *(FrameMesh(o, deps, self.roots[o.name].name, False, None)
                for o in self.dynamic if not o.evaluated_get(deps).hide_render)]


def support(point, height, meshes):
    """Start above a mildly buried contact. Compare top faces, including single-sided slabs."""
    x, y, z = point
    upper = z + .5*height
    best = None
    for mesh in meshes:
        if not (mesh.lo[0] <= x <= mesh.hi[0] and mesh.lo[1] <= y <= mesh.hi[1] and mesh.lo[2] <= upper):
            continue
        mesh.build()
        if mesh.tree is None:
            continue
        epsilon = max(height*1e-6, abs(mesh.hi[2])*2e-7, 1e-10)
        origin = max(upper,mesh.hi[2])+epsilon
        # Entering a closed component from above identifies its upper skin even
        # when the source artist wound all faces inwards (or mirrored the mesh).
        entering = True
        while origin >= mesh.lo[2]-epsilon:
            hit, normal, _, _ = mesh.tree.ray_cast((x, y, origin), (0, 0, -1))
            if hit is None:
                break
            top = (entering or not mesh.closed) and abs(normal.z) >= .45
            if top and hit.z <= upper+epsilon:
                same_layer = best is not None and abs(hit.z-best[0].z) <= .035*height
                if best is None or (hit.z > best[0].z if same_layer else abs(hit.z-z) < abs(best[0].z-z)):
                    best = (hit, mesh)
                if hit.z <= z:
                    break
            if abs(normal.z)>1e-5:
                entering = not entering
            origin = min(hit.z,origin)-epsilon
    return best


def pose(parts, baseline=0.):
    carrier = parts['carrier']
    shift = Vector((0, 0, baseline))
    centers, bottoms, legs = {}, {}, []
    for key, obj in parts.items():
        if key == 'carrier':
            continue
        corners = [obj.matrix_world @ Vector(v) - shift for v in obj.bound_box]
        centers[key] = sum(corners, Vector()) / 8
        bottom = min(v.z for v in corners)
        # Average the low face vertices. On a rotated foot this is the toe/heel edge.
        low = [v for v in corners if v.z < bottom+max(1e-9, (max(v.z for v in corners)-bottom)*.015)]
        bottoms[key] = sum(low, Vector()) / len(low)
    scale = carrier.matrix_world.to_scale()
    height = carrier.get('pooh_person_height', 0)*abs(scale.z)
    if not height:
        # The standard chest remains rigid in seated and lying poses.
        chest = parts.get('chest')
        height = (chest.dimensions.length/.43 if chest else 0)
    if height <= 1e-9 or not centers:
        return None
    for side in ('L', 'R'):
        thigh, shin = parts.get('thigh_'+side), parts.get('shin_'+side)
        if thigh and shin:
            def end(obj, axis):
                z = (max if axis > 0 else min)(p[2] for p in obj.bound_box)
                return obj.matrix_world @ Vector((0, 0, z)) - shift
            knee = (end(thigh, -1)+end(shin, 1))/2
            legs.append((end(thigh, 1), knee, end(shin, -1)))
            bottoms['knee_'+side] = knee.copy()
            bottoms['knee_'+side].z = min(max(knee.z-height*.05, bottoms['thigh_'+side].z), knee.z)
    mode = classify(centers.get('hips'), centers.get('chest'), legs, height)
    feet = sorted((k for k in bottoms if k.startswith('foot_')), key=lambda k: bottoms[k].z)
    choices = {'standing': feet[:1], 'sitting': ['hips'], 'kneeling': [k for k in bottoms if k.startswith('knee_')],
               'lying': [k for k in ('chest','hips') if k in bottoms]}
    anchors = choices[mode] or ['chest' if 'chest' in centers else min(bottoms, key=lambda k: bottoms[k].z)]
    return height, mode, feet, anchors, bottoms


def project(camera, point):
    if camera is None:
        return None
    p = world_to_camera_view(bpy.context.scene, camera, point)
    return (p.x, 1-p.y) if p.z > 0 else None


def legacy_box(root, entry, reg):
    path = (root / entry['mask']).resolve()
    if not path.is_relative_to(root) or not path.is_file():
        return None
    image = bpy.data.images.load(str(path), check_existing=False)
    try:
        w, h = image.size
        if [w,h] != reg['grid_size']:
            return None
        pixels = np.empty(w*h*4, dtype=np.float32)
        image.pixels.foreach_get(pixels)
        yy, xx = np.nonzero(pixels.reshape(h,w,4)[::-1,:,0] > .01)
        if not len(xx):
            return None
        l,t,r,b = reg['source_rect_xyxy']
        W,H = reg['source_size']
        return dict(box=[(l+xx.min()*(r-l)/w)/W,(t+yy.min()*(b-t)/h)/H,
                         (l+(xx.max()+1)*(r-l)/w)/W,(t+(yy.max()+1)*(b-t)/h)/H],
                    unclear=bool(yy.max() >= h-1))
    finally:
        bpy.data.images.remove(image)


def mask_observation(value):
    if isinstance(value, dict):
        return value
    if value is None:
        return {}
    # Explicit arrays are registered full original-camera masks (top row first).
    pixels = np.asarray(value)
    if pixels.ndim != 2:
        raise ValueError('Supply a 2D registered mask or a source-camera box record')
    y,x = np.nonzero(pixels)
    if not len(x):
        return {}
    h,w = pixels.shape
    return dict(box=[x.min()/w,y.min()/h,(x.max()+1)/w,(y.max()+1)/h],unclear=bool(y.max()==h-1))


def route_masks(track, carrier, scene, workspace=None):
    ws = Path(workspace or os.getenv('SPATIAL_WORKSPACE') or Path.cwd()).resolve()
    folder = ws/'work/motion-observations'
    root = (ws/'evidence/reconstruction').resolve()
    fps = scene.render.fps/scene.render.fps_base
    times = json.loads(carrier.get('pooh_pose_times', '{}'))
    masks, cuts = {}, set()
    manifest = root/'manifest.json'
    sampling = json.loads(manifest.read_bytes()).get('sampling',{}) if manifest.is_file() else {}
    origin_frame = scene.frame_start-fps*sampling.get('timestamp_origin_seconds',0.)
    for path in sorted(folder.glob('routes-*.json'), key=lambda p:p.stat().st_mtime):
        route = json.loads(path.read_bytes())
        if track not in route.get('observed_frames', {}):
            continue
        rows = route.get('frames', [])
        if not rows:
            continue
        # Use measured follow timing where available, including clips with a nonzero PTS origin.
        origins = [times[str(r['source_index'])]*fps-r['pts']*fps for r in rows if str(r['source_index']) in times]
        origin = median(origins) if origins else origin_frame
        cut_indices = set(route.get('cut_indices', []))
        for r in rows:
            index = r['source_index']
            frame = round(times[str(index)]*fps if str(index) in times else origin+r['pts']*fps)
            if index in cut_indices:
                cuts.add(frame)
            entry = r['tracks'].get(track,{})
            reg = r['registration']
            if reg.get('status') != 'matched' or entry.get('status') != 'observed':
                continue
            if frame in masks and masks[frame].get('mask') == entry.get('mask'):
                continue
            obs = entry.get('contact_mask') or legacy_box(root, entry, reg)
            if obs:
                masks[frame] = dict(obs, source_index=index, pts=r['pts'], mask=entry.get('mask'))
    return masks, cuts


def observation(parts, camera, mask, meshes, baseline=0.):
    geometry = pose(parts, baseline)
    if geometry is None:
        return dict(status='unknown', mode='unknown', height=0., gap=None, object=None, part=None), {}
    height, mode, feet, anchors, bottoms = geometry
    probes = {}
    joints = [k for k in bottoms if k in ('hips','knee_L','knee_R')]
    for key in dict.fromkeys([*anchors, *feet, *joints, *(k for k in bottoms if k in ('hand_L','hand_R') and mode in ('kneeling','lying'))]):
        point = bottoms[key]
        hit = support(point, height, meshes)
        probes[key] = dict(point=point, gap=point.z-hit[0].z if hit else None, hit=hit)
    anchor = min(anchors, key=lambda k: (probes[k]['gap'] if probes[k]['gap'] is not None else float('inf')))
    primary = probes[anchor]
    lowest = probes[feet[0]] if feet else primary
    uv = project(camera, lowest['hit'][0]) if lowest['hit'] else None
    box = mask.get('box')
    # A registered source box must belong to this projected person. A model foot behind
    # foreground furniture cannot establish flight from the bottom of the visible torso.
    center = project(camera, parts.get('chest', parts['carrier']).matrix_world.translation-Vector((0,0,baseline)))
    unclear = (mask.get('unclear') or not center or not box or
               not box[0]-.08 <= center[0] <= box[2]+.08)
    if not unclear and camera:
        eye = camera.matrix_world.translation
        delta = lowest['point']-eye
        hit, position, normal, _, front, _ = bpy.context.scene.ray_cast(bpy.context.evaluated_depsgraph_get(), eye,
                                delta.normalized(), distance=max(0.,delta.length-.04*height))
        if hit and parts['carrier'] not in lineage(front):
            same_support = lowest['hit'] and (front.name == lowest['hit'][1].name or
                           (abs(normal.z) > .45 and abs(position.z-lowest['hit'][0].z) < .06*height))
            if not same_support:
                unclear = True
    foot_uv = project(camera, lowest['point'])
    head = parts.get('head')
    head_uv = project(camera, head.matrix_world.translation-Vector((0,0,baseline))) if head else None
    if box and foot_uv and head_uv:
        # A head-only SAM mask behind a desk cannot distinguish jumping from hidden legs.
        projected_height = abs(foot_uv[1]-head_uv[1])
        if box[3]-box[1] < .48*projected_height and foot_uv[1] > box[3]+.04:
            unclear = True
        if ((box[0] <= .005 and foot_uv[0] < .01) or (box[2] >= .995 and foot_uv[0] > .99)):
            unclear = True
    state = mask_state(box, uv[1] if uv and 0 <= uv[0] <= 1 else None, unclear=unclear)
    if state == 'airborne':
        # A cropped lower leg or a poorly aligned face mask can mimic a jump.
        pad = max(.035, .18*(box[3]-box[1]))
        if (not foot_uv or not head_uv or not 0 <= foot_uv[1] <= 1 or
                foot_uv[1] > box[3]+pad or head_uv[1] > box[3]+pad or
                (lowest['gap'] is not None and lowest['gap'] < -.045*height)):
            state = 'unknown'
    status = contact(mode, primary['gap'], height) if state == 'visible' else state
    support_foot = None
    if feet and mode in ('sitting','standing'):
        foot = min(feet, key=lambda k: probes[k]['gap'] if probes[k]['gap'] is not None else float('inf'))
        hit = probes[foot]['hit']
        support_foot = dict(part=foot, gap=probes[foot]['gap'], object=hit[1].name if hit else None)
    return dict(status=status, mode=mode, height=height, gap=primary['gap'], part=anchor, support_foot=support_foot,
                object=primary['hit'][1].name if primary['hit'] else None), probes


def settle(parts, track, camera=None, *, source_masks=None, cut_frames=(), workspace=None):
    """source_masks maps Blender frame to {box:[left,top,right,bottom], unclear?, source_index?}.
    Coordinates are normalized original-camera pixels, Y down. Default: registered route evidence.
    """
    scene = bpy.context.scene
    carrier = parts['carrier']
    saved = scene.frame_current, scene.frame_subframe
    camera = camera or next((o for o in scene.objects if o.type=='CAMERA' and o.get('pooh_source')=='video'), None)
    cuts = set(cut_frames) | {m.frame for m in scene.timeline_markers if m.camera}
    previous = json.loads(carrier.get('pooh_settle_samples', '{}'))
    mask_origin = 'explicit' if source_masks is not None else 'routes'
    if source_masks is None:
        source_masks, route_cuts = route_masks(track, carrier, scene, workspace)
        cuts.update(route_cuts)
        for tid,intervals in json.loads(carrier.get('pooh_follow_track_ranges','{}')).items():
            if tid != track:
                other, boundaries = route_masks(tid, carrier, scene, workspace)
                cuts.update(boundaries)
                for start,end in intervals:
                    cuts.add(start)
                    source_masks.update({f:obs for f,obs in other.items() if start <= f <= end and f not in source_masks})
        if carrier.get('pooh_settle_mask_origin') == 'explicit':
            mask_origin = 'explicit'
            for rec in previous.values():
                if rec.get('source_box'):
                    source_masks[rec['frame']] = dict(box=rec['source_box'],unclear=rec.get('source_unclear',False),
                                                       source_index=rec.get('source_index'))
    if previous:
        cuts.update(int(a) for a,r in previous.items() if str(int(a)-1) in previous and
                    previous[str(int(a)-1)]['shot'] != r['shot'])
    env = Environment(scene)
    rows, positions = [], []
    shot = 0
    try:
        for frame in range(scene.frame_start, scene.frame_end+1):
            scene.frame_set(frame)
            shot += frame in cuts
            prior = previous.get(str(frame), {})
            old = Vector(prior.get('local_delta',(0,0,0)))
            parent = (carrier.parent.matrix_world @ carrier.matrix_parent_inverse).to_3x3() if carrier.parent else None
            baseline = (parent @ old if parent else old).z
            mask = mask_observation(source_masks.get(frame))
            row, _ = observation(parts, camera, mask, env.meshes(bpy.context.evaluated_depsgraph_get()), baseline)
            row.update(frame=frame, shot=shot, source_index=mask.get('source_index'))
            if mask.get('box'):
                row['source_box'] = list(mask['box'])
                row['source_unclear'] = bool(mask.get('unclear'))
            rows.append(row)
            up = Vector((0,0,1))
            local_up = parent.inverted() @ up if parent else up
            positions.append((tuple(carrier.location), local_up*baseline, local_up))
        # Legacy clips animate invisible actors down to a tiny fraction of their
        # own size. Contact distances at that scale cannot describe a visible person.
        full_height = max((row['height'] for row in rows), default=0.)
        for row in rows:
            if row['height'] < .001*full_height:
                row.update(status='unknown', mode='unknown', gap=None, support_foot=None,
                           reason='scaled_out_of_scene')
        smooth(rows)
        for row in rows:
            eps = 1e-6*row['height']
            prior = previous.get(str(row['frame']),{})
            if abs(row['offset']) <= eps:
                row['offset'] = 0.
            elif row['status']==prior.get('status') and abs(row['offset']-prior['offset']) <= eps:
                # Float32 world transforms can change the last bit on a second BVH query.
                row['offset'] = prior['offset']
            if (row.get('gap') is not None and prior.get('gap') is not None and
                    row['object']==prior['object'] and abs(row['gap']-prior['gap']) <= eps):
                row['gap'] = prior['gap']
        # Sample before inserting any keys, so changing one frame cannot affect the next baseline.
        axes = {i for r, (_, old, up) in zip(rows, positions) for i in range(3)
                if abs(old[i]) > 1e-10 or abs(up[i]*r['offset']) > 1e-10}
        for row, (pos, old, up) in zip(rows, positions):
            delta = up*row['offset']
            row['local_delta'] = list(delta)
            dest = replacement(pos, old, delta)
            for i in axes:
                carrier.location[i] = dest[i]
                carrier.keyframe_insert('location', index=i, frame=row['frame'])
        # Prevent a Bezier overshoot or subframe blend across an editorial cut.
        if axes:
            action = carrier.animation_data.action
            for curve in action.fcurves:
                if curve.data_path == 'location' and curve.array_index in axes:
                    for key in curve.keyframe_points:
                        if scene.frame_start <= key.co.x <= scene.frame_end:
                            key.interpolation = 'CONSTANT' if key.co.x + 1 in cuts else 'LINEAR'
        carrier['pooh_settle_samples'] = json.dumps({r['frame']:r for r in rows},separators=(',',':'),allow_nan=False)
        carrier['pooh_settle_frames'] = sum(abs(r['offset']) > 1e-6*r['height'] for r in rows)
        carrier['pooh_settle_airborne'] = sum(r['status']=='airborne' for r in rows)
        carrier['pooh_settle_max_offset'] = max((abs(r['offset']) for r in rows), default=0.)
        carrier['pooh_settle_max_offset_ratio'] = max((abs(r['offset'])/r['height'] for r in rows if r['height']), default=0.)
        carrier['pooh_settle_modes'] = json.dumps(dict(Counter(r['mode'] for r in rows)))
        carrier['pooh_settle_track'] = str(track)
        carrier['pooh_settle_mask_origin'] = mask_origin
        carrier['pooh_settle_fps'] = scene.render.fps/scene.render.fps_base
        return {k:carrier[k] for k in carrier.keys() if k.startswith('pooh_settle_') and k!='pooh_settle_samples'}
    finally:
        scene.frame_set(saved[0], subframe=saved[1])

