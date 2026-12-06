"""Persist pixel-aligned geometry evidence without changing its scale or grid."""
from pathlib import Path
import numpy as np

def save_depth_evidence(root, index, depth, confidence, valid):
    depth=np.asarray(depth);confidence=np.asarray(confidence);valid=np.asarray(valid,dtype=bool)
    if depth.ndim!=2 or confidence.shape!=depth.shape or valid.shape!=depth.shape:
        raise ValueError('Depth, confidence and validity must share the image grid')
    if np.any(valid & (~np.isfinite(depth) | (depth<=0))):
        raise ValueError('Valid depth includes nonpositive or nonfinite values')
    folder=Path(root)/'depth';folder.mkdir(exist_ok=True)
    result={}
    for key,array,suffix in [('depth',depth.astype(np.float32),'depth'),('depth_confidence',confidence.astype(np.float32),'confidence'),('valid_depth',valid,'valid')]:
        path=folder/f'{index:06d}-{suffix}.npy';np.save(path,array,allow_pickle=False);result[key]=str(path.relative_to(root))
    result['depth_semantics']={'axis':'camera_z','units':'shared reconstruction units, not verified metres','grid':'same as frame image and calibration','invalid':'consult valid_depth; no hole filling','confidence':'raw model output, not calibrated probability'}
    return result


def encode_maps(root, index, depth, valid, *, units, scale_status, confidence_note='validity threshold is not calibrated confidence'):
    """Pixel-aligned depth/validity as PNG (the import contract accepts only PNG/JPG/PLY/JSON).

    Returns the maps record; the caller writes it as JSON and may add normals with add_normals."""
    from PIL import Image
    depth=np.asarray(depth,dtype=float);valid=np.asarray(valid,dtype=bool)
    if depth.ndim!=2 or valid.shape!=depth.shape:raise ValueError('Depth and validity must share the image grid')
    if np.any(valid & (~np.isfinite(depth) | (depth<=0))):raise ValueError('Valid depth includes nonpositive or nonfinite values')
    folder=Path(root)/'maps';folder.mkdir(exist_ok=True)
    unit=float(depth[valid].max())/65535 if valid.any() else 1.0
    codes=np.zeros(depth.shape,dtype='uint16')
    codes[valid]=np.clip(np.rint(depth[valid]/unit),1,65535).astype('uint16')
    Image.fromarray(codes).save(folder/f'{index:06d}-depth.png')
    Image.fromarray(valid.astype('uint8')*255).save(folder/f'{index:06d}-valid.png')
    return {'depth':f'maps/{index:06d}-depth.png','valid':f'maps/{index:06d}-valid.png','depth_axis':'camera_z',
            'depth_metres_per_code':unit,'depth_units':units,'depth_invalid_code':0,'depth_max_quantization_error':unit,
            'scale_status':scale_status,'confidence':None,'confidence_note':confidence_note,'normal':None,
            'source_grid':'same integer pixel centres as the frame image'}


def add_vggt_confidence(root, index, maps, confidence, depth, points, rgb, quantile=.8):
    """Keep original float32 score bits and a bounded, shared-world high-rank point sample."""
    from PIL import Image
    from .geometry import write_ply
    conf=np.ascontiguousarray(confidence,dtype='<f4')
    if conf.shape!=depth.shape or points.shape!=(*depth.shape,3) or rgb.shape!=points.shape:
        raise ValueError('Confidence, depth, colours and world points must share the inference grid')
    if not 0<quantile<1:
        raise ValueError('Expected a confidence quantile between zero and one')
    root=Path(root); name=f'maps/{index:06d}-confidence.png'
    Image.fromarray(conf.view('uint8').reshape(*conf.shape,4)).save(root/name,compress_level=1)
    eligible=np.isfinite(conf)&np.isfinite(depth)&(depth>0)
    scores=conf[eligible]
    threshold=float(np.quantile(scores,quantile)) if len(scores) else None
    distinct=bool(len(scores) and scores.min()<scores.max())
    selected=eligible & (conf>=threshold) if distinct else np.zeros_like(eligible)
    path=f'high-confidence/{index:06d}.ply'
    stats=write_ply(root/path,points[selected],rgb[selected],limit=12000)
    maps.update(confidence=name,confidence_encoding='float32_le_rgba8',
        confidence_note='Raw VGGT-Omega depth_conf on this inference grid. Rankings are frame-local; scores are not probabilities.',
        high_confidence={'quantile':quantile,'threshold':threshold,'population':'finite confidence and finite positive depth across this frame',
                         'eligible_pixels':int(eligible.sum()),'selected_pixels':int(selected.sum()),
                         'distinct_scores':distinct,
                         'cloud':path,'exported_point_count':stats['point_count']})


def read_vggt_confidence(path):
    """Recover IEEE754 values from the lossless RGBA byte container."""
    from PIL import Image
    with Image.open(path) as im:
        if im.mode!='RGBA':
            raise ValueError('Invalid raw-confidence PNG encoding')
        data=np.ascontiguousarray(np.asarray(im))
    return data.view('<f4').reshape(data.shape[:2])


def add_normals(root, index, maps, normal, normal_valid, *, world_rotation, source):
    """Attach OpenCV-camera normals (MoGe) to one frame's maps; world_rotation maps camera to world."""
    from PIL import Image
    normal=np.asarray(normal,dtype=float);normal_valid=np.asarray(normal_valid,dtype=bool)
    if normal.ndim!=3 or normal.shape[2]!=3 or normal_valid.shape!=normal.shape[:2]:raise ValueError('Normal grid mismatch')
    nv=normal_valid&np.isfinite(normal).all(-1)&(np.linalg.norm(np.nan_to_num(normal),axis=-1)>1e-6)
    encoded=np.zeros(normal.shape,dtype='uint8')
    unit=normal[nv]/np.linalg.norm(normal[nv],axis=1)[:,None]
    encoded[nv]=np.rint((np.clip(unit,-1,1)+1)*127.5).astype('uint8')
    folder=Path(root)/'maps';folder.mkdir(exist_ok=True)
    Image.fromarray(encoded).save(folder/f'{index:06d}-normal.png')
    Image.fromarray(nv.astype('uint8')*255).save(folder/f'{index:06d}-normal-valid.png')
    maps.update(normal=f'maps/{index:06d}-normal.png',normal_valid=f'maps/{index:06d}-normal-valid.png',
                normal_source=source,normal_coordinates='OpenCV camera',
                normal_decode='RGB / 127.5 - 1; renormalize; consult normal_valid',
                normal_world_rotation=np.asarray(world_rotation,dtype=float).tolist())
    return maps
