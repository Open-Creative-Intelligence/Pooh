"""Single-image MoGe3 + SAM3 evidence; an input-camera gauge, not a world-pose estimate.

GPU models live in their own environments. prepare -> MoGe exporter -> sam -> pack.
The resulting ZIP uses the existing perception import and agent evidence tools.
"""
import argparse
import hashlib
import json
from pathlib import Path
import shutil
import zipfile

import numpy as np
from PIL import Image, ImageOps

from .geometry import write_ply


def sha(path):
    with Path(path).open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def write_json(path, value):
    Path(path).write_text(json.dumps(value, indent=2, ensure_ascii=False, allow_nan=False))


def prepare(image, output):
    """Apply EXIF orientation once, losslessly; both models consume this same PNG."""
    image, output = Path(image).resolve(), Path(output)
    with Image.open(image) as im:
        raw_size = list(im.size)
        orientation = im.getexif().get(274, 1)
        canonical = ImageOps.exif_transpose(im).convert('RGB')
    output.mkdir(parents=True, exist_ok=False)
    canonical.save(output / 'image.png')
    record = {'schema': 'pooh-single-image-input-v1', 'source_sha256': sha(image),
              'source_name': image.name, 'encoded_size': raw_size,
              'exif_orientation_applied': orientation, 'image': 'image.png',
              'image_sha256': sha(output / 'image.png'), 'image_size': list(canonical.size),
              'grid': 'EXIF-transposed full image, no crop or resize; pixel centres at integer indices',
              'time_basis': 'single_image_not_temporal'}
    write_json(output / 'input.json', record)
    return output / 'image.png'


def segment(image, checkpoint, prompts, output):
    """Use SAM3 image inference, never video tracking or array index as temporal ID."""
    if not 1 <= len(prompts) <= 16 or any(not s.strip() or len(s) > 200 for s in prompts):
        raise ValueError('Supply 1–16 short object/structure prompts from the input image')
    image, checkpoint, output = Path(image).resolve(), Path(checkpoint).resolve(), Path(output)
    if output.exists():
        raise ValueError('Use a new segmentation directory')
    import inspect
    import torch
    from sam3.model_builder import build_sam3_image_model
    from sam3.model.sam3_image_processor import Sam3Processor
    if not torch.cuda.is_available():
        raise RuntimeError('SAM3 requires an allocated CUDA device for this runner')
    model = build_sam3_image_model(checkpoint_path=str(checkpoint), load_from_HF=False)
    processor = Sam3Processor(model, device='cuda', confidence_threshold=.5)
    with Image.open(image) as im:
        rgb = im.convert('RGB')
    output.mkdir(parents=True, exist_ok=False)
    record = {'schema': 'pooh-single-image-segmentation-v1', 'status': 'running',
              'model': 'SAM3 image', 'checkpoint_sha256': sha(checkpoint),
              'processor_sha256': sha(inspect.getfile(Sam3Processor)),
              'image_sha256': sha(image), 'image_size': list(rgb.size),
              'prompts': prompts, 'score_threshold': .5, 'objects': [],
              'identity': 'single-image proposal IDs; no temporal tracking',
              'semantics': 'prompt labels are unverified; overlapping proposals retained'}
    write_json(output / 'segmentation.json', record)
    try:
        # SAM3's image backbone mixes bf16 features and fp32 weights outside autocast.
        with torch.inference_mode(), torch.autocast('cuda', dtype=torch.bfloat16):
            state = processor.set_image(rgb)
            for pi, prompt in enumerate(prompts):
                processor.reset_all_prompts(state)
                result = processor.set_text_prompt(prompt=prompt, state=state)
                masks = result['masks'].detach().cpu().numpy()
                scores = result['scores'].detach().float().cpu().numpy().reshape(-1)
                if masks.shape != (len(scores), 1, rgb.height, rgb.width):
                    raise ValueError('SAM3 mask/image pixel grid mismatch; do not resize silently')
                for oi, (mask, score) in enumerate(zip(masks[:, 0], scores)):
                    if not mask.any():
                        continue
                    if len(record['objects']) >= 256:
                        raise ValueError('Too many proposals; narrow the prompts')
                    oid = f'p{pi}-o{oi}'
                    path = output / f'{oid}.png'
                    Image.fromarray(mask.astype('uint8') * 255).save(path)
                    record['objects'].append({'id': oid, 'label': prompt, 'mask': path.name,
                                               'mask_sha256': sha(path), 'score': float(score)})
    except Exception as exc:
        record.update(status='failed', error_type=type(exc).__name__)
        write_json(output / 'segmentation.json', record)
        raise
    record['status'] = 'complete'
    write_json(output / 'segmentation.json', record)
    return output / 'segmentation.json'


def checked_path(root, relative, digest):
    root = Path(root).resolve()
    p = (root / relative).resolve()
    if not p.is_relative_to(root) or not p.is_file() or sha(p) != digest:
        raise ValueError('Missing, escaped or changed evidence file')
    return p


def pack(input_dir, metric_manifest, segmentation_manifest, output):
    """Join by exact image hash and grid, not filename or approximate dimensions."""
    input_dir, metric_manifest = Path(input_dir), Path(metric_manifest)
    segmentation_manifest, output = Path(segmentation_manifest), Path(output)
    source = json.loads((input_dir / 'input.json').read_text())
    image = checked_path(input_dir, source['image'], source['image_sha256'])
    metric = json.loads(metric_manifest.read_text())
    segmentation = json.loads(segmentation_manifest.read_text())
    if metric.get('model') not in ('MoGe-3', 'MoGe-2') or metric.get('status') != 'exported_requires_metric_validation':
        raise ValueError('A completed MoGe metric export is required')
    if len(metric['frames']) != 1 or segmentation.get('status') != 'complete':
        raise ValueError('Expected one MoGe frame and completed single-image segmentation')
    frame = metric['frames'][0]
    for entry in (frame, segmentation):
        if entry['image_sha256'] != source['image_sha256'] or entry['image_size'] != source['image_size']:
            raise ValueError('Image hash/grid mismatch between MoGe3, SAM3 and source')
    folder = (metric_manifest.parent / frame['directory']).resolve()
    if not folder.is_relative_to(metric_manifest.parent.resolve()):
        raise ValueError('Metric directory escapes export')
    def array(name):
        info = frame['files'][name]
        return np.load(checked_path(folder, info['path'], info['sha256']), allow_pickle=False)
    depth, points, valid = array('depth_m'), array('points_camera_m'), array('valid')
    width, height = source['image_size']
    if depth.shape != (height, width) or points.shape != (height, width, 3) or valid.shape != depth.shape or valid.dtype != bool:
        raise ValueError('MoGe arrays must match the canonical image pixel grid')
    if not valid.any() or np.any(valid & (~np.isfinite(points).all(-1) | ~np.isfinite(depth) | (depth <= 0))):
        raise ValueError('Invalid metric samples')
    if not np.allclose(points[..., 2][valid], depth[valid], rtol=1e-4, atol=1e-4):
        raise ValueError('Camera-Z depth mismatch')
    k = np.asarray(frame['intrinsics_pixel_centres'], dtype=float)
    if k.shape != (3, 3) or not np.isfinite(k).all() or min(k[0, 0], k[1, 1]) <= 0:
        raise ValueError('Invalid intrinsics')
    yy, xx = np.indices(depth.shape)
    projected = points[valid] @ k.T
    error = np.linalg.norm(projected[:, :2] / projected[:, 2:] - np.stack([xx, yy], -1)[valid], axis=1)
    if error.max() > .1:
        raise ValueError('MoGe points/intrinsics do not project to their source pixels')
    # A chosen gauge: source camera at the origin, glTF camera looking down -Z.
    # This fixes no real-world gravity, translation, scale accuracy or orientation.
    flip = np.diag([1., -1., -1., 1.])
    world = points * flip.diagonal()[:3]
    rgb = np.asarray(Image.open(image).convert('RGB'))
    proposals = []
    for obj in segmentation['objects']:
        mask_path = checked_path(segmentation_manifest.parent, obj['mask'], obj['mask_sha256'])
        mask = np.asarray(Image.open(mask_path).convert('L')) > 0
        if mask.shape != depth.shape:
            raise ValueError('Mask grid mismatch; no implicit resizing')
        proposals.append((obj, mask_path, mask))
    output.mkdir(parents=True, exist_ok=False)
    shutil.copyfile(image, output / 'image.png')
    write_json(output / 'input.json', source)
    unit = float(depth[valid].max()) / 65535
    codes = np.zeros(depth.shape, dtype='uint16')
    codes[valid] = np.clip(np.rint(depth[valid] / unit), 1, 65535).astype('uint16')
    Image.fromarray(codes).save(output / 'depth.png')
    Image.fromarray(valid.astype('uint8') * 255).save(output / 'valid.png')
    maps = {'depth': 'depth.png', 'valid': 'valid.png', 'depth_axis': 'camera_z',
            'depth_metres_per_code': unit, 'depth_invalid_code': 0,
            'depth_max_quantization_error_m': unit,
            'scale_status': 'model_predicted_metric_not_measured',
            'confidence': None, 'confidence_note': 'binary validity is not calibrated confidence',
            'normal': None, 'source_grid': 'image.png; same integer pixel centres'}
    if 'normals_camera' in frame['files']:
        normal, normal_valid = array('normals_camera'), array('normal_valid')
        if normal.shape != points.shape or normal_valid.shape != depth.shape or normal_valid.dtype != bool:
            raise ValueError('Normal grid mismatch')
        nv = normal_valid & valid & np.isfinite(normal).all(-1)
        encoded = np.zeros(points.shape, dtype='uint8')
        encoded[nv] = np.rint((np.clip(normal[nv], -1, 1) + 1) * 127.5).astype('uint8')
        Image.fromarray(encoded).save(output / 'normal.png')
        Image.fromarray(nv.astype('uint8') * 255).save(output / 'normal-valid.png')
        maps.update(normal='normal.png', normal_valid='normal-valid.png',
                    normal_source=frame['normal_source'], normal_coordinates='OpenCV camera',
                    normal_decode='RGB / 127.5 - 1; renormalize; consult normal-valid.png',
                    normal_world_rotation=flip[:3, :3].tolist())
    write_json(output / 'maps.json', maps)
    write_ply(output / 'scene.ply', world[valid], rgb[valid], limit=100000)
    union = np.zeros(depth.shape, dtype=bool)
    objects = []
    for i, (obj, mask_path, mask) in enumerate(proposals):
        oid = f'object-{i:03d}'
        mask_name, ply_name = f'{oid}-mask.png', f'{oid}.ply'
        shutil.copyfile(mask_path, output / mask_name)
        keep = mask & valid
        stats = write_ply(output / ply_name, world[keep], rgb[keep])
        objects.append({'id': oid, 'source_proposal_id': obj['id'], 'label': obj['label'],
                        'motion': 'unknown', 'representative_frame': 0,
                        'frames': [{'frame_index': 0, 'time_seconds': 0., 'path': ply_name,
                                    'mask': mask_name, 'score': obj['score'], **stats}],
                        'geometry_status': 'visible_samples' if keep.any() else 'mask_only_no_valid_depth'})
        union |= mask
    write_ply(output / 'residual.ply', world[valid & ~union], rgb[valid & ~union])
    manifest = {'schema': 'spatial-perception-v1', 'research_only': True,
                'source_kind': 'single_image',
                'models': {'depth': metric['model'], 'segmentation': segmentation.get('model') or None}, 'time_basis': 'single_image_not_temporal',
                'coordinates': 'glTF camera-local gauge: x right, y up, -z forward; gravity unknown',
                'units': 'model-predicted metres, not measured', 'preview_cloud': 'scene.ply',
                'camera_pose_status': 'canonical_input_camera_not_estimated_world_pose',
                'geometry_verified': False, 'motion_recovered': False, 'objects': objects,
                'frames': [{'index': 0, 'time_seconds': 0., 'image': 'image.png',
                            'residual': 'residual.ply', 'evidence_maps': 'maps.json',
                            'calibration': {'width': width, 'height': height, 'fx': float(k[0, 0]),
                                            'fy': float(k[1, 1]), 'cx': float(k[0, 2]), 'cy': float(k[1, 2]),
                                            'world_to_camera': flip.tolist()}}],
                'provenance': {'input': 'input.json', 'metric_manifest_sha256': sha(metric_manifest),
                               'segmentation_manifest_sha256': sha(segmentation_manifest),
                               'metric_checkpoint_sha256': metric['checkpoint_sha256'],
                               'sam_checkpoint_sha256': segmentation['checkpoint_sha256'],
                               'exporter_sha256': sha(__file__)},
                'alignment_check': {'max_reprojection_error_pixels': float(error.max()),
                                    'meaning': 'export consistency only, not reconstruction accuracy'},
                'limits': ['No measured world camera pose or gravity.',
                           'No temporal motion or cross-view fusion from one image.',
                           'Masks/labels can overlap or be wrong; residual is not certified background.',
                           'Observed surface bounds are not complete object dimensions.',
                           'Background completion must cite image evidence and mark unseen assumptions.']}
    manifest['artifacts'] = {p.name: sha(p) for p in sorted(output.iterdir()) if p.is_file()}
    write_json(output / 'manifest.json', manifest)
    archive = output / 'perception.zip'
    with zipfile.ZipFile(archive, 'x', compression=zipfile.ZIP_DEFLATED) as z:
        for name in [*manifest['artifacts'], 'manifest.json']:
            z.write(output / name, name)
    return archive


def main():
    p = argparse.ArgumentParser(description=__doc__)
    subs = p.add_subparsers(dest='command', required=True)
    prep = subs.add_parser('prepare')
    prep.add_argument('--image', type=Path, required=True)
    prep.add_argument('--output', type=Path, required=True)
    sam = subs.add_parser('sam')
    sam.add_argument('--image', type=Path, required=True)
    sam.add_argument('--checkpoint', type=Path, required=True)
    sam.add_argument('--prompts', nargs='+', required=True)
    sam.add_argument('--output', type=Path, required=True)
    join = subs.add_parser('pack')
    join.add_argument('--input-dir', type=Path, required=True)
    join.add_argument('--metric-manifest', type=Path, required=True)
    join.add_argument('--segmentation-manifest', type=Path, required=True)
    join.add_argument('--output', type=Path, required=True)
    args = vars(p.parse_args())
    command = args.pop('command')
    print({'prepare': prepare, 'sam': segment, 'pack': pack}[command](**args))


if __name__ == '__main__':
    main()
