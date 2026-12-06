"""Measure visible furniture footprints in a reconstruction's shared world (no Blender)."""
import json
import tempfile
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

from spatial_harness.reconstruction.cloud_sequence import read_ply
from spatial_harness.reconstruction.frame_timeline import sha256


def transform(points, matrix):
    m = np.asarray(matrix)
    return np.asarray(points) @ m[:3, :3].T + m[:3, 3]


def bundle_file(root, name):
    path = (root / name).resolve()
    if not path.is_relative_to(root):
        raise ValueError('Path outside reconstruction')
    return path


def source_index(frame):
    return frame.get('source_frame_index', frame['index'])


def frames_for(manifest, indices, limit):
    frames = manifest['frames']
    if indices is None:
        return [frames[i] for i in np.linspace(0, len(frames)-1, min(limit, len(frames)), dtype=int)]
    lookup = {source_index(f): f for f in frames}
    if not 1 <= len(indices) <= limit or len(set(indices)) != len(indices) or any(i not in lookup for i in indices):
        raise ValueError(f'Supply 1 to {limit} distinct reconstructed source indices')
    return [lookup[i] for i in indices]


def ground_frame(points, up_hint, cameras=None):
    """RANSAC near the lower envelope. Camera image up is a prior, not a gravity measurement."""
    rng = np.random.default_rng(37)
    p = np.asarray(points, dtype=float)
    p = p[np.isfinite(p).all(1)]
    if len(p) < 60:
        raise ValueError('Insufficient floor evidence')
    p = p[rng.choice(len(p), min(len(p), 10000), replace=False)]
    hint = np.asarray(up_hint, dtype=float)
    if hint.shape != (3,) or not np.isfinite(hint).all() or np.linalg.norm(hint) < 1e-8:
        raise ValueError('Supply a finite scene up hint')
    hint = hint / np.linalg.norm(hint)
    scale = np.linalg.norm(np.ptp(np.quantile(p, [.02, .98], axis=0), axis=0))
    tol = max(scale * .005, 1e-7)
    lower = p[p @ hint <= np.quantile(p @ hint, .32)]
    def search(pool, trials):
        best, score = None, 0
        for i in range(trials):
            candidates = pool if i % 3 else p
            a, b, c = candidates[rng.choice(len(candidates), 3, replace=False)]
            n = np.cross(b-a, c-a)
            n /= max(np.linalg.norm(n), 1e-12)
            if n @ hint < 0:
                n = -n
            if n @ hint < .7:
                continue
            d = (p-a) @ n
            support = np.abs(d) < tol
            if cameras is not None and np.median((cameras-a) @ n) <= tol:
                continue
            # A tabletop or ceiling has substantial evidence beneath it.
            value = support.sum() - 4 * (d < -2*tol).sum()
            if value > score and support.sum() >= 30:
                best, score = support, value
        return best
    best = search(lower,700)
    if best is None:
        # When a foreground actor hides most of the floor, sample triples from the lowest
        # returns. Rank hypotheses against the entire cloud, including points beneath them.
        lowest = p[p @ hint <= np.quantile(p @ hint,.07)]
        best = search(lowest,1200)
    if best is None:
        raise ValueError('No supported lower plane; check the views and up hint')
    q = p[best]
    center = q.mean(0)
    n = np.linalg.svd(q-center, full_matrices=False)[2][-1]
    if n @ hint < 0:
        n = -n
    x = np.eye(3)[0 if abs(n[0]) < .9 else 1]
    x = x - n * (x @ n)
    x /= np.linalg.norm(x)
    m = np.eye(4)
    m[:3, :3] = [x, np.cross(n, x), n]
    m[:3, 3] = -m[:3, :3] @ (n * (center @ n))
    return m, dict(normal=n.tolist(), center_scene=center.tolist(), inliers=int(best.sum()),
                   sample_count=len(p), median_residual=float(np.median(abs((q-center) @ n))),
                   tolerance=float(tol), below_fraction=float(np.mean((p-center) @ n < -2*tol)))


def angular_runs(theta):
    """Break the measured circumference at gaps. Angles increase CCW and can exceed 360."""
    a = np.sort(np.degrees(theta) % 360)
    gaps = np.diff(np.r_[a, a[0]+360])
    cuts = np.flatnonzero(gaps > max(9., 6*np.median(gaps)))
    if not len(cuts):
        return [(0., 360.)]
    runs = []
    for start, end in zip(cuts, np.roll(cuts, -1)):
        lo, hi = a[(start+1) % len(a)], a[end]
        hi += 360 if hi < lo else 0
        if hi-lo >= 5:
            runs.append((float(lo), float(hi)))
    return runs


def fit_footprint(xy):
    """Compare a robust oriented box/line to circles supported across observed angular bins."""
    xy = np.asarray(xy, dtype=float)
    if len(xy) < 12:
        raise ValueError('Too few selected points for a footprint')
    span = np.linalg.norm(np.ptp(np.quantile(xy, [.01,.99], axis=0), axis=0))
    cell = max(span / 180, 1e-8)
    grid = np.unique(np.rint(xy / cell).astype(int), axis=0) * cell
    if len(grid) < 10:
        raise ValueError('Degenerate footprint')
    # Orient the bounding rectangle by its robust minimum area.
    box = None
    for t in np.radians(np.arange(0, 90, 1.5)):
        axes = np.array([[np.cos(t), np.sin(t)], [-np.sin(t), np.cos(t)]])
        lo, hi = np.quantile(grid @ axes.T, [.015, .985], axis=0)
        area = np.prod(hi-lo)
        if box is None or area < box[0]:
            box = area, lo, hi, axes
    _, lo, hi, axes = box
    extent = hi-lo
    center = ((hi+lo)/2) @ axes
    axis = axes[np.argmax(extent)]
    length, width = max(extent), min(extent)
    along = (grid-center) @ axes.T
    corners = np.array([[lo[0],lo[1]], [hi[0],lo[1]], [hi[0],hi[1]], [lo[0],hi[1]], [lo[0],lo[1]]]) @ axes
    line = width < .15*length
    outline = np.array([center-axis*length/2, center+axis*length/2]) if line else corners
    box_error = abs(along[:,np.argmin(extent)]) if line else np.min(abs(abs(along)-extent/2), axis=1)
    fallback = dict(kind='line' if line else 'rectangle', center=center.tolist(), radius=None,
                    angle_range_deg=None, orientation_deg=float(np.degrees(np.arctan2(*axis[::-1]))),
                    length=float(length), width=float(width), outline=outline.tolist(),
                    median_residual=float(np.median(box_error)), support_fraction=1.)
    rng = np.random.default_rng(19)
    sample = grid[rng.choice(len(grid), min(2400,len(grid)), replace=False)]
    band = max(span*.045, cell*2)
    best, best_score = None, 0
    for _ in range(400):
        a,b,c = sample[rng.choice(len(sample),3,replace=False)]
        sides = np.array([b-a,c-a])
        if abs(np.linalg.det(sides)) < cell**2:
            continue
        origin = a + np.linalg.solve(2*sides, (sides*sides).sum(1))
        radius = np.linalg.norm(a-origin)
        if not span*.07 < radius < span*2:
            continue
        errors = abs(np.linalg.norm(sample-origin,axis=1)-radius)
        score = np.maximum(0,1-(errors/band)**2).sum()
        if score > best_score:
            best, best_score = (origin, radius), score
    if best is None:
        return [fallback]
    origin,radius = best
    for _ in range(4):
        radii = np.linalg.norm(grid-origin,axis=1)
        fitted = grid[abs(radii-radius) <= band]
        # Geometric least squares on the radius and centre; works on partial arcs.
        delta = fitted-origin
        d = np.maximum(np.linalg.norm(delta,axis=1),1e-12)
        step = np.linalg.lstsq(np.c_[delta/d[:,None], np.ones(len(d))], d-radius, rcond=None)[0]
        origin, radius = origin+step[:2], radius+step[2]
    radii = np.linalg.norm(grid-origin,axis=1)
    mask = abs(radii-radius) <= band
    delta = grid[mask]-origin
    angles = np.arctan2(delta[:,1],delta[:,0])
    runs = angular_runs(angles)
    coverage = sum(hi-lo for lo,hi in runs)
    if (not runs or coverage < 28 or mask.mean() < .40 or
            np.ptp(grid[mask] @ axis) < .63*length):
        return [fallback]
    error = np.median(abs(radii[mask]-radius))
    # Rectangular outlines and filled rectangles have stronger straight edges/fill.
    fill = len(grid)*cell**2/max(length*width,cell**2)
    if (line and (error >= fallback['median_residual']*.8 or coverage < 40)
        or (not line and (fill > .72 or error > fallback['median_residual']*1.25))):
        return [fallback]
    result = []
    for lo,hi in runs:
        t = np.linspace(np.radians(lo), np.radians(hi), max(3,int(hi-lo)//3+1))
        rim = origin + radius*np.c_[np.cos(t),np.sin(t)]
        local = mask & (((np.degrees(np.arctan2((grid-origin)[:,1], (grid-origin)[:,0]))-lo)%360) <= hi-lo+1e-6)
        if local.sum()<3:
            continue
        result.append(dict(kind='ring' if hi-lo==360 else 'arc', center=origin.tolist(), radius=float(radius),
                           angle_range_deg=[lo,hi], length=float(radius*np.radians(hi-lo)),
                           width=float(np.ptp(np.quantile(radii[local],[.05,.95]))),
                           median_residual=float(np.median(abs(radii[local]-radius))),
                           support_fraction=float(local.mean()), outline=rim.tolist()))
    return result or [fallback]


def _clouds(root, names):
    arrays = []
    for path in names:
        p = read_ply(bundle_file(root,path))['xyz']
        arrays.append(p[np.isfinite(p).all(1)][::max(1,len(p)//15000)])
    return np.concatenate(arrays) if arrays else np.empty((0,3))


def _sections(root, manifest, frames, track_ids, interval, up_hint, bounds):
    selected = {f['index'] for f in frames}
    objects = {o['id']:o for o in manifest['objects']}
    if track_ids and (len(set(track_ids))!=len(track_ids) or any(t not in objects for t in track_ids)):
        raise ValueError('Expected distinct known SAM track IDs')
    def track_cloud(track):
        return _clouds(root,[e['path'] for e in track['frames'] if e['frame_index'] in selected])
    residual = _clouds(root,[f['residual'] for f in frames if f.get('residual')])
    floor_tracks = [o for o in objects.values() if o['label'].lower() in ('floor','ground','ground plane')]
    ground = np.concatenate([residual]+[track_cloud(o) for o in floor_tracks])
    cameras = np.array([f['calibration']['world_to_camera'] for f in frames])
    positions = np.array([-c[:3,:3].T @ c[:3,3] for c in cameras])
    matrix, floor = ground_frame(ground, up_hint if up_hint is not None else -np.mean(cameras[:,1,:3],0), positions)
    groups = {t:track_cloud(objects[t]) for t in track_ids} if track_ids else {None:residual}
    return {t:slice_cloud(transform(p,matrix),interval,bounds) for t,p in groups.items()}, matrix, floor


def slice_cloud(q, interval, bounds):
    if interval is not None:
        if len(interval)!=2 or not np.isfinite(interval).all() or interval[0]>=interval[1]:
            raise ValueError('Supply increasing finite heights in reconstruction units')
        q = q[(q[:,2]>=interval[0]) & (q[:,2]<=interval[1])]
    if bounds is not None:
        if len(bounds)!=4 or not np.isfinite(bounds).all() or np.any(np.array(bounds[:2]) >= bounds[2:]):
            raise ValueError('Expected aligned [xmin,ymin,xmax,ymax]')
        q = q[((q[:,:2]>=bounds[:2]) & (q[:,:2]<=bounds[2:])).all(1)]
    return q


def section_points(root, manifest, frames, track_ids, interval, up_hint=None, bounds=None):
    groups,matrix,floor = _sections(root,manifest,frames,track_ids,interval,up_hint,bounds)
    return np.concatenate(list(groups.values())),matrix,floor


def plan_canvas(points, size=700):
    lo,hi = points.min(0), points.max(0)
    scale = (size-64)/max(*(hi-lo),1e-8)
    def pixels(xy):
        return (np.asarray(xy)-(hi+lo)/2)*[scale,-scale]+size/2
    return Image.new('RGB',(size,size), '#19232b'), pixels


def observed_contour(xy):
    """Return exposed cell edges of the observed footprint, preserving holes and disconnected pieces."""
    step = max(np.ptp(xy,axis=0).max()/140,1e-8)
    cells = set(map(tuple,np.floor(xy/step).astype(int)))
    edges = []
    for x,y in sorted(cells):
        for dx,dy,a,b in [(0,-1,(x,y),(x+1,y)),(1,0,(x+1,y),(x+1,y+1)),
                          (0,1,(x+1,y+1),(x,y+1)),(-1,0,(x,y+1),(x,y))]:
            if (x+dx,y+dy) not in cells:
                edges.append([a,b])
    return np.array(edges)*step, step


def reconstruction_manifest(ws):
    """Require existing reconstruction inputs; never manufacture evidence or choose a fallback."""
    path = ws.path('evidence/reconstruction/manifest.json')
    guidance = ('Inspect prepare_scene_evidence and report the blocked measurement/cloud review. '
                'Obtain the required 3D evidence or explicit permission for an image-based estimate; '
                'do not silently downgrade or retry without new evidence.')
    if not path.is_file():
        raise ValueError('Reconstruction manifest is missing. ' + guidance)
    try:
        manifest = json.loads(path.read_text())
    except (OSError, ValueError) as exc:
        raise ValueError('Reconstruction manifest is unreadable or invalid. ' + guidance) from exc
    if (not isinstance(manifest, dict) or not isinstance(manifest.get('frames'), list)
            or not manifest['frames'] or not isinstance(manifest.get('objects'), list)):
        raise ValueError('Reconstruction manifest lacks source frames or an object catalog. ' + guidance)
    return manifest


def measure_layout(ws, track_ids=None, height_range=None, source_indices=None, up_hint=None, bounds=None):
    if not (track_ids or height_range):
        raise ValueError('Select furniture track IDs or a height interval above the floor')
    root = ws.path('evidence/reconstruction')
    manifest = reconstruction_manifest(ws)
    frames = frames_for(manifest,source_indices,24)
    groups,matrix,floor = _sections(root,manifest,frames,track_ids,height_range,up_hint,bounds)
    points = np.concatenate(list(groups.values()))
    inverse = np.linalg.inv(matrix)
    fits = []
    def scene(xy,height):
        a = np.asarray(xy)
        return transform(np.concatenate((a,np.full((*a.shape[:-1],1),height)),axis=-1),inverse).tolist()
    for track,q in groups.items():
        for f in fit_footprint(q[:,:2]):
            h = float(np.median(q[:,2]))
            f.update(track_id=track,aligned_height=h,center_scene=scene(f['center'],h),
                     outline_scene=scene(f['outline'],h))
            fits.append(f)
    h = np.median(points[:,2])
    edges,step = observed_contour(points[:,:2])
    im, pixels = plan_canvas(points[:,:2])
    xy = np.rint(pixels(points[:,:2])).astype(int)
    color = (points[:,2]-points[:,2].min())/max(np.ptp(points[:,2]),1e-12)
    rgb = np.asarray(im).copy()
    rgb[xy[:,1],xy[:,0]] = np.stack([60+175*color,175+65*color,255-200*color],axis=1)
    im = Image.fromarray(rgb)
    draw = ImageDraw.Draw(im)
    for f in fits:
        draw.line(list(map(tuple,pixels(f['outline']))), fill='#ff699a',width=2)
    draw.text((10,8),'Height: blue (low) to yellow (high)   |   pink: visible fit')
    out = Path(tempfile.mkdtemp(dir=ws.path('work'),prefix='layout-'))
    im.save(out/'plan.png')
    report = dict(source_manifest_sha256=sha256(root/'manifest.json'),scene_to_ground=matrix.tolist(),ground_to_scene=inverse.tolist(),floor=floor,
                  units='reconstruction units',coordinates='scene is reconstruction world; aligned XY is floor, Z is up',
                  limitation='Fits describe observed points only. Occluded gaps have no measured surface.',
                  source_indices=[source_index(f) for f in frames],track_ids=track_ids or [],height_range=height_range,
                  bounds=bounds, up_hint=up_hint, aligned_height=float(h),point_count=len(points),fits=fits,
                  contour_cell_size=float(step),contour=str((out/'contour.json').relative_to(ws.root)),plan=str((out/'plan.png').relative_to(ws.root)))
    (out/'contour.json').write_text(json.dumps(dict(aligned_edges=edges.tolist(),scene_edges=scene(edges,h))))
    report['report'] = str((out/'layout.json').relative_to(ws.root))
    (out/'layout.json').write_text(json.dumps(report))
    return report
