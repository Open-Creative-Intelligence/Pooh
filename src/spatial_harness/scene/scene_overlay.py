"""Source-camera cloud/surface audit. All distances use the native reconstruction scale."""
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

from spatial_harness.blender.blender_runtime import blender_command
from spatial_harness.previs.previs_timeline import frame_depth_support
from spatial_harness.reconstruction.frame_timeline import sha256
from spatial_harness.reconstruction.geometry import unproject
from spatial_harness.reconstruction.source_frame_alignment import match_pixels, original_decoder, original_video
from spatial_harness.scene.scene_layout import (bundle_file, frames_for, plan_canvas, read_ply, reconstruction_manifest, source_index, transform)

NATIVE_TO_BLENDER = [[1,0,0,0],[0,0,-1,0],[0,1,0,0],[0,0,0,1]]
FURNITURE = {'table','desk','chair','bench','screen','monitor','display','cabinet','podium','lectern',
             'vehicle','car','sofa','shelf','bed','couch','truck','bus','bookshelf','counter','furniture'}


def furniture(label):
    words = set(re.findall(r'[a-z]+',label.lower()))
    classes = FURNITURE.intersection(words | {w.removesuffix('s') for w in words})
    for cue,category in (('桌','table'),('椅','chair'),('屏','screen'),('柜','cabinet'),('讲台','podium'),('车辆','vehicle')):
        if cue in label:
            classes.add(category)
    aliases = {'desk':'table','display':'screen','monitor':'screen','lectern':'podium','couch':'sofa'}
    return {aliases.get(c,c) for c in classes}


def excluded_actor(obj):
    return (bool(set(obj['label'].lower().split()) & {'person','people','human','man','woman','child'})
            or obj.get('motion') in ('moving','dynamic'))


def masks(root, manifest, frame):
    cal = frame['calibration']
    excluded = np.zeros((cal['height'],cal['width']),bool)
    tracks = {}
    for obj in manifest['objects']:
        entry = next((e for e in obj['frames'] if e['frame_index']==frame['index']),None)
        if entry and excluded_actor(obj) and not entry.get('mask'):
            raise ValueError(f"Missing SAM exclusion mask for {obj['id']} in frame {frame['index']}")
        if not entry or not entry.get('mask'):
            continue
        if (entry.get('source_frame_index',source_index(frame))!=source_index(frame) or
                ('source_pts_seconds' in entry and not np.isclose(entry['source_pts_seconds'],
                frame.get('source_pts_seconds',np.inf),atol=1e-5,rtol=0))):
            raise ValueError('SAM mask and source frame identities differ')
        mask = np.asarray(Image.open(bundle_file(root,entry['mask'])).convert('L'))>0
        if mask.shape!=excluded.shape:
            raise ValueError('SAM mask and camera grid differ')
        if excluded_actor(obj):
            excluded |= mask
        elif furniture(obj['label']):
            tracks[obj['id']] = (obj['label'],mask)
    return excluded,tracks


def observation(root, manifest, frame, excluded):
    cal = frame['calibration']
    depth = np.zeros(excluded.shape)
    high = np.zeros_like(excluded)
    if frame.get('evidence_maps'):
        maps = json.loads(bundle_file(root,frame['evidence_maps']).read_text())
        if maps.get('depth'):
            depth = np.asarray(Image.open(bundle_file(root,maps['depth'])))*maps['depth_metres_per_code']
            valid = np.asarray(Image.open(bundle_file(root,maps['valid'])))>0
            if depth.shape != excluded.shape or valid.shape != excluded.shape:
                raise ValueError('Depth and camera grids differ')
            depth[~valid] = 0
        tier = frame_depth_support(frame,lambda name:bundle_file(root,name))
        if tier and tier['mask'] is not None:
            high = tier['mask']
    if not np.any(depth):
        # Older bundles retain unranked PLY observations. Keep the nearest return on each ray.
        paths = [frame.get('residual')] + [e.get('path') for obj in manifest['objects'] if not excluded_actor(obj)
                for e in obj['frames'] if e['frame_index']==frame['index']]
        e = np.asarray(cal['world_to_camera'])
        depth.fill(np.inf)
        for path in filter(None,paths):
            p = transform(read_ply(bundle_file(root,path))['xyz'],e)
            p = p[np.isfinite(p).all(1) & (p[:,2]>0)]
            uv = np.rint(p[:,:2]/p[:,2,None]*[cal['fx'],cal['fy']]+[cal['cx'],cal['cy']]).astype(int)
            keep = ((uv>=0)&(uv<[cal['width'],cal['height']])).all(1)
            x,y = uv[keep].T
            np.minimum.at(depth,(y,x),p[keep,2])
        depth[~np.isfinite(depth)] = 0
    k = [[cal['fx'],0,cal['cx']],[0,cal['fy'],cal['cy']],[0,0,1]]
    world = unproject(depth,k,cal['world_to_camera'])
    y,x = np.nonzero((depth>0)&~excluded)
    # Bounded repeatable sample on the native grid, shared by rendering and distances.
    rng = np.random.default_rng(29)
    keep = np.sort(rng.choice(len(x),min(65000,len(x)),replace=False))
    y,x = y[keep],x[keep]
    return dict(depth=depth,excluded=excluded,xyz=world[y,x],xy=np.c_[x,y],high=high[y,x])


def measurements(counts):
    def ratio(n,d):
        return counts[n]/counts[d] if counts[d] else None
    return dict(**counts,cloud_explained=ratio('explained','ranked'),
                model_unsupported=ratio('unsupported_area','visible_area'))


def section_polygons(tris, interval):
    """Clip each triangle against both parallel slab boundaries before projecting to XY."""
    lo,hi = interval
    selected = tris[(tris[:,:,2].max(1)>=lo)&(tris[:,:,2].min(1)<=hi)]
    for tri in selected:
        p = tri
        for h,sign in ((lo,1),(hi,-1)):
            if not len(p):
                break
            poly = []
            for a,b in zip(p,np.roll(p,-1,axis=0)):
                inside,out = sign*(a[2]-h)>=0,sign*(b[2]-h)>=0
                if inside:
                    poly.append(a)
                if inside!=out:
                    poly.append(a+(b-a)*((h-a[2])/(b[2]-a[2])))
            p = np.asarray(poly)
        if len(p)>=3:
            yield p[:,:2]


def top_view(folder, layout, cloud, tris, owners, labels, targets, interval):
    m = layout['scene_to_ground']
    tris = transform(tris,m)
    pts = transform(cloud,m)
    pts = pts[(pts[:,2]>=interval[0]) & (pts[:,2]<=interval[1]),:2]
    outlines = np.concatenate([f['outline'] for f in layout['fits']])
    candidates = [o for o in labels if o['tagged'] and not o['person']]
    selected = {o['index'] for o in candidates if o['name'] in targets or o['label'] in targets or o['asset_id'] in targets}
    if not targets and layout.get('asset_classes'):
        classes = set().union(*(furniture(label) for label in layout['asset_classes']))
        targets = [o['name'] for o in candidates if classes & furniture(o['label'])]
        selected = {o['index'] for o in candidates if o['name'] in targets}
    if targets and not selected:
        raise ValueError('No matching asset label/name for the measured footprint')
    polygons = [(o,list(section_polygons(tris[owners==o['index']],interval))) for o in candidates]
    # Frame the observed layout and the compared objects; room shell extremes can dwarf furniture.
    outside = [(o,tris[owners==o['index'],:,:2]) for o,polys in polygons
               if not polys and o['index'] in selected]
    region = [outlines,pts] + [t.reshape(-1,2) for _,t in outside if len(t)] + [p for o,polys in polygons if o['index'] in selected for p in polys]
    im,px = plan_canvas(np.concatenate(region))
    draw = ImageDraw.Draw(im)
    draw.point(list(map(tuple,px(pts))),fill='#83d2f7')
    for _,faces in outside:
        ghost = Image.new('L',im.size)
        ghost_draw = ImageDraw.Draw(ghost)
        for tri in faces:
            ghost_draw.polygon(list(map(tuple,px(tri))),fill=255)
        edge = (np.asarray(ghost)>0) & (np.asarray(ghost.filter(ImageFilter.MinFilter(3)))==0)
        yy,xx = np.indices(edge.shape)
        im.paste('#ffab63',mask=Image.fromarray(edge & ((xx+yy)//5%2==0)))
    target = Image.new('L',im.size)
    straight_sections = []
    for o,polys in polygons:
        mask = Image.new('L',im.size)
        painter = ImageDraw.Draw(mask)
        for p in polys:
            painter.polygon(list(map(tuple,px(p))),fill=255)
        inside = np.asarray(mask)>0
        edge = inside & (np.asarray(mask.filter(ImageFilter.MinFilter(3)))==0)
        is_target = o['index'] in selected
        if is_target or (not targets and furniture(o['label'])):
            target.paste(255,mask=mask)
            if inside.any():
                # An oriented, filled rectangle remains rectangular when it is rotated in the floor plane.
                y,x = np.nonzero(edge)
                border = np.column_stack((x,y))
                rectangle_area = min(np.prod(np.ptp(border @ [[np.cos(t),-np.sin(t)],[np.sin(t),np.cos(t)]],
                                                   axis=0)+1) for t in np.radians(np.arange(0,90,2)))
                straight_sections.append(inside.sum()/rectangle_area > .90)
        im.paste('#ffa640' if is_target else '#b3ada6',mask=Image.fromarray(edge))
    issues = []
    for f in layout['fits']:
        path = list(map(tuple,px(f['outline'])))
        draw.line(path, fill='#57e9bc',width=2)
        # Directed visible-fit coverage, with a tolerance tied to section width and length.
        # Never penalize a hidden continuation of the model footprint.
        model = np.array(target)
        if targets or np.any(model):
            coords = np.vstack([np.linspace(a,b,1+max(1,int(np.linalg.norm(np.subtract(b,a)))))
                                for a,b in zip(path,path[1:])])
            tolerance = max(f['width']*.55,f['length']*.035)
            radius = max(2,int(np.linalg.norm(px([tolerance,0])-px([0,0]))))
            y,x = np.nonzero(model)
            def supported(a,b):
                x0,y0 = max(0,int(a)-radius),max(0,int(b)-radius)
                tile = model[y0:int(b)+radius+2,x0:int(a)+radius+2]
                yy,xx = np.nonzero(tile)
                return np.any((xx+x0-a)**2+(yy+y0-b)**2 <= radius**2)
            miss = float(np.mean([not supported(a,b) for a,b in coords]))
            center_offset = None
            if len(x) and f['kind'] in ('ring','rectangle') and len(selected)==1:
                size = max(np.ptp(px(f['outline']),axis=0))
                center_offset = float(np.linalg.norm(np.array([(x.min()+x.max())/2,(y.min()+y.max())/2])
                                                     -px(f['center']))/max(1,size))
            curved = False
            if f['kind'] in ('arc','ring') and selected and straight_sections and all(straight_sections):
                sweep = min(180,np.ptp(f['angle_range_deg']))
                curved = f['radius']*(1-np.cos(np.radians(sweep/2))) > max(f['width']*.6,tolerance)
            if miss>.40 or curved or (center_offset is not None and center_offset>.30):
                issues.append(dict(type='layout_mismatch',objects=targets or ['furniture'],kind=f['kind'],
                    unsupported_outline_fraction=float(miss),center_offset_fraction=center_offset,
                    curvature_mismatch=bool(curved),
                    text=f"Measured {f['kind']} footprint disagrees with the candidate section ({miss:.0%} of visible fit outside)."))
    draw.text((8,8),'Blue: observed slice   Mint: fit   Orange: selected model   Grey: other assets',fill='white')
    draw.text((8,24),f'Height {interval[0]:.4f} to {interval[1]:.4f}   Dashed: selected asset outside slab',fill='#ffbf96')
    im.save(folder/'top.png')
    return issues


def silhouette_issues(tracks, excluded, ids, stride, labels, bindings):
    issues = []
    for tid,(label,mask) in tracks.items():
        region = ~excluded[::stride,::stride]
        actual = mask[::stride,::stride] & region
        if actual.sum()<12:
            continue
        explicit = bindings.get(tid)
        matches = [o for o in labels if not o['person'] and o['tagged'] and
                   (explicit in (o['asset_id'],o['name'],o['label']) if explicit else
                    (tid==o['asset_id'] or o['asset_id'].endswith('-'+tid)))]
        if not matches and not explicit:
            matches = [o for o in labels if not o['person'] and furniture(label)&furniture(o['label'])]
        def score(o):
            model = (ids==o['index']) & region
            return int((actual&model).sum())/int((actual|model).sum())
        best = max(matches,key=score,default=None)
        iou = score(best) if best else 0.
        if iou < .30:
            issues.append(dict(type='layout_mismatch',track_id=tid,iou=iou,threshold=.30,
                objects=[best['label'] if best else label],text=f'Source SAM {label} ({tid}) visible IoU {iou:.2f}.'))
    return issues


def source_image(root, frame, video):
    """Put the actual decoded source pixels in the calibrated crop when the original is present."""
    with Image.open(bundle_file(root,frame['image'])) as image:
        native = image.convert('RGB')
    if video is None:
        return native,'native reconstruction source image'
    path,size,pts = video
    i = source_index(frame)
    if i>=len(pts) or not np.isclose(pts[i],frame['source_pts_seconds'],atol=1e-5,rtol=0):
        raise ValueError('Original decoder PTS disagrees with the reconstruction')
    with original_decoder(path,i,i+1) as decoder:
        try:
            data,_ = decoder.communicate(timeout=60)
        except subprocess.TimeoutExpired:
            decoder.kill()
            decoder.communicate()
            raise
        if decoder.returncode or len(data)!=size[0]*size[1]*3:
            raise ValueError(f'Could not decode original frame {i}')
    original = Image.frombytes('RGB',size,data)
    registration = match_pixels(original,native,frame['calibration'])
    if registration['status']!='matched':
        raise ValueError(f'Could not register original pixels at frame {i}')
    return original.crop(registration['source_rect_xyxy']).resize(native.size,Image.Resampling.LANCZOS),registration


def triptych(original, rendered, src, near, threshold, path, i):
    render = Image.fromarray(rendered).resize(original.size)
    overlay = np.asarray(render).copy()
    x,y = src['xy'].T
    overlay[y,x] = np.where(near[:,None],(28,198,89),(246,58,53))
    w,h = original.size
    sheet = Image.new('RGB',(w*3,h+25),'#1d2730')
    draw = ImageDraw.Draw(sheet)
    for col,(im,title) in enumerate([(original,f'Source {i}'),(render,'White model / source camera'),
            (Image.fromarray(overlay),f'Static cloud   green <= {threshold:.4g}   red > {threshold:.4g}')]):
        sheet.paste(im,(w*col,25))
        draw.text((w*col+8,6),title)
    sheet.save(path)


def candidate_file(ws):
    blend = ws.path('work/scene.blend')
    return blend if blend.is_file() else ws.path('work/scene.glb')


def overlay(ws, source_indices, layout_report=None, height_range=None, asset_labels=None, track_bindings=None,
            frame_at_origin=0, scene_to_blender=None, *, silhouettes_only=False, allow_unmeasured=False):
    root = ws.path('evidence/reconstruction')
    manifest = reconstruction_manifest(ws)
    frames = frames_for(manifest,source_indices,6)
    layout = json.loads(ws.path(layout_report).read_text()) if layout_report else None
    targets = asset_labels or []
    bindings = track_bindings or {}
    mapping = np.asarray(scene_to_blender if scene_to_blender is not None else NATIVE_TO_BLENDER,dtype=float)
    if mapping.shape!=(4,4) or not np.isfinite(mapping).all() or not np.allclose(mapping[3],[0,0,0,1]):
        raise ValueError('Expected an affine reconstruction-world to Blender-world matrix')
    np.linalg.inv(mapping)
    if not silhouettes_only and not layout and not allow_unmeasured:
        from spatial_harness.scene.scene_layout import measure_layout
        layout = measure_layout(ws,height_range=height_range,source_indices=source_indices)
        layout_report = layout['report']
    if layout:
        layout['asset_classes'] = [obj['label'] for obj in manifest['objects'] if obj['id'] in layout['track_ids']]
        if layout.get('source_manifest_sha256') and layout['source_manifest_sha256']!=sha256(root/'manifest.json'):
            raise ValueError('Layout measurement belongs to different source evidence')
        interval = height_range or layout['height_range']
        if interval is None:
            h = layout['aligned_height']
            pad = layout['floor']['tolerance']*2
            interval = [h-pad,h+pad]
        if len(interval)!=2 or not np.isfinite(interval).all() or interval[0]>=interval[1]:
            raise ValueError('Invalid section height interval')
        if not targets:
            ids = set(layout.get('track_ids',[]))
            targets = [bindings[t] for t in ids if t in bindings]
    folder = Path(tempfile.mkdtemp(dir=ws.path('work'),prefix='overlay-'))
    candidate = candidate_file(ws)
    if not candidate.is_file():
        raise ValueError('Save the candidate before checking layout')
    frame_rows, inputs, clouds = [],[],[]
    for f in frames:
        i = source_index(f)
        excluded,tracks = masks(root,manifest,f)
        inputs.append((excluded,tracks))
        if not silhouettes_only:
            src = observation(root,manifest,f,excluded)
            np.savez_compressed(folder/f'source-{i}.npz',**src)
            clouds.append(src['xyz'])
        time = None
        if manifest.get('source_kind')=='video' or f.get('source_pts_seconds') is not None:
            if f.get('source_frame_index') is None or f.get('source_pts_seconds') is None:
                raise ValueError('Missing original source index or PTS')
            origin = manifest.get('sampling',{}).get('timestamp_origin_seconds',0.)
            time = f['source_pts_seconds']-origin
        frame_rows.append(dict(source_index=i,calibration=f['calibration'],time=time))
    cloud = np.concatenate(clouds) if clouds else np.empty((0,3))
    if not len(cloud) and not silhouettes_only:
        raise ValueError('No visible static points in selected source frames')
    threshold = max(1e-7,.012*np.linalg.norm(np.ptp(np.quantile(cloud,[.02,.98],axis=0),axis=0))) if len(cloud) else 0.
    person_ids = [o['id'] for o in manifest['objects'] if excluded_actor(o)]
    plan = dict(frames=frame_rows,excluded_track_ids=person_ids,frame_at_origin=frame_at_origin,threshold=threshold,scene_to_blender=mapping.tolist(),
                silhouettes_only=silhouettes_only)
    blend_args = [str(candidate)] if candidate.suffix=='.blend' else []
    if not blend_args:
        plan['import_glb'] = str(candidate)
    (folder/'input.json').write_text(json.dumps(plan))
    worker = Path(__file__).resolve().parents[1] / 'blender' / 'scene_overlay_blender.py'
    with (folder/'blender.log').open('w') as log:
        proc = subprocess.run([*blender_command(os.getenv('BLENDER_BIN','blender')),'--disable-autoexec',*blend_args,
            '-t','2','--python-exit-code','1','-P',str(worker),'--',str(folder)],stdout=log,stderr=subprocess.STDOUT,timeout=300)
    if proc.returncode:
        raise ValueError(f'Blender overlay failed; see {folder.relative_to(ws.root)}/blender.log')
    video = None
    if (not silhouettes_only and manifest.get('source_kind')=='video' and manifest.get('source_video_sha256')
            and ws.path('evidence/videos').is_dir()):
        video = original_video(ws,manifest['source_video_sha256'])
    rows,issues,totals = [],[],{}
    def relative(path):
        return str(path.relative_to(ws.root))
    for k,(f,(excluded,tracks)) in enumerate(zip(frames,inputs)):
        i = source_index(f)
        labels = json.loads((folder/f'objects-{i}.json').read_text())
        with np.load(folder/f'candidate-{i}.npz',allow_pickle=False) as cand:
            frame_issues = silhouette_issues(tracks,excluded,cand['ids'],int(cand['stride']),labels,bindings)
            issues.extend(dict(issue,source_index=i) for issue in frame_issues)
            if silhouettes_only:
                continue
            with np.load(folder/f'source-{i}.npz',allow_pickle=False) as src:
                near, groups, high = cand['near'],cand['groups'],src['high']
                path = folder/f'frame-{i:06}.png'
                original,registration = source_image(root,f,video)
                triptych(original,cand['render'],src,near,threshold,path,i)
                inside = np.zeros(len(near),bool)
                if layout:
                    q = transform(src['xyz'],layout['scene_to_ground'])
                    inside = (q[:,2]>=interval[0]) & (q[:,2]<=interval[1])
                    b = layout.get('bounds')
                    if b:
                        inside &= ((q[:,:2]>=b[:2]) & (q[:,:2]<=b[2:])).all(1)
                region = {'points':int(inside.sum()),'near':int((near & inside).sum()),
                          'ranked':int((high & inside).sum()),'explained':int((high & near & inside).sum())}
                frame_counts = {}
                for obj in labels:
                    if obj['person']:
                        continue
                    mask = (groups==obj['index']) & high
                    stats = obj['surface']
                    weight = stats['area']/max(stats['samples'],1)
                    counts = dict(ranked=int(mask.sum()),explained=int((near&mask).sum()),
                                  visible_area=weight*stats['visible'],unsupported_area=weight*stats['unsupported'],
                                  **{key:stats[key] for key in ('samples','visible','unsupported','outside','occluded','unknown')})
                    name = obj['name']
                    frame_counts[name] = measurements(counts)
                    total = totals.setdefault(name,dict(label=obj['label'],counts=dict.fromkeys(counts,0)))
                    for key,value in counts.items():
                        total['counts'][key] += value
                if np.any((groups<0)&high):
                    missing = int(np.sum((groups<0)&high))
                    total = totals.setdefault('(no surface)',dict(label='(no surface)',counts=dict.fromkeys(
                        ('ranked','explained','visible_area','unsupported_area','samples','visible','unsupported',
                         'outside','occluded','unknown'),0)))
                    total['counts']['ranked'] += missing
                rows.append(dict(source_index=i,pts=f.get('source_pts_seconds'),triptych=relative(path),
                                 registration=registration,slice_region=region,excluded_pixels=int(excluded.sum()),objects=frame_counts))
            if k==0 and layout:
                issues.extend(top_view(folder,layout,cloud,cand['triangles'],cand['owners'],labels,targets,interval))
    sums = {}
    for obj in totals.values():
        for key,value in obj['counts'].items():
            sums[key] = sums.get(key,0)+value
    selected_region = {key:sum(row['slice_region'][key] for row in rows) for key in ('points','near','ranked','explained')}
    selected_region['cloud_explained'] = (selected_region['explained']/selected_region['ranked']
                                          if selected_region['ranked'] else None)
    result = dict(slice_region=selected_region,schema='pooh-layout-overlay-v1',candidate=relative(candidate),scene_sha256=sha256(candidate),
                  source_manifest_sha256=sha256(root/'manifest.json'),layout_report=layout_report,frames=rows,
                  scene_to_blender=mapping.tolist(),units='reconstruction units',distance_threshold=threshold,
                  sampling='Up to 65000 uniformly sampled valid, unmasked depth pixels per frame. '
                           'cloud_explained uses the frame-wide ranked tier within this sample. '
                           'model_unsupported weights visible surface observations by sampled triangle area. '
                           'Outside, occluded and unknown-depth samples are excluded from its denominator.',
                  threshold_rule='1.2% of pooled static source 2–98 percentile bounds diagonal',
                  top_view=relative(folder/'top.png') if layout and not silhouettes_only else None,
                  top_view_model_source_index=source_index(frames[0]),issues=issues,
                  objects={k:dict(label=v['label'],**measurements(v['counts'])) for k,v in totals.items()},
                  **(measurements(sums) if sums else {}),report=relative(folder/'overlay.json'))
    (folder/'overlay.json').write_text(json.dumps(result,ensure_ascii=False))
    return result
