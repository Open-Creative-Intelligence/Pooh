"""Read-only evaluated-frame diagnostics, including between sparse observations.

Large rotations are review requests, not proof of bad motion. No speed clamp or
animation edits happen here. Mesh self-intersection/visual fidelity remain unknown.
"""
import math
import bpy
import numpy as np


def inspect(names, start, end, fps, origin_seconds=0., max_samples=1201):
    if not math.isfinite(start + end + fps) or end < start or fps <= 0:
        raise ValueError('Invalid stability timeline')
    scene = bpy.context.scene
    old_frame, old_subframe = scene.frame_current, scene.frame_subframe
    objects = {}
    missing = []
    for name in names:
        ob = bpy.data.objects.get(name)
        if ob is None:
            missing.append(name)
            continue
        objects[ob.name] = ob
        for mod in ob.modifiers:
            if mod.type == 'ARMATURE' and mod.object:
                objects[mod.object.name] = mod.object
        parent = ob.parent
        while parent:
            objects[parent.name] = parent
            parent = parent.parent
    count = max(1, math.ceil((end-start)*2)+1)
    complete = count <= max_samples
    samples = np.linspace(start, end, min(count, max_samples))
    issues, counts, peaks = [], {}, {}
    previous, baseline_scale = {}, {}
    def issue(kind, name, frame, value, severity):
        counts[kind] = counts.get(kind, 0)+1
        peaks[kind] = max(peaks.get(kind, 0), float(value))
        if len(issues) < 48:
            issues.append({'kind': kind, 'object': name, 'frame': float(frame),
                           'time_seconds': origin_seconds+(frame-1)/fps,
                           'value': float(value), 'severity': severity})
    try:
        for frame in samples:
            scene.frame_set(math.floor(frame), subframe=frame%1)
            dg = bpy.context.evaluated_depsgraph_get()
            for name, source in objects.items():
                ob = source.evaluated_get(dg)
                entries = [(name, ob.matrix_world, source)]
                if ob.type == 'ARMATURE':
                    for pb in ob.pose.bones:
                        label = name+'/'+pb.name
                        world = ob.matrix_world @ pb.matrix
                        entries.append((label, world, source))
                        if min(abs(v) for v in world.to_scale()) < 1e-6:
                            continue
                        if pb.parent and pb.bone.use_connect:
                            gap = (pb.head-pb.parent.tail).length/max(pb.bone.length, 1e-8)
                            if gap > 1e-4: issue('disconnected_joint', label, frame, gap, 'error')
                        if source.get('spatial_fixed_dimensions'):
                            stretch = abs((pb.tail-pb.head).length/max(pb.bone.length, 1e-8)-1)
                            if stretch > .005: issue('bone_length_change', label, frame, stretch, 'error')
                for label, matrix, owner in entries:
                    arr = np.asarray(matrix)
                    if not np.isfinite(arr).all():
                        issue('nonfinite_transform', label, frame, 1, 'error')
                        continue
                    loc, quat, scale = matrix.decompose()
                    scale = np.abs(np.array(scale))
                    # Hidden roots intentionally use scale=0. A visibility edge
                    # is not a body-size error, and has no valid orientation.
                    if np.min(scale) < 1e-6:
                        previous.pop(label, None)
                        continue
                    if label not in baseline_scale: baseline_scale[label] = scale
                    change = float(np.max(np.abs(scale/baseline_scale[label]-1)))
                    if change > .05 and not owner.get('spatial_allow_scale_animation'):
                        issue('scale_change', label, frame, change, 'review')
                    if label in previous:
                        prev_q, prev_f = previous[label]
                        dot = min(1., abs(quat.dot(prev_q)))
                        angle = math.degrees(2*math.acos(dot))
                        # The threshold locates suspicious intervals only; even
                        # a legitimate fast action can exceed it.
                        if angle > 60:
                            cut = any(prev_f < f <= frame for f in owner.get('spatial_break_frames', []))
                            if not cut: issue('large_rotation_step', label, frame, angle, 'review')
                    previous[label] = (quat.copy(), frame)
    finally:
        scene.frame_set(old_frame, subframe=old_subframe)
    hard = {'disconnected_joint', 'bone_length_change', 'nonfinite_transform'}
    applicable = bool(objects)
    structural_passed = applicable and not missing and complete and not any(counts.get(k) for k in hard)
    return {'applicable': applicable, 'sample_count': len(samples), 'sampling_complete': complete,
            'sample_step_frames': float(samples[1]-samples[0]) if len(samples)>1 else 0.,
            'structural_passed': structural_passed,
            'needs_review': bool(counts or missing or not complete or not applicable),
            'counts': counts, 'peaks': peaks, 'issues': issues, 'missing_objects': missing,
            'motion_verified': False,
            'limitations': 'Transforms and declared connected bones only; no skin-surface, contact or visual fidelity proof. Large rotations and scale changes require source-frame review, not automatic smoothing.'}
