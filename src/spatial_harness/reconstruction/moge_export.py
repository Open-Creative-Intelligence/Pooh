"""MoGe depth + normal export for one or more images, on exactly the pixels given.

Runs in the MoGe environment on a CUDA GPU. Output is metric-depth.json plus one folder of
.npy arrays per image, the contract read by single_image.pack and normals.attach:

  frames[i] = {directory, image, image_sha256, image_size, intrinsics_pixel_centres,
               files: {depth_m, points_camera_m, valid, normals_camera?, normal_valid?}, normal_source}

Points and normals are OpenCV camera coordinates (x right, y down, z forward). Metres are the
model's prediction, never a measurement. Images are not resized or cropped here.
"""
import argparse
import hashlib
import json
from pathlib import Path

import numpy as np
from PIL import Image


def sha(path):
    # MoGe may run in its own, older Python (3.10 has no hashlib.file_digest).
    digest = hashlib.sha256()
    with Path(path).open('rb') as stream:
        for block in iter(lambda: stream.read(1 << 20), b''):
            digest.update(block)
    return digest.hexdigest()


def pixel_intrinsics(normalized, width, height):
    """MoGe intrinsics are normalised with pixel centres at (i + 0.5) / size; convert to integer centres."""
    k = np.asarray(normalized, dtype=float)
    if k.shape != (3, 3) or not np.isfinite(k).all():
        raise ValueError('Invalid MoGe intrinsics')
    return np.array([[k[0, 0] * width, 0, k[0, 2] * width - .5],
                     [0, k[1, 1] * height, k[1, 2] * height - .5],
                     [0, 0, 1.]])


def frame_record(image_path, result, folder):
    """Validate one MoGe result against its image grid and save it. Pure numpy; testable without a GPU."""
    image_path, folder = Path(image_path), Path(folder)
    with Image.open(image_path) as im:
        width, height = im.size
    points = np.asarray(result['points'], dtype='float32')
    depth = np.asarray(result['depth'], dtype='float32')
    valid = np.asarray(result['mask'], dtype=bool)
    if points.shape != (height, width, 3) or depth.shape != (height, width) or valid.shape != depth.shape:
        raise ValueError('MoGe output does not match the image pixel grid; no implicit resizing')
    valid &= np.isfinite(points).all(-1) & np.isfinite(depth) & (depth > 0)
    k = pixel_intrinsics(result['intrinsics'], width, height)
    folder.mkdir(parents=True, exist_ok=False)
    arrays = {'depth_m': depth, 'points_camera_m': points, 'valid': valid}
    normal_source = None
    if result.get('normal') is not None:
        normal = np.asarray(result['normal'], dtype='float32')
        if normal.shape != points.shape:
            raise ValueError('MoGe normal grid mismatch')
        arrays.update(normals_camera=normal, normal_valid=valid & np.isfinite(normal).all(-1))
        normal_source = 'model_prediction'
    files = {}
    for name, array in arrays.items():
        path = folder / f'{name}.npy'
        np.save(path, array, allow_pickle=False)
        files[name] = {'path': path.name, 'sha256': sha(path)}
    return {'directory': folder.name, 'image': str(image_path), 'image_sha256': sha(image_path),
            'image_size': [width, height], 'intrinsics_pixel_centres': k.tolist(),
            'files': files, 'normal_source': normal_source}


def load_model(checkpoint, version):
    import torch
    if not torch.cuda.is_available():
        raise RuntimeError('MoGe export requires a CUDA GPU')
    try:
        if version == 3:
            from moge.model.v3 import MoGeModel
        else:
            from moge.model.v2 import MoGeModel
    except ImportError as exc:
        raise RuntimeError(f'MoGe-{version} code is not installed in this environment') from exc
    return MoGeModel.from_pretrained(str(checkpoint)).to('cuda').eval()


def infer(model, image_path, resolution_level):
    import torch
    with Image.open(image_path) as im:
        rgb = np.asarray(im.convert('RGB'))
    tensor = torch.tensor(rgb / 255, dtype=torch.float32, device='cuda').permute(2, 0, 1)
    with torch.inference_mode():
        out = model.infer(tensor, resolution_level=resolution_level)
    return {k: (v.detach().float().cpu().numpy() if hasattr(v, 'detach') else v) for k, v in out.items()}


def export(images, checkpoint, output, version=3, resolution_level=9, model=None, run=None):
    """Run MoGe on each image in order. `model`/`run` are injectable for tests."""
    output = Path(output)
    if output.exists():
        raise ValueError('Use a new MoGe output directory')
    images = [Path(p).resolve() for p in images]
    # Every frame of a dense video (frame_timeline.MAX_TOTAL_FRAMES); kept literal because this runs in MoGe's own Python.
    if not 1 <= len(images) <= 600:
        raise ValueError('Export 1–600 images per run')
    model = model if model is not None else load_model(checkpoint, version)
    run = run or (lambda path: infer(model, path, resolution_level))
    output.mkdir(parents=True)
    frames = [frame_record(path, run(path), output / f'{i:06d}') for i, path in enumerate(images)]
    manifest = {'schema': 'pooh-moge-export-v1', 'model': f'MoGe-{version}',
                'status': 'exported_requires_metric_validation',
                'checkpoint_sha256': sha(checkpoint) if Path(checkpoint).is_file() else str(checkpoint),
                'resolution_level': resolution_level, 'coordinates': 'OpenCV camera per image',
                'scale_status': 'model_predicted_metric_not_measured', 'frames': frames}
    (output / 'metric-depth.json').write_text(json.dumps(manifest, indent=2, allow_nan=False))
    return output / 'metric-depth.json'


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--images', nargs='+', type=Path, required=True)
    p.add_argument('--checkpoint', type=Path, required=True)
    p.add_argument('--output', type=Path, required=True)
    p.add_argument('--model-version', type=int, choices=[2, 3], default=3)
    p.add_argument('--resolution-level', type=int, default=9)
    a = p.parse_args()
    print(export(a.images, a.checkpoint, a.output, a.model_version, a.resolution_level))


if __name__ == '__main__':
    main()
