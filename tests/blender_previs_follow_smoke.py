"""previs_person.follow() keys the full figure to observed camera-space directions, in a headless Blender process."""
import hashlib
import json
import tempfile
import math
import struct
import sys
from pathlib import Path

import bpy
from mathutils import Matrix, Vector

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'skills/pooh-world/scripts'))
import previs_person

scene = bpy.context.scene
camera = bpy.data.objects.new('Video source', bpy.data.cameras.new('Video lens'))
scene.collection.objects.link(camera)
camera.location = (0.5, 6, 1.4)
camera.rotation_euler = Vector((-0.5, -6, -0.4)).to_track_quat('-Z', 'Y').to_euler()
person = previs_person.build('Fighter', height=1.8, representation='full')
previs_person.stand(person, height=1.8, at=(0, 0, 0), facing_deg=25)   # the carrier keeps its own turn
bpy.context.view_layer.update()

# Wanted world directions for frame 10: facing the camera's side, right arm raised forward, left knee bent.
up = Vector((0, 0, 1))
front = Vector((0.3, 1, 0)).normalized()
want = {'chest_front': front, 'spine_up': up, 'head_front': Vector((0.6, 1, -0.1)).normalized(),
        'upper_arm_R': Vector((0.2, 1, 0.3)).normalized(), 'forearm_R': Vector((0, 0.4, 1)).normalized(),
        'hand_R': Vector((0, 0.2, 1)).normalized(), 'upper_arm_L': -up, 'forearm_L': Vector((0, 0.3, -1)).normalized(),
        'thigh_L': Vector((0, 1, -1)).normalized(), 'shin_L': -up, 'foot_L': front,
        'thigh_R': -up, 'shin_R': Vector((0, -0.3, -1)).normalized()}   # foot_R unseen, hand_L unseen
scene.frame_set(11)
cam = camera.matrix_world.to_3x3()
blender_to_cv = Matrix(((1, 0, 0), (0, -1, 0), (0, 0, -1)))
def to_camera(v):
    c = blender_to_cv @ (cam.inverted() @ v)
    return {'camera': list(c)}
report = {'frames': {'p0-o0': {
    '10': {'status': 'observed', 'source': 'sam3d_body', 'parts': {k: to_camera(v) for k, v in want.items()}},
    '11': {'status': 'observed', 'source': 'mediapipe_2d', 'parts': {'thigh_L': {'image': [0, 1]}}},
    '12': {'status': 'torso_outside_mask'},
    '13': {'status': 'observed', 'source': 'mediapipe_3d', 'parts': {
        k: to_camera(-up if k == 'forearm_R' else v) for k, v in want.items()}}}}}
before = person['foot_R'].matrix_world.copy()
try:
    previs_person.follow(person, report, 'p0-o0', camera)
except ValueError:
    pass
else:
    raise AssertionError('Edited in-memory reports must be refused')
with tempfile.TemporaryDirectory() as folder:
    raw = json.dumps(report).encode()
    digest = hashlib.sha256(raw).hexdigest()
    path = Path(folder) / 'work/motion-observations' / f'poses-{digest}.json'
    path.parent.mkdir(parents=True)
    path.write_bytes(raw)
    filtered = previs_person.follow(person, str(path), 'p0-o0', camera, sources=('sam3d_body', 'mediapipe_2d'))
    assert filtered['keyed'] == [10] and filtered['sources'] == {'sam3d_body': 1}, filtered
    result = previs_person.follow(person, path, 'p0-o0', camera)
    meta = person['carrier']
    assert meta['pooh_pose_report'] == str(path.relative_to(folder))
    assert meta['pooh_pose_report_sha256'] == digest
    assert meta['pooh_follow_frames'] == 2
    assert json.loads(meta['pooh_follow_source_indices']) == [10, 13]
    assert json.loads(meta['pooh_follow_sources']) == result['sources'] == {'sam3d_body': 1, 'mediapipe_3d': 1}
    assert json.loads(meta['pooh_follow_limb_frames']) == result['limb_frames']
    assert result['limb_frames']['forearm_R'] == 2 and result['limb_frames']['foot_R'] == 0
    export = Path(folder) / 'follow.glb'
    bpy.ops.export_scene.gltf(filepath=str(export), export_extras=True)
    glb = export.read_bytes()
    size, = struct.unpack_from('<I', glb, 12)
    nodes = json.loads(glb[20:20 + size])['nodes']
    extras = next(node['extras'] for node in nodes if node['name'] == meta.name)
    for key in ('pooh_pose_report', 'pooh_pose_report_sha256', 'pooh_follow_frames',
                'pooh_follow_sources', 'pooh_follow_limb_frames', 'pooh_follow_source_indices'):
        assert extras[key] == meta[key], key
    scene.frame_set(14)
    arm_axis = (person['forearm_R'].matrix_world.to_3x3() @ Vector((0, 0, -1))).normalized()
    assert (arm_axis + up).length < .001
    counts = person['carrier']['pooh_pose_key_counts']
    assert counts['forearm_R'] == 1 and counts['foot_R'] == 0
    # A second, narrower call keeps the first call's original source indices in the exported coverage.
    previs_person.follow(person, path, 'p0-o0', camera, sources=('mediapipe_3d',))
    assert json.loads(meta['pooh_follow_source_indices']) == [10, 13]
    assert list(json.loads(meta['pooh_pose_times'])) == ['13']
    path.write_bytes(raw + b' ')
    try:
        previs_person.follow(person, path, 'p0-o0', camera)
    except ValueError as error:
        assert 'checksum' in str(error)
    else:
        raise AssertionError('Modified report must be refused')
assert result['keyed'] == [10, 13] and result['skipped'] == 2, result
scene.frame_set(11)
bpy.context.view_layer.update()

def axis(name, local=(0, 0, -1)):
    return (person[name].matrix_world.to_3x3() @ Vector(local)).normalized()
def near(a, b, tol=1e-3):
    assert (a - b).length < tol, (tuple(a), tuple(b))
for name, v in want.items():
    if name in ('chest_front', 'head_front'):
        near(axis(name.split('_')[0], (0, 1, 0)), v)   # the head keeps its observed tilt
    elif name == 'spine_up':
        near(axis('chest', (0, 0, 1)), v)
    elif name == 'foot_L':
        near(axis(name, (0, 1, 0)), v)
    else:
        near(axis(name), v)

# Segments join end to end: each block's distal end is the next block's proximal end.
def ends(name):
    o = person[name]; half = previs_person.LIMB[name.rsplit('_', 1)[0]][2] * 1.8 / 2
    c = o.matrix_world.translation; d = axis(name)
    return c - d * half, c + d * half
for chain in (('upper_arm_R', 'forearm_R', 'hand_R'), ('thigh_L', 'shin_L')):
    for a, b in zip(chain, chain[1:]):
        near(ends(a)[1], ends(b)[0], 1e-3)
# The shoulder stays on the chest, and unseen parts were not keyed.
assert person['foot_R'].animation_data is None or not any(
    fc.data_path.startswith('rotation') for fc in person['foot_R'].animation_data.action.fcurves), 'foot_R was keyed'
assert person['hand_L'].animation_data is None or not person['hand_L'].animation_data.action, 'hand_L was keyed'
near(person['foot_R'].matrix_world.translation, before.translation, 1e-3)
with tempfile.TemporaryDirectory() as folder:
    frame = dict(report['frames']['p0-o0']['10'])
    labels = {p: 'inferred' for p in frame['parts']}
    labels.update(shoulder_line='mask_supported_2d', upper_arm_R='mask_supported_2d')
    frame['projection_evidence'] = {'parts': labels}
    # A fitted actor already has narrower shoulder sockets and a keyed leg. A crop may guide the
    # projected shoulder line without resetting either to the fresh mannequin's default.
    scene.frame_set(15)
    for side, amount in [('L', .04), ('R', -.04)]:
        arm = person[f'upper_arm_{side}']
        arm.location.x += amount
        arm.keyframe_insert('location', frame=15)
    bpy.context.view_layer.update()
    prior = previs_person._fitted_pose(person)
    chest = prior['chest']
    def image_angle(sockets):
        inv = camera.matrix_world.inverted() @ person['carrier'].matrix_world
        left, right = (inv @ sockets[s] for s in ('L', 'R'))
        return math.atan2(right.y/right.z-left.y/left.z, left.x/left.z-right.x/right.z)
    goal_angle = image_angle(prior['sockets']) + .05
    frame['projection_evidence']['shoulder_image_direction'] = [math.cos(goal_angle), math.sin(goal_angle)]
    raw = json.dumps({'frames': {'crop': {'14': frame}}}).encode()
    path = Path(folder) / 'motion-observations' / f'poses-{hashlib.sha256(raw).hexdigest()}.json'
    path.parent.mkdir()
    path.write_bytes(raw)
    cropped = previs_person.follow(person, path, 'crop', camera)
    assert cropped['keyed'] == [14]
    scene.frame_set(15)
    after = previs_person._fitted_pose(person)
    near(prior['chest'], after['chest'])
    near(prior['directions']['thigh_L'], after['directions']['thigh_L'])
    near(prior['sockets']['R'] - prior['sockets']['L'],
         prior['basis'] @ after['basis'].inverted() @ (after['sockets']['R'] - after['sockets']['L']))
    angle_error = math.remainder(image_angle(after['sockets']) - goal_angle, 2 * math.pi)
    assert abs(angle_error) < .01, (goal_angle, image_angle(prior['sockets']), image_angle(after['sockets']))
    export = Path(folder) / 'crop.glb'
    bpy.ops.export_scene.gltf(filepath=str(export), export_extras=True)
    data = export.read_bytes()
    size, = struct.unpack_from('<I', data, 12)
    actor = next(n['extras'] for n in json.loads(data[20:20+size])['nodes'] if n.get('extras', {}).get('pooh_actor'))
    receipt = json.loads(actor['pooh_follow_part_evidence'])['14']
    assert receipt['shoulder_line'] == 'mask_supported_2d' and receipt['mask_supported_2d'] == ['upper_arm_R']
    assert {'chest', 'hips', 'thigh_L'} <= set(receipt['inferred'])
    assert {'chest', 'hips', 'thigh_L'} <= set(receipt['existing_pose_prior'])
    assert sorted(json.loads(actor['pooh_follow_source_indices'])) == [10, 13, 14]
try:
    previs_person.follow(previs_person.build('Proxy', representation='two'), report, 'p0-o0', camera)
    raise AssertionError('a two-block figure must be refused')
except ValueError:
    pass
print('previs follow smoke passed')
