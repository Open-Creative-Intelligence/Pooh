"""Source-region measurements for agent-authored scenes; no room templates or model calls."""
import hashlib
import json
import uuid
import numpy as np
from PIL import Image, ImageDraw
from .geometry import unproject
from .motion import read_points


def fit_plane(points, tolerance):
    """Robust dominant plane, unsigned normal; never establishes floor or gravity."""
    if len(points) < 30:
        return {'status': 'insufficient_points'}
    q = points[np.linspace(0, len(points)-1, min(len(points), 3000), dtype=int)]
    rng = np.random.default_rng(0)
    best = np.zeros(len(q), dtype=bool)
    for _ in range(96):
        a, b, c = q[rng.choice(len(q), 3, replace=False)]
        n = np.cross(b-a, c-a)
        length = np.linalg.norm(n)
        if length < 1e-12:
            continue
        n /= length
        inside = abs((q-a) @ n) <= tolerance
        if inside.sum() > best.sum():
            best = inside
    if best.sum() < 30:
        return {'status': 'no_supported_plane'}
    center = q[best].mean(0)
    _, singular, vectors = np.linalg.svd(q[best]-center, full_matrices=False)
    if singular[1] < max(singular[0]*1e-5, 1e-10):
        return {'status': 'degenerate_region'}
    n = vectors[-1]
    if n[np.argmax(abs(n))] < 0:
        n = -n
    distances = abs((points-center) @ n)
    keep = distances <= tolerance
    return {'status': 'dominant_plane_candidate' if keep.mean() >= .6 else 'mixed_geometry',
            'normal_unsigned': n.tolist(), 'offset': float(-center @ n),
            'inlier_fraction': float(keep.mean()), 'tolerance': tolerance,
            'median_residual': float(np.median(distances)),
            'inlier_p95_residual': float(np.quantile(distances[keep], .95)) if keep.any() else None,
            'semantic_role': 'unknown', 'gravity_verified': False}


def measure(ws, frame_index, polygon, object_id=None, exclude_object_ids=None,
            confidence_quantile=None, plane_tolerance=None, use_frame_high_confidence=False):
    base = ws.path('evidence/reconstruction')
    used = {}
    def file(relative):
        path = (base / relative).resolve()
        if not path.is_relative_to(base.resolve()) or not path.is_file():
            raise ValueError('Evidence path missing or outside bundle')
        used[relative] = hashlib.sha256(path.read_bytes()).hexdigest()
        return path
    manifest = json.loads(file('manifest.json').read_text())
    if manifest.get('schema') != 'spatial-perception-v1':
        raise ValueError('Expected spatial-perception-v1')
    matches = [f for f in manifest['frames'] if f['index'] == frame_index]
    if len(matches) != 1:
        raise ValueError('Choose one source frame index')
    frame = matches[0]
    image = Image.open(file(frame['image'])).convert('RGB')
    w, h = image.size
    c = frame['calibration']
    if (c['width'], c['height']) != (w, h):
        raise ValueError('Image/calibration grid mismatch')
    poly = np.asarray(polygon, dtype=float)
    if poly.ndim != 2 or poly.shape[1] != 2 or not 3 <= len(poly) <= 64 or not np.isfinite(poly).all() or np.any((poly<0)|(poly>1)):
        raise ValueError('Use 3–64 normalized [x,y] polygon vertices in [0,1]')
    vertices = [tuple(v) for v in poly * [w-1, h-1]]
    region = Image.new('L', (w,h)); ImageDraw.Draw(region).polygon(vertices, fill=255)
    selected = np.array(region)>0
    if selected.sum() < 9:
        raise ValueError('Region too small')
    objects = {o['id']: o for o in manifest['objects']}
    def object_mask(oid):
        if oid not in objects:
            raise ValueError('Unknown source object ID')
        obs = [o for o in objects[oid]['frames'] if o['frame_index']==frame_index]
        if len(obs)!=1 or not obs[0].get('mask'):
            raise ValueError('Object has no mask at this exact frame')
        a = np.asarray(Image.open(file(obs[0]['mask'])).convert('L'))>0
        if a.shape != (h,w):
            raise ValueError('Mask/source grid mismatch')
        return a
    if object_id is not None:
        selected &= object_mask(object_id)
    for oid in exclude_object_ids or []:
        selected &= ~object_mask(oid)
    if not selected.any():
        raise ValueError('Selection empty after object mask filtering')
    e = np.asarray(c['world_to_camera'], dtype=float)
    if e.shape != (4,4) or not np.isfinite(e).all() or not np.allclose(e[3], [0,0,0,1]) or not np.allclose(e[:3,:3] @ e[:3,:3].T, np.eye(3), atol=1e-4) or np.linalg.det(e[:3,:3]) < .999:
        raise ValueError('Expected rigid world-to-camera calibration')
    k = np.array([[c['fx'],0,c['cx']],[0,c['fy'],c['cy']],[0,0,1.]])
    confidence = None; maps = {}; normals = None; normal_valid = None
    if frame.get('evidence_maps'):
        maps = json.loads(file(frame['evidence_maps']).read_text())
        if maps.get('depth_axis') != 'camera_z':
            raise ValueError('Unknown depth axis')
        scale = maps['depth_metres_per_code']
        if not np.isfinite(scale) or scale <= 0:
            raise ValueError('Invalid depth encoding scale')
        depth = np.asarray(Image.open(file(maps['depth'])), dtype=float)*scale
        valid = np.asarray(Image.open(file(maps['valid'])))>0
        if maps.get('confidence_encoding')=='float32_le_rgba8':
            from .evidence_maps import read_vggt_confidence
            confidence = read_vggt_confidence(file(maps['confidence']))
        if maps.get('normal') and maps.get('normal_coordinates')=='OpenCV camera':
            normals = np.asarray(Image.open(file(maps['normal'])).convert('RGB'), dtype=float)/127.5-1
            normal_valid = np.asarray(Image.open(file(maps['normal_valid'])))>0
            if normals.shape!=(h,w,3) or normal_valid.shape!=(h,w):
                raise ValueError('Normal/source grid mismatch')
        source_method = 'pixel_aligned_encoded_depth'
    elif frame.get('depth'):
        if frame.get('depth_semantics',{}).get('axis') != 'camera_z':
            raise ValueError('Unknown depth axis')
        depth = np.load(file(frame['depth']), allow_pickle=False)
        valid = np.load(file(frame['valid_depth']), allow_pickle=False).astype(bool)
        if frame.get('depth_confidence'):
            confidence = np.load(file(frame['depth_confidence']), allow_pickle=False)
        source_method = 'pixel_aligned_native_depth'
    else:
        # Sparse fallback: z-buffer ALL same-frame evidence before applying selection.
        # This rejects hidden points; never join observations at different times.
        clouds = [frame['residual']] if frame.get('residual') else []
        clouds += [f['path'] for o in objects.values() for f in o['frames'] if f['frame_index']==frame_index]
        pts = [read_points(file(name), limit=1_000_000) for name in dict.fromkeys(clouds)]
        if not pts:
            return {'status':'missing_geometry', 'frame_index':frame_index, 'geometry_verified':False}
        camera = np.concatenate(pts) @ e[:3,:3].T + e[:3,3]
        camera = camera[camera[:,2]>1e-8]
        uv = camera @ k.T
        uv = np.rint(uv[:,:2]/uv[:,2:]).astype(int)
        keep = (uv[:,0]>=0)&(uv[:,0]<w)&(uv[:,1]>=0)&(uv[:,1]<h)
        uv=uv[keep];camera=camera[keep]
        depth=np.full((h,w),np.inf)
        np.minimum.at(depth,(uv[:,1],uv[:,0]),camera[:,2])
        valid=np.isfinite(depth)
        source_method='sparse_projected_cloud_zbuffer_rounded_pixels'
    if depth.shape!=(h,w) or valid.shape!=(h,w) or (confidence is not None and confidence.shape!=(h,w)):
        raise ValueError('Depth/valid/confidence/source grid mismatch')
    valid &= np.isfinite(depth)&(depth>0)
    threshold = None
    if confidence is not None:
        valid &= np.isfinite(confidence)
    before = int((selected & valid).sum())
    frame_support = None
    tier = maps.get('high_confidence')
    if tier and confidence is not None:
        cutoff = tier.get('threshold')
        high = np.zeros_like(valid)
        if cutoff is not None and tier.get('distinct_scores'):
            high = valid & (confidence >= cutoff)
        count = int((selected & high).sum())
        frame_support = {'quantile':tier['quantile'], 'threshold':cutoff, 'pixels':count,
                         'fraction_of_selection':count / int(selected.sum())}
        if use_frame_high_confidence:
            valid = high
    elif use_frame_high_confidence:
        raise ValueError('This frame has no recorded raw-confidence tier')
    if confidence_quantile is not None:
        if not 0 <= confidence_quantile < 1:
            raise ValueError('Confidence quantile must be in [0,1)')
        if confidence is None:
            raise ValueError('Raw confidence unavailable; binary validity is not confidence')
        scores=confidence[selected & valid]
        if len(scores):
            threshold=float(np.quantile(scores,confidence_quantile))
            valid &= confidence>=threshold
    safe_depth=np.where(valid,depth,0.)
    points = unproject(safe_depth,k,e)[selected & valid]
    result={'schema':'pooh-region-measurement-v1','frame_index':frame_index,
            'time_seconds':frame['time_seconds'],'image':frame['image'], 'polygon':poly.tolist(),
            'object_id':object_id,'excluded_object_ids':exclude_object_ids or [],
            'coordinates':manifest.get('coordinates','unknown'), 'units':manifest.get('units','unknown'),
            'camera_pose_status':manifest.get('camera_pose_status','unspecified'),
            'method':source_method,'selected_pixels':int(selected.sum()),'valid_samples':len(points),
            'sample_coverage':float(len(points)/selected.sum()),'valid_before_confidence_filter':before,
            'confidence':{'available':confidence is not None,'quantile':confidence_quantile,'threshold':threshold,
                          'quantile_population':'eligible selected region','frame_high_confidence':frame_support,
                          'used_frame_high_confidence':use_frame_high_confidence},
            'geometry_verified':False,'status':'measured' if len(points)>=30 else 'insufficient_geometry',
            'plane':None,'normal':None,
            'limitations':['Bounds cover visible samples, not complete object size.',
                'No semantic role, static classification, support, gravity or scale accuracy inferred.',
                'Missing samples require photo-guided modeling, not holes in final geometry.',
                'Sparse projection rounds pixels and does not recover original point-pixel correspondence.']}
    if len(points)>=30:
        lo,hi=np.quantile(points,[.02,.98],axis=0)
        result['observed_bounds']={'min':lo.tolist(),'max':hi.tolist(),'quantiles':[.02,.98]}
        result['centroid']=np.median(points,axis=0).tolist()
        tolerance=plane_tolerance if plane_tolerance is not None else float(np.linalg.norm(hi-lo)*.01)
        if not np.isfinite(tolerance) or tolerance<=0:
            raise ValueError('Plane tolerance must be positive in source units')
        result['plane']=fit_plane(points,tolerance)
        result['plane']['tolerance_policy']='explicit_source_units' if plane_tolerance is not None else 'one_percent_observed_diagonal'
    if normals is not None:
        take=selected & valid & normal_valid & (np.linalg.norm(normals,axis=2)>.5)
        if take.any():
            values=normals[take] @ e[:3,:3]
            values/=np.linalg.norm(values,axis=1)[:,None]
            mean=values.mean(0);length=np.linalg.norm(mean)
            result['normal']={'mean_world_direction':(mean/length).tolist() if length>1e-8 else None,
                'direction_concentration':float(length), 'sample_count':int(take.sum()),'source':'predicted_camera_normals'}
    result['inputs_sha256']=used
    folder=ws.path('work/measurements/'+uuid.uuid4().hex);folder.mkdir(parents=True)
    marked=image.copy();ImageDraw.Draw(marked).line(vertices+[vertices[0]],fill=(255,80,40),width=3)
    marked.save(folder/'selection.png')
    coverage=np.zeros((h,w,3),dtype=np.uint8);coverage[selected]=[100,40,40];coverage[selected&valid]=[40,180,120]
    Image.fromarray(coverage).save(folder/'coverage.png')
    result['artifacts']={key:str((folder/name).relative_to(ws.root)) for key,name in [('selection','selection.png'),('coverage','coverage.png'),('report','measurement.json')]}
    (folder/'measurement.json').write_text(json.dumps(result,indent=2,allow_nan=False))
    return result


def main():
    import argparse
    from spatial_harness.core import Workspace
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('workspace')
    parser.add_argument('--frame-index',type=int,required=True)
    parser.add_argument('--polygon',type=json.loads,required=True)
    parser.add_argument('--object-id')
    parser.add_argument('--exclude-object-id',action='append',default=[])
    parser.add_argument('--confidence-quantile',type=float)
    parser.add_argument('--plane-tolerance',type=float)
    parser.add_argument('--use-frame-high-confidence',action='store_true')
    args=parser.parse_args()
    print(json.dumps(measure(Workspace(args.workspace),args.frame_index,args.polygon,
        args.object_id,args.exclude_object_id,args.confidence_quantile,args.plane_tolerance,args.use_frame_high_confidence),indent=2))


if __name__=='__main__':
    main()
