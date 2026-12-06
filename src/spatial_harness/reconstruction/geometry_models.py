"""Which model gives depth and cameras: VGGT-Omega (default) or Depth Anything 3. No torch at import.

Both return, per frame on the model's own preprocessed grid: RGB (uint8), camera-Z depth, a confidence map,
an OpenCV world-to-camera 3x4 and the 3x3 intrinsics. The worker saves that grid as frames/*.jpg so SAM 3,
the masks and the cameras always share one image. Licences differ per model and per DA3 checkpoint.
"""
import gc
import json
from pathlib import Path

DEFAULT = 'vggt_omega'
BACKENDS = ('vggt_omega', 'da3')
LABELS = {'vggt_omega': 'VGGT-Ω', 'da3': 'Depth Anything 3'}
RESOLUTION = {'vggt_omega': 512, 'da3': 504}
NONCOMMERCIAL = 'CC BY-NC 4.0'
# depth-anything/Depth-Anything-3 README model table (checked 2026-11-28). Unlisted names count as non-commercial.
DA3_LICENCES = {'DA3-SMALL': 'Apache-2.0', 'DA3-BASE': 'Apache-2.0', 'DA3METRIC-LARGE': 'Apache-2.0',
                'DA3MONO-LARGE': 'Apache-2.0'}


def da3_name(ref):
    """DA3 model name from a Hugging Face id, a local model folder or a HF cache snapshot folder."""
    text = str(ref).rstrip('/')
    for part in reversed(Path(text).parts):
        if part.startswith('models--'):
            return part.split('--')[-1].upper()
        if part.upper().startswith('DA3'):
            return part.upper()
    return Path(text).name.upper()


def licence(backend, checkpoint):
    """{'name', 'commercial'}; unknown is treated as non-commercial."""
    if backend == 'vggt_omega':
        return {'name': 'FAIR Noncommercial Research License', 'commercial': False}
    if backend != 'da3':
        raise ValueError(f'Unknown geometry model {backend}')
    name = da3_name(checkpoint)
    found = DA3_LICENCES.get(name.removesuffix('-1.1'))
    return {'name': found or NONCOMMERCIAL, 'commercial': found is not None, 'model': name}


def checkpoint_file(backend, checkpoint):
    """The weights file whose hash goes into the manifest."""
    path = Path(checkpoint)
    if backend == 'da3' and path.is_dir():
        return path / 'model.safetensors'
    return path


def available(backend, checkpoint):
    if not checkpoint:
        return False
    path = Path(checkpoint)
    if backend == 'da3':
        return path.is_dir() and (path / 'model.safetensors').is_file() and (path / 'config.json').is_file()
    return path.is_file()


def _numpy(value):
    import numpy as np
    return value.detach().float().cpu().numpy() if hasattr(value, 'detach') else np.asarray(value)


class Geometry:
    """Loaded once; predict(paths) -> rgb, depth, confidence, extrinsics (N,3,4), intrinsics (N,3,3)."""

    def __init__(self, backend, checkpoint, resolution=None):
        if backend not in BACKENDS:
            raise ValueError(f'Unknown geometry model {backend}')
        import torch
        self.backend, self.resolution = backend, resolution or RESOLUTION[backend]
        if backend == 'vggt_omega':
            from vggt_omega.models import VGGTOmega
            self.model = VGGTOmega().to('cuda').eval()
            self.model.load_state_dict(torch.load(checkpoint, map_location='cpu', weights_only=True))
        else:
            from depth_anything_3.api import DepthAnything3
            self.model = DepthAnything3.from_pretrained(str(checkpoint)).to('cuda').eval()

    def close(self):
        import torch
        del self.model
        gc.collect()
        torch.cuda.empty_cache()

    def predict(self, paths):
        out = self._vggt(paths) if self.backend == 'vggt_omega' else self._da3(paths)
        rgb, depth, conf, e, k = out
        if rgb.shape[:3] != depth.shape or conf.shape != depth.shape or len(e) != len(paths) or len(k) != len(paths):
            raise ValueError('Geometry/image alignment mismatch')
        return out

    def _vggt(self, paths):
        import numpy as np
        import torch
        from vggt_omega.utils.load_fn import load_and_preprocess_images
        from vggt_omega.utils.pose_enc import encoding_to_camera
        images = load_and_preprocess_images(paths, image_resolution=self.resolution).to('cuda')
        with torch.inference_mode():
            pred = self.model(images)
        extrinsics, intrinsics = encoding_to_camera(pred['pose_enc'], pred['images'].shape[-2:])

        def batch(x, rank):
            x = _numpy(x)
            if x.ndim == rank+1 and x.shape[0] == 1:
                x = x[0]
            if x.ndim != rank:
                raise ValueError('Unexpected upstream tensor rank; check pinned model revision')
            return x
        rgb = batch(pred['images'], 4).transpose(0, 2, 3, 1)
        depth = batch(pred['depth'], 4)[..., 0]
        conf = _numpy(pred['depth_conf'])
        if conf.ndim == 4 and conf.shape[0] == 1:
            conf = conf[0]
        e, k = batch(extrinsics, 3), batch(intrinsics, 3)
        del pred, images
        gc.collect()
        torch.cuda.empty_cache()
        return np.clip(rgb*255, 0, 255).astype('uint8'), depth, conf, e, k

    def _da3(self, paths):
        import numpy as np
        import torch
        # 'first' keeps the first frame as the reference view, like VGGT-Omega; batches are joined on shared frames.
        pred = self.model.inference(list(paths), process_res=self.resolution, ref_view_strategy='first')
        depth = np.asarray(pred.depth, np.float32)
        conf = np.asarray(pred.conf if pred.conf is not None else np.ones_like(depth), np.float32)
        e = np.asarray(pred.extrinsics, np.float64)[:, :3, :4]
        k = np.asarray(pred.intrinsics, np.float64)
        rgb = np.asarray(pred.processed_images, np.uint8)
        del pred
        gc.collect()
        torch.cuda.empty_cache()
        return rgb, depth, conf, e, k



def preprocessor(backend):
    """The model's image preprocessing on its own (no weights), for mapping a drawn box onto the frames/ grid."""
    if backend == 'vggt_omega':
        from vggt_omega.utils.load_fn import load_and_preprocess_images
        return load_and_preprocess_images
    from depth_anything_3.utils.io.input_processor import InputProcessor
    processor = InputProcessor()

    def run(paths, image_resolution):
        tensor, _, _ = processor(paths, process_res=image_resolution)
        return tensor
    return run


def describe(config):
    """Geometry models this config can run, for /api/gpu and the import window."""
    ck = config.get('checkpoints') or {}
    rows = []
    for backend in BACKENDS:
        path = ck.get(backend)
        if not available(backend, path):
            continue
        lic = licence(backend, path)
        confirmed = lic['commercial'] or config.get(f'{"vggt" if backend == "vggt_omega" else backend}_research_use') is True
        label = LABELS[backend] + (f' · {lic["model"]}' if lic.get('model') else '')
        rows.append({'id': backend, 'label': label, 'licence': lic['name'], 'commercial': lic['commercial'],
                     'available': confirmed, **({} if confirmed else {'note': '需要确认非商业研究许可'})})
    return rows


def default(config, rows=None):
    rows = describe(config) if rows is None else rows
    usable = [r['id'] for r in rows if r['available']]
    wanted = config.get('geometry_model') or DEFAULT
    return wanted if wanted in usable else (usable[0] if usable else None)


if __name__ == '__main__':
    import sys
    print(json.dumps(describe(json.loads(Path(sys.argv[1]).read_text())), ensure_ascii=False, indent=1))
