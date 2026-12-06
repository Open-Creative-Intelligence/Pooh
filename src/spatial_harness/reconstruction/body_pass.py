"""SAM 3D Body on the SAM 3 person tracks of a perception bundle. GPU side; run in its own environment.

Each tracked person in each frame is estimated on its own, conditioned on the SAM 3 mask and box and on that
frame's VGGT-grid intrinsics, so the keypoints share the bundle's camera. Output goes to <bundle>/body/:
one JSON per track and body/manifest.json. Nothing in the bundle is overwritten. `attach` then lists the new
files in the bundle manifest and rebuilds the ZIP so the workbench import accepts them.

  python -m spatial_harness.reconstruction.body_pass BUNDLE_DIR --code SAM3DB_REPO \
      --checkpoint .../model.ckpt --mhr .../assets/mhr_model.pt [--tracks p0-o0 ...] [--zip]

SAM 3D Body (code and weights) is under the SAM License; weights are gated on Hugging Face.
"""
import argparse
import hashlib
import json
import subprocess
import sys
import time
import zipfile
from pathlib import Path

import numpy as np
from PIL import Image

PERSON_LABELS = {'person', 'people', 'human', 'man', 'woman', 'child', 'boy', 'girl', '人', '人物'}
SCHEMA = 'sam3d-body-observations-v1'


def sha(path):
    with open(path, 'rb') as f:
        return hashlib.file_digest(f, 'sha256').hexdigest()


def person_tracks(manifest, wanted=None):
    objects = {o['id']: o for o in manifest['objects']}
    if wanted:
        missing = set(wanted) - objects.keys()
        if missing:
            raise ValueError(f'Unknown tracks: {sorted(missing)}')
        return [objects[t] for t in wanted]
    return [o for o in manifest['objects'] if o['label'].casefold().strip() in PERSON_LABELS]


def mask_box(mask, pad=.08):
    yy, xx = np.nonzero(mask)
    if not len(xx):
        return None
    h, w = mask.shape
    x0, x1, y0, y1 = xx.min(), xx.max() + 1, yy.min(), yy.max() + 1
    px, py = (x1 - x0) * pad, (y1 - y0) * pad
    return np.array([max(0, x0 - px), max(0, y0 - py), min(w, x1 + px), min(h, y1 + py)], float)


def record(person, mask, K):
    """Keep what facing and later pose steps need, with checks that the camera convention held."""
    from spatial_harness.previs.body_facing import KEYPOINTS
    kp = np.asarray(person['pred_keypoints_3d'], float) + np.asarray(person['pred_cam_t'], float)
    kp2 = np.asarray(person['pred_keypoints_2d'], float)
    proj = (kp @ K.T)
    with np.errstate(divide='ignore', invalid='ignore'):
        proj = proj[:, :2] / proj[:, 2:3]
    residual = float(np.nanmedian(np.linalg.norm(proj - kp2, axis=1)))
    h, w = mask.shape
    torso = [KEYPOINTS[k] for k in ('left_shoulder', 'right_shoulder', 'left_hip', 'right_hip')]
    inside = [0 <= round(x) < w and 0 <= round(y) < h and bool(mask[round(y), round(x)]) for x, y in kp2[torso]]
    return {'points': {name: [round(float(v), 5) for v in kp[i]] for name, i in KEYPOINTS.items()},
            'keypoints_camera': np.round(kp[:70], 5).tolist(), 'keypoints_2d': np.round(kp2[:70], 2).tolist(),
            'cam_t': np.round(np.asarray(person['pred_cam_t'], float), 5).tolist(),
            'focal_length': float(np.asarray(person['focal_length']).reshape(-1)[0]),
            'reprojection_median_px': round(residual, 3), 'torso_keypoints_in_mask': sum(inside)}


def pin_dinov3(folder):
    """SAM 3D Body asks torch.hub for facebookresearch/dinov3 from GitHub main; serve a reviewed local checkout instead."""
    import torch
    folder = str(Path(folder).resolve())
    if not (Path(folder) / 'hubconf.py').is_file():
        raise ValueError('DINOv3 checkout has no hubconf.py')
    original = torch.hub.load

    def load(repo, model, *args, **kwargs):
        if repo == 'facebookresearch/dinov3':
            kwargs['source'] = 'local'
            return original(folder, model, *args, **kwargs)
        return original(repo, model, *args, **kwargs)
    torch.hub.load = load


def run(bundle, code, checkpoint, mhr, tracks=None, dinov3=None):
    bundle = Path(bundle).resolve()
    manifest = json.loads((bundle / 'manifest.json').read_text())
    out = bundle / 'body'
    out.mkdir(exist_ok=False)
    chosen = person_tracks(manifest, tracks)
    if not chosen:
        raise ValueError('No person-labelled SAM 3 track; pass --tracks')
    sys.path.insert(0, str(Path(code).resolve()))
    import torch
    from sam_3d_body.build_models import load_sam_3d_body
    from sam_3d_body.sam_3d_body_estimator import SAM3DBodyEstimator
    if not torch.cuda.is_available():
        raise RuntimeError('A CUDA GPU is required')
    if dinov3:
        pin_dinov3(dinov3)
    model, cfg = load_sam_3d_body(str(checkpoint), device='cuda', mhr_path=str(mhr))
    estimator = SAM3DBodyEstimator(model, cfg)
    frames = {f['index']: f for f in manifest['frames']}
    started = time.monotonic()
    files = {}
    for obj in chosen:
        rows = []
        for entry in obj['frames']:
            if not entry.get('mask'):
                continue
            frame = frames[entry['frame_index']]
            c = frame['calibration']
            K = np.array([[c['fx'], 0, c['cx']], [0, c['fy'], c['cy']], [0, 0, 1]], float)
            with Image.open(bundle / frame['image']) as im:
                rgb = np.asarray(im.convert('RGB'))
            with Image.open(bundle / entry['mask']) as im:
                mask = np.asarray(im) > 0
            box = mask_box(mask)
            row = {'frame_index': entry['frame_index'], 'mask': entry['mask'], 'source_frame_index': entry.get('source_frame_index'),
                   'source_pts_seconds': entry.get('source_pts_seconds')}
            if box is None:
                rows.append({**row, 'status': 'empty_mask'})
                continue
            people = estimator.process_one_image(rgb, bboxes=box[None], masks=mask[None].astype(np.uint8),
                                                 cam_int=torch.tensor(K[None], dtype=torch.float32))
            rows.append({**row, 'status': 'estimated', **record(people[0], mask, K)} if people else {**row, 'status': 'no_estimate'})
        path = out / f"{obj['id']}.json"
        path.write_text(json.dumps({'track': obj['id'], 'label': obj['label'], 'frames': rows}, separators=(',', ':')))
        files[obj['id']] = f"body/{path.name}"
    def revision(folder):
        return subprocess.run(['git', '-C', str(folder), 'rev-parse', 'HEAD'], capture_output=True, text=True).stdout.strip() or None
    rev = revision(code)
    (out / 'manifest.json').write_text(json.dumps({
        'schema': SCHEMA, 'model': 'SAM 3D Body', 'license': 'SAM License', 'code_revision': rev,
        'dinov3_revision': revision(dinov3) if dinov3 else 'torch.hub facebookresearch/dinov3 main (unpinned)',
        'checkpoint_sha256': sha(checkpoint), 'mhr_sha256': sha(mhr), 'tracks': files,
        'coordinates': "Each frame's OpenCV camera (x right, y down, z forward) on the bundle's frames/ grid; "
                       'units are the model\'s metres, unrelated to the reconstruction scale.',
        'conditioning': 'SAM 3 mask and its box, bundle intrinsics', 'elapsed_seconds': round(time.monotonic() - started, 1),
        'limitations': ['One image at a time: no temporal model; consecutive frames can jump or mirror front and back.',
                        'Hidden limbs are guesses.', 'Model depth (cam_t z) is not the reconstruction depth; use routes for position.']},
        indent=1))
    return out


def attach(bundle, make_zip=True):
    """List body/ in the bundle manifest's inventory and rebuild <bundle>.zip, so the workbench imports it."""
    bundle = Path(bundle).resolve()
    path = bundle / 'manifest.json'
    manifest = json.loads(path.read_text())
    manifest['body_observations'] = 'body/manifest.json'
    manifest.setdefault('models', {})['body'] = 'SAM 3D Body'
    manifest['artifacts'] = {str(p.relative_to(bundle)): sha(p) for p in bundle.rglob('*')
                             if p.is_file() and p != path}
    path.write_text(json.dumps(manifest, ensure_ascii=False, separators=(',', ':')))
    if make_zip:
        target = bundle.with_suffix('.zip')
        temp = target.with_suffix('.zip.part')
        with zipfile.ZipFile(temp, 'w', zipfile.ZIP_DEFLATED) as z:
            for p in bundle.rglob('*'):
                if p.is_file():
                    z.write(p, p.relative_to(bundle))
        temp.replace(target)
        return target
    return bundle


def main():
    p = argparse.ArgumentParser()
    p.add_argument('bundle', type=Path)
    p.add_argument('--code', required=True, type=Path, help='SAM 3D Body repository checkout')
    p.add_argument('--checkpoint', required=True, type=Path)
    p.add_argument('--mhr', required=True, type=Path)
    p.add_argument('--tracks', nargs='*')
    p.add_argument('--dinov3', type=Path, help='Local DINOv3 checkout at a reviewed commit (else torch.hub fetches GitHub main)')
    p.add_argument('--zip', action='store_true', help='Also list body/ in the bundle and rebuild <bundle>.zip')
    a = p.parse_args()
    out = run(a.bundle, a.code, a.checkpoint, a.mhr, a.tracks, a.dinov3)
    print(attach(a.bundle) if a.zip else out)


if __name__ == '__main__':
    main()
