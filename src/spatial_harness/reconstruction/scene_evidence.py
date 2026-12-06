"""Deterministic object evidence for coding agents, not a semantic inference model."""
import json
import numpy as np
from .motion import read_points
from .frame_timeline import spread
from .source_frame_alignment import for_frame, original_box

GUIDANCE = ''' After inspecting source images, use measure_scene_region(frame_index, polygon)
for measured floor/wall/opening/object regions. Polygon coordinates are normalized source
image pixels; choose regions from the current input, never reuse a previous room's pixel
regions or object numbers. It uses exact-frame depth or projected points and optional SAM
masks, returns coverage, a dominant-plane candidate, normals and input hashes. Review its
selection/coverage images. Reject mixed geometry; do not treat bounds as final furniture.
Build connected editable structure with explicit openings and image-supported completions,
then refine construction, silhouette and connections object by object. Render corresponding
source cameras and a free overview, inspect actual images, fix the largest discrepancies,
and repeat. Same-frame projection consistency is not visual fidelity.
 Scene evidence workflow: when evidence/reconstruction/manifest.json exists,
call prepare_scene_evidence before planning geometry. It joins segmented object IDs,
source images and measured point-cloud bounds. For a large scene use its catalog and
request at most 20 IDs per call; choose a common frame_index before comparing objects.
With an explicit video frame, source_frame_alignment compares the inference pixels to
the original video. bbox is on the inference grid; use original_video_bbox and
source_intrinsics only for a matched original. Outside the source_rect is unobserved.
Use the frame's high_confidence cloud and its per-object support for spatial decisions.
Read the recorded threshold and coverage; a thinly represented subject still needs its original view.
Inspect relevant image paths using view_scene_image. Bounds describe visible observations,
not complete object dimensions. Coordinates and units remain those of the input; do not
independently normalize objects. Track labels and identities are reported, not verified.
AABB separation is not surface distance, physical contact, support or attachment.
Do not infer gravity from a Y-up display convention. Orientation, unseen parts and
semantic relationships marked unknown need evidence, not silent invented constraints.
For full-video scene requests, cover the environment as well as segmented subjects.
Use background_frames residual clouds and original images to identify floors, walls,
columns and major props; residual points are NOT certified static background and may
contain missed foreground. Compare a common source frame, never blindly fuse time.
Keep environment geometry separate from independently editable characters. For dynamic
subjects assess pose coverage and motion before binding, validate animation and report
missing evidence explicitly. A static character-only draft is not a complete video scene.
Use measured evidence to code editable white geometry, never substitute raw points for assets.
For single-image evidence, camera_pose_status=canonical_input_camera_not_estimated_world_pose
means a chosen camera-local origin, NOT recovered world extrinsics or gravity. Use the
estimated intrinsics, same-pixel depth, normal and object masks in evidence_maps for
layout and reprojection. Predicted metres are unmeasured. Time zero is a placeholder,
not motion evidence. Fill visible missing structure from the image; label unseen completion.
'''


def prepare(ws, object_ids=None, frame_index=None):
    """Join existing validated perception-bundle inputs; no model calls or geometry edits."""
    path = ws.path('evidence/reconstruction/manifest.json')
    if not path.exists():
        return {'available': False, 'status': 'missing_segmented_bundle',
                'next_action': 'Import spatial-perception-v1 with shared-coordinate object PLYs and source frames. A raw cloud alone has no verified object segmentation.'}
    manifest = json.loads(path.read_text())
    if manifest.get('schema') != 'spatial-perception-v1':
        raise ValueError('Expected spatial-perception-v1')
    objects = manifest['objects']
    by_id = {o['id']: o for o in objects}
    if len(by_id) != len(objects): raise ValueError('Duplicate source object IDs')
    if object_ids is not None and (not 1 <= len(object_ids) <= 20 or not set(object_ids) <= by_id.keys()):
        raise ValueError('Choose 1–20 IDs from the source catalog')
    frames = {f['index']: f for f in manifest['frames']}
    if frame_index is not None and frame_index not in frames:
        raise ValueError('Unknown source frame')
    chosen = [by_id[k] for k in dict.fromkeys(object_ids)] if object_ids else objects[:20]
    prefix = 'evidence/reconstruction/'
    def evidence_path(relative):
        p = ws.path(prefix + relative)
        if not p.is_relative_to(ws.path(prefix)) or not p.is_file():
            raise ValueError('Referenced evidence file missing or outside reconstruction bundle')
        return str(p.relative_to(ws.root))
    result = {'available': True, 'schema': 'scene-evidence-v1',
              'source_kind': manifest.get('source_kind', 'unknown'),
              'camera_pose_status': manifest.get('camera_pose_status', 'unspecified'),
              'time_basis': manifest.get('time_basis', 'unspecified'),
              'coordinates': manifest.get('coordinates', 'unknown'), 'units': manifest.get('units', 'unknown'),
              'geometry_verified': False, 'object_count': len(objects),
              'catalog': [{'id': o['id'], 'label': o['label']} for o in objects[:256]],
              'truncated': len(chosen) < len(objects), 'objects': [], 'relations': [],
              'limitations': ['Visible bounds are not complete object dimensions.',
                'Segmentation identity, category and cross-frame association are unverified.',
                'No automatic source-object to Blender-object identity matching.',
                'Orientation, hidden surfaces, parts, support and attachment remain unknown.',
                'Relations only compare observations at the same source frame.']}
    # Residual scene evidence is necessary even when segmentation found subjects.
    # Keep each time sample separate: residual does not mean verified background.
    result['background_frames'] = []
    # Dense videos have hundreds of frames: show 32 spread over the whole clip, not its first second.
    selected_frames = [frames[frame_index]] if frame_index is not None else spread(manifest['frames'], 32)
    alignment = {}
    if frame_index is not None and (manifest.get('source_kind') == 'video' or
                                    'source_pts_seconds' in frames[frame_index]):
        alignment = for_frame(ws, manifest, frames[frame_index])
        result['source_frame_alignment'] = alignment
    result['evidence_maps'] = [
        {'frame_index': f['index'], 'metadata': evidence_path(f['evidence_maps']),
         'image': evidence_path(f['image']), 'calibration': f['calibration']}
        for f in selected_frames if f.get('evidence_maps')]
    high_points = high_pixels = None
    if frame_index is not None and result['evidence_maps']:
        from PIL import Image
        from .evidence_maps import read_vggt_confidence
        from .geometry import unproject
        f = frames[frame_index]
        maps = json.loads(ws.path(result['evidence_maps'][0]['metadata']).read_text())
        high = maps.get('high_confidence') or {}
        if maps.get('confidence_encoding') == 'float32_le_rgba8' and high.get('cloud'):
            result['high_confidence'] = {**high, 'cloud':evidence_path(high['cloud']),
                'raw_scores':evidence_path(maps['confidence']), 'frame_index':frame_index}
            c=f['calibration'];k=np.array([[c['fx'],0,c['cx']],[0,c['fy'],c['cy']],[0,0,1]])
            conf=read_vggt_confidence(ws.path(result['high_confidence']['raw_scores']))
            with Image.open(ws.path(evidence_path(maps['depth']))) as d:
                depth=np.asarray(d,dtype=float)*maps['depth_metres_per_code']
            with Image.open(ws.path(evidence_path(maps['valid']))) as v:
                valid=np.asarray(v)>0
            if conf.shape!=depth.shape or depth.shape!=valid.shape or conf.shape!=(c['height'],c['width']):
                raise ValueError('Confidence, depth and calibrated frame grid mismatch')
            high_pixels=valid & np.isfinite(conf)
            if high.get('threshold') is None or not high.get('distinct_scores'):
                high_pixels[:]=False
            else:
                high_pixels &= conf>=high['threshold']
            high_points=unproject(depth,k,c['world_to_camera'])
    result['background_frames_truncated'] = frame_index is None and len(manifest['frames']) > 32
    for frame in selected_frames:
        item = {'frame_index': frame['index'], 'time_seconds': frame['time_seconds'],
                'status': 'unavailable', 'semantic_status': 'unclassified_residual',
                'static_verified': False}
        try:
            cloud = evidence_path(frame['residual'])
            image = evidence_path(frame['image'])
            points = read_points(ws.path(cloud), limit=1_000_000)
            if not len(points): raise ValueError('Empty residual')
            item.update(status='measured', cloud=cloud, point_count=len(points),
                        bounds={'min': points.min(0).tolist(), 'max': points.max(0).tolist()},
                        reference={'path': image, 'frame_index': frame['index']},
                        calibration=frame.get('calibration'),
                        method='bounds_of_unclassified_residual_cloud')
        except (ValueError, KeyError, OSError):
            item['issue'] = 'Missing, invalid or unsupported residual evidence'
        result['background_frames'].append(item)
    result['limitations'].append('Residual clouds may contain unsegmented moving subjects; static background and cross-frame fusion require validation.')
    if not objects:
        result['segmentation_available'] = False
        result['status'] = 'unsegmented_scene'
        result['unsegmented_frames'] = []
        result['limitations'].append('No segmented object identities; frame clouds must not be interpreted as individual objects or fused static geometry.')
        for frame in manifest['frames']:
            if frame_index is not None and frame['index'] != frame_index:
                continue
            item = {'frame_index': frame['index'], 'time_seconds': frame['time_seconds'],
                    'status': 'unavailable', 'motion': 'unknown'}
            try:
                cloud = evidence_path(frame['residual'])
                image = evidence_path(frame['image'])
                points = read_points(ws.path(cloud), limit=1_000_000)
                lo, hi = points.min(0), points.max(0)
                item.update(status='measured', cloud=cloud, point_count=len(points),
                            bounds={'min': lo.tolist(), 'max': hi.tolist()},
                            reference={'path': image, 'frame_index': frame['index']},
                            calibration=frame['calibration'],
                            method='bounds_of_unsegmented_frame_cloud')
            except (ValueError, KeyError, OSError):
                item['issue'] = 'Missing, invalid or unsupported frame evidence'
            result['unsegmented_frames'].append(item)
    for obj in chosen:
        target = obj['representative_frame'] if frame_index is None else frame_index
        observation = next((f for f in obj['frames'] if f['frame_index'] == target), None)
        item = {'id': obj['id'], 'label': obj['label'], 'label_status': 'reported_by_segmentation',
                'identity_status': 'unverified_track', 'frame_index': target,
                'orientation': None, 'parts': None, 'hidden_geometry': 'unknown',
                'blender_object_ids': [], 'status': 'missing_observation'}
        if obj.get('planning_hint'):
            item['planning_hint'] = obj['planning_hint']
            item['planning_hint_status'] = 'unverified_target_plan_not_motion_evidence'
        if observation is not None:
            try:
                cloud = evidence_path(observation['path'])
                # Worker contract is <=50k points. Read all accepted points to avoid
                # calling a subsample's bounds the complete observed bounds.
                points = read_points(ws.path(cloud), limit=1_000_000)
                lo, hi = points.min(0), points.max(0)
                frame = frames[target]
                image = evidence_path(frame['image'])
                item.update(status='measured', cloud=cloud, point_count=len(points),
                    bounds={'min': lo.tolist(), 'max': hi.tolist()},
                    bounds_center=((lo+hi)/2).tolist(), observed_extent=(hi-lo).tolist(),
                    time_seconds=frame['time_seconds'], reference={'path': image, 'frame_index': target},
                    provenance={'manifest': prefix+'manifest.json', 'object_id': obj['id'],
                                'method': 'bounds_of_segmented_cloud', 'calibration': 'source_manifest'})
                if observation.get('mask'):
                    from PIL import Image
                    try:
                        mask_path = evidence_path(observation['mask'])
                        with Image.open(ws.path(mask_path)) as mask, Image.open(ws.path(image)) as photo:
                            if mask.size != photo.size: raise ValueError('Mask/image size mismatch')
                            box = mask.convert('L').point(lambda value: 255 if value > 0 else 0).getbbox()
                            if box is None: raise ValueError('Empty mask')
                            w, h = mask.size
                            item['reference'].update(mask_path=mask_path, bbox=[box[0]/w,box[1]/h,box[2]/w,box[3]/h],
                                                     crop_status='segmentation_mask_bounds')
                            if alignment.get('status') == 'matched':
                                item['reference']['original_video_bbox'] = original_box(alignment, item['reference']['bbox'])
                            if high_pixels is not None:
                                pixels = np.asarray(mask.convert('L'))>0
                                hp = high_points[high_pixels & pixels]
                                item['high_confidence_support'] = {
                                    'pixels':len(hp),'mask_pixels':int(pixels.sum()),
                                    'fraction_of_mask':float(len(hp)/max(1,pixels.sum())),
                                    'bounds':{'min':hp.min(0).tolist(),'max':hp.max(0).tolist()} if len(hp) else None,
                                    'frame_index':target,'units':result['units']}
                    except (ValueError, OSError):
                        item['reference']['mask_status'] = 'invalid_or_unavailable'
            except (ValueError, KeyError, OSError, StopIteration):
                item.update(status='unavailable', issue='Missing, invalid or unsupported object cloud/image evidence')
        result['objects'].append(item)
    measured = [o for o in result['objects'] if o['status'] == 'measured']
    for i, a in enumerate(measured):
        for b in measured[i+1:]:
            if a['frame_index'] != b['frame_index']: continue
            # Lower bound only: overlapping AABBs do not establish surface contact.
            gaps = np.maximum(0, np.maximum(np.array(a['bounds']['min'])-b['bounds']['max'],
                                           np.array(b['bounds']['min'])-a['bounds']['max']))
            result['relations'].append({'a': a['id'], 'b': b['id'], 'frame_index': a['frame_index'],
                'type': 'aabb_separation', 'axis_gaps': gaps.tolist(), 'distance_lower_bound': float(np.linalg.norm(gaps)),
                'contact': 'unknown', 'support': 'unknown', 'attachment': 'unknown'})
    # Keep tool responses small even for dense selected groups.
    result['relation_count'] = len(result['relations'])
    result['relations_truncated'] = len(result['relations']) > 60
    result['relations'] = result['relations'][:60]
    out = ws.path('work/scene-evidence.json'); tmp = out.with_suffix('.tmp')
    tmp.write_text(json.dumps(result, ensure_ascii=False, sort_keys=True)); tmp.replace(out)
    return result
