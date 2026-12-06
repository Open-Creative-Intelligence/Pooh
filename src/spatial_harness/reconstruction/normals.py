"""Attach MoGe per-frame normals to a VGGT-Omega + SAM 3 bundle (video or multi-view photos).

MoGe runs on exactly the frames/*.jpg the bundle already holds (VGGT's resized grid), so every
normal pixel lines up with the depth, masks and camera of that frame. Normals stay in OpenCV
camera coordinates; each frame records the camera-to-world rotation taken from its own VGGT
calibration, so all frames share one world. MoGe's metric depth also gives a scale hint for the
VGGT units. Both are model predictions, not measurements.
"""
import hashlib
import json
from pathlib import Path
import zipfile

import numpy as np
from PIL import Image

from .evidence_maps import add_normals


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def _load(folder, entry):
    path = (Path(folder) / entry['path']).resolve()
    if not path.is_relative_to(Path(folder).resolve()) or sha(path) != entry['sha256']:
        raise ValueError('MoGe export file is missing or changed')
    return np.load(path, allow_pickle=False)


def attach(bundle_dir, metric_manifest, output_zip=None):
    bundle_dir, metric_manifest = Path(bundle_dir), Path(metric_manifest)
    manifest = json.loads((bundle_dir / 'manifest.json').read_text())
    metric = json.loads(metric_manifest.read_text())
    if metric.get('status') != 'exported_requires_metric_validation' or not str(metric.get('model', '')).startswith('MoGe'):
        raise ValueError('A completed MoGe export is required')
    by_hash = {f['image_sha256']: f for f in metric['frames']}
    ratios, attached = [], 0
    for frame in manifest['frames']:
        source = by_hash.get(sha(bundle_dir / frame['image']))
        if source is None:   # normals for a spread of frames are enough to judge surfaces; the rest keep none
            continue
        if 'evidence_maps' not in frame:
            raise ValueError('Bundle frame has no evidence maps to extend')
        maps_path = bundle_dir / frame['evidence_maps']
        maps = json.loads(maps_path.read_text())
        c = frame['calibration']
        folder = metric_manifest.parent / source['directory']
        files = source['files']
        if 'normals_camera' not in files:
            continue
        normal, normal_valid = _load(folder, files['normals_camera']), _load(folder, files['normal_valid']).astype(bool)
        if normal.shape != (c['height'], c['width'], 3) or normal_valid.shape != normal.shape[:2]:
            raise ValueError('MoGe normals do not match the bundle frame grid')
        e = np.asarray(c['world_to_camera'], dtype=float)
        add_normals(bundle_dir, frame['index'], maps, normal, normal_valid,
                    world_rotation=e[:3, :3].T, source=f'{metric["model"]} prediction on this exact frame')
        # Scale hint: MoGe metres per VGGT unit over pixels both models trust.
        vggt = np.asarray(Image.open(bundle_dir / maps['depth']), dtype=float) * maps['depth_metres_per_code']
        vggt_valid = np.asarray(Image.open(bundle_dir / maps['valid'])) > 0
        moge_depth, moge_valid = _load(folder, files['depth_m']), _load(folder, files['valid']).astype(bool)
        if moge_depth.shape == vggt.shape:
            both = vggt_valid & moge_valid & (vggt > 0) & np.isfinite(moge_depth) & (moge_depth > 0)
            if both.sum() >= 100:
                ratio = float(np.median(moge_depth[both] / vggt[both]))
                maps['metric_scale_hint'] = {'metres_per_unit': ratio, 'pixels': int(both.sum())}
                ratios.append(ratio)
        maps_path.write_text(json.dumps(maps, indent=2))
        attached += 1
    if not attached:
        raise ValueError('MoGe returned no normals for any frame')
    manifest.setdefault('models', {})['normals'] = metric['model']
    if ratios:
        r = np.asarray(ratios)
        manifest['metric_scale_hint'] = {
            'metres_per_unit': float(np.median(r)),
            'frame_spread': float((np.percentile(r, 75) - np.percentile(r, 25)) / np.median(r)),
            'frames': len(ratios), 'status': 'model_prediction_not_measurement',
            'note': 'Median of MoGe metric depth / VGGT depth per frame. Use for plausible sizes only; never rescale evidence with it.'}
    manifest['normals_status'] = f'{attached}/{len(manifest["frames"])} frames'
    files = sorted(p for p in bundle_dir.rglob('*') if p.is_file() and p.name != 'manifest.json')
    manifest['artifacts'] = {str(p.relative_to(bundle_dir)): sha(p) for p in files}
    (bundle_dir / 'manifest.json').write_text(json.dumps(manifest, ensure_ascii=False, indent=2))
    output_zip = Path(output_zip or bundle_dir.with_name(bundle_dir.name + '-normals.zip'))
    with zipfile.ZipFile(output_zip, 'x', zipfile.ZIP_DEFLATED) as z:
        for p in files + [bundle_dir / 'manifest.json']:
            z.write(p, p.relative_to(bundle_dir))
    return output_zip
