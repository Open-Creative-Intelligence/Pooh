"""MediaPipe image and world poses on SAM-masked person crops. Runs in its own environment as a script:

  python pose_2d.py REQUEST.json RESULT.json

REQUEST: {"model": ".../pose_landmarker_heavy.task", "items": [{"key": str, "image": path, "mask": path}, ...]}
RESULT:  {"items": {key: {"landmarks": [[x_px, y_px, visibility], ...33] | null, "world": [[x,y,z], ...33] | null}}}
World points are in metres from the hip midpoint, approximately camera aligned (right, down, away).
Pixels are on the given image's grid. No spatial_harness imports, so the environment needs only mediapipe, numpy, Pillow.
"""
import json
import sys

import numpy as np
from PIL import Image


def run(request):
    import mediapipe as mp
    vision = mp.tasks.vision
    options = vision.PoseLandmarkerOptions(base_options=mp.tasks.BaseOptions(model_asset_path=request['model']),
                                           running_mode=vision.RunningMode.IMAGE, num_poses=1,
                                           min_pose_detection_confidence=.4, min_pose_presence_confidence=.4)
    out = {}
    with vision.PoseLandmarker.create_from_options(options) as model:
        for item in request['items']:
            with Image.open(item['image']) as im:
                rgb = np.asarray(im.convert('RGB'))
            with Image.open(item['mask']) as im:
                mask = np.asarray(im) > 0
            yy, xx = np.nonzero(mask)
            if not len(xx) or mask.shape != rgb.shape[:2]:
                out[item['key']] = {'landmarks': None, 'world': None}
                continue
            h, w = mask.shape
            pad = int(.1 * max(xx.max() - xx.min(), yy.max() - yy.min())) + 4
            x0, x1 = max(0, xx.min() - pad), min(w, xx.max() + pad + 1)
            y0, y1 = max(0, yy.min() - pad), min(h, yy.max() + pad + 1)
            crop = rgb[y0:y1, x0:x1].copy()
            crop[~mask[y0:y1, x0:x1]] //= 3        # dim other people so the detector keeps to this one
            result = model.detect(mp.Image(image_format=mp.ImageFormat.SRGB, data=np.ascontiguousarray(crop)))
            if not result.pose_landmarks:
                out[item['key']] = {'landmarks': None, 'world': None}
                continue
            out[item['key']] = {'landmarks': [[round(x0 + p.x * (x1 - x0), 2), round(y0 + p.y * (y1 - y0), 2),
                                              min(float(p.visibility), float(p.presence))]
                                             for p in result.pose_landmarks[0]],
                                'world': ([[p.x, p.y, p.z] for p in result.pose_world_landmarks[0]]
                                          if result.pose_world_landmarks else None)}
    return {'items': out}


if __name__ == '__main__':
    request = json.loads(open(sys.argv[1]).read())
    open(sys.argv[2], 'w').write(json.dumps(run(request)))
