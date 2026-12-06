"""Reusable authoring helper for coding agents; no human-only joint assumptions."""
import bpy
from mathutils import Matrix, Vector
from spatial_harness.previs.stable_articulation import solve


def create_rig(name, points, bones, frames, reference_index=0, break_before=()):
    """Create a new fixed-size rig from Blender-world joint observations.

    bones are parent-first (name,start_joint,end_joint,parent_name or None).
    frames must already use the shared source timeline. Caller skins the coded
    asset, declares this rig in execute_animation_script and checks residuals.
    Shot cuts are explicit; interpolation into a cut holds the preceding pose.
    """
    import math
    frames = list(frames)
    if bpy.context.mode != 'OBJECT':
        raise ValueError('Create the rig in Object mode')
    if len(frames) != len(points) or not frames or any(not math.isfinite(f) for f in frames) or any(b <= a for a,b in zip(frames,frames[1:])):
        raise ValueError('Strictly increasing source frames required')
    if name in bpy.data.objects:
        raise ValueError('Use a new candidate: rig already exists')
    result = solve(points, bones, reference_index, break_before)
    old_active = bpy.context.view_layer.objects.active
    old_selected = list(bpy.context.selected_objects)
    arm = bpy.data.armatures.new(name)
    rig = bpy.data.objects.new(name, arm)
    bpy.context.collection.objects.link(rig)
    for ob in old_selected: ob.select_set(False)
    rig.select_set(True)
    bpy.context.view_layer.objects.active = rig
    try:
        bpy.ops.object.mode_set(mode='EDIT')
        definitions = {row[0]: row for row in bones}
        for j, (bone, a, b, parent) in enumerate(bones):
            eb = arm.edit_bones.new(bone)
            # New edit bones have zero length; setting matrix before endpoints
            # loses the requested axis in Blender. Define endpoints first.
            eb.head = Vector(result['heads'][reference_index,j])
            eb.tail = Vector(result['tails'][reference_index,j])
            eb.align_roll(Vector(result['rotations'][reference_index,j,:,2]))
            if parent:
                eb.parent = arm.edit_bones[parent]
                eb.use_connect = a == definitions[parent][2]
        bpy.ops.object.mode_set(mode='OBJECT')
        previous = {}
        for t, frame in enumerate(frames):
            if t in break_before: previous.clear()
            for j, (bone, _, _, _) in enumerate(bones):
                pb = rig.pose.bones[bone]
                pb.rotation_mode = 'QUATERNION'
                matrix = Matrix(result['rotations'][t,j].tolist()).to_4x4()
                matrix.translation = Vector(result['heads'][t,j])
                pb.matrix = matrix
                pb.scale = (1,1,1)
                if bone in previous and pb.rotation_quaternion.dot(previous[bone]) < 0:
                    pb.rotation_quaternion.negate()
                previous[bone] = pb.rotation_quaternion.copy()
                for prop in ('location', 'rotation_quaternion', 'scale'):
                    pb.keyframe_insert(prop, frame=frame)
                bpy.context.view_layer.update()
        # Preserve interpolation for fast motions; never clamp angular speed.
        cuts = {frames[i-1] for i in break_before if i > 0}
        for curve in rig.animation_data.action.fcurves:
            for key in curve.keyframe_points:
                key.interpolation = 'CONSTANT' if key.co.x in cuts else 'LINEAR'
        rig['spatial_fixed_dimensions'] = True
        rig['spatial_motion_verified'] = False
        rig['spatial_endpoint_residual_max'] = result['endpoint_residual_max']
        rig['spatial_break_frames'] = [float(frames[i]) for i in break_before]
    finally:
        if rig.mode != 'OBJECT': bpy.ops.object.mode_set(mode='OBJECT')
        rig.select_set(False)
        for ob in old_selected: ob.select_set(True)
        bpy.context.view_layer.objects.active = old_active
    return rig, {k: result[k] for k in ('lengths', 'endpoint_residual_max', 'endpoint_residual_median', 'motion_verified')}
