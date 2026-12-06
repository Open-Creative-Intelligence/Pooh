"""Camera matching, instance-mask changes and checks for a frozen Three.js view."""
import math

import numpy as np
from PIL import Image, ImageChops, ImageDraw, ImageFilter

ANGLE_LIMIT = 5.0
POSITION_LIMIT = .02
FOV_LIMIT = 5.0
PRINCIPAL_POINT_LIMIT = .03
MASK_RADIUS = 4


def basis(quaternion):
    x, y, z, w = np.asarray(quaternion) / np.linalg.norm(quaternion)
    return np.array([[1-2*(y*y+z*z), 2*(x*y-z*w), 2*(x*z+y*w)],
                     [2*(x*y+z*w), 1-2*(x*x+z*z), 2*(y*z-x*w)],
                     [2*(x*z-y*w), 2*(y*z+x*w), 1-2*(x*x+y*y)]])


def degrees(dot):
    return math.degrees(math.acos(float(np.clip(dot, -1, 1))))


def field(scale):
    return math.degrees(2 * math.atan2(1, abs(scale)))


def match_camera(camera, sources, scale):
    current = basis(camera['quaternion'])
    p = camera['projection_matrix']
    candidates = []
    for s in sources:
        mat = np.array(s['pose'])
        r = mat[:3, :3]
        angle = degrees((np.trace(current.T @ r)-1)/2)
        direction = degrees(current[:, 2] @ r[:, 2])
        offset = np.array(camera['position']) - mat[:3, 3]
        dist = float(np.linalg.norm(offset)) / max(scale, 1e-6)
        fov = max(abs(field(p[0]) - field(2*s['fx']/s['width'])),
                  abs(field(p[5]) - field(2*s['fy']/s['height'])))
        principal = max(abs((1-p[8])/2 - s['cx']/s['width']), abs((1+p[9])/2 - s['cy']/s['height']))
        ratios = [angle/ANGLE_LIMIT, dist/POSITION_LIMIT, fov/FOV_LIMIT, principal/PRINCIPAL_POINT_LIMIT]
        forward = r.T @ -current[:, 2]
        delta = dict(rotation_deg=round(angle, 2), direction_deg=round(direction, 2),
                     yaw_right_deg=round(math.degrees(math.atan2(forward[0], -forward[2])), 2),
                     height_change=round(float(offset[1]), 3), position_percent=round(100*dist, 2),
                     fov_delta_deg=round(fov, 2), principal_delta_percent=round(100*principal, 2))
        candidates.append((max(ratios) >= 1, sum(x*x for x in ratios), abs(camera['time_seconds']-s.get('clip_time',0)), direction, s, delta))
    if not candidates:
        return dict(auto_mode='new_view', closest=None, setting=None, delta=None)
    far, _, _, _, closest, delta = min(candidates, key=lambda row: row[:3])
    setting = min(candidates, key=lambda row:(row[3], row[1], row[2]))[4]
    return dict(auto_mode='new_view' if far else 'edit_original', closest=closest['source'], setting=setting['source'], delta=delta)


def read_ids(path):
    rgb = np.asarray(Image.open(path).convert('RGB'), dtype=np.int32)
    return rgb[:,:,0]*65536 + rgb[:,:,1]*256 + rgb[:,:,2]


def index_records(rows, ids):
    out = {}
    for row in rows:
        n = row['id']
        if type(n) is not int or not 1 <= n <= 0xffffff or n in out or not isinstance(row.get('asset_label'),str):
            raise ValueError('无效物体 ID 或标签')
        for key in ('center','min','max'):
            a = np.asarray(row.get(key),dtype=float)
            if a.shape != (3,) or not np.isfinite(a).all():
                raise ValueError('无效物体范围')
        out[n] = row
    if set(np.unique(ids)) - {0} - out.keys():
        raise ValueError('物体 ID 图与清单不匹配')
    return out


def change_masks(folder, original, before, after, old_ids, ids, camera, annotation_ids=None):
    union = Image.new('L', (ids.shape[1], ids.shape[0]))
    marked = original.convert('RGB').resize(union.size, Image.Resampling.LANCZOS)
    changes, labels = [], []
    kinds = {}
    offsets = {}
    for n in before.keys() | after.keys():
        a,b=before.get(n),after.get(n)
        if not a or not b:
            kinds[n]='added' if b else 'deleted'
            continue
        offsets[n]=np.asarray(b.get('anchor',b['center']))-a.get('anchor',a['center'])
        if np.linalg.norm(offsets[n])>1e-4:
            kinds[n]='moved'
        elif a.get('shape')!=b.get('shape'):
            kinds[n]='deformed'
    # Attributes catch rotations/deformation with an unchanged silhouette. The two ID
    # passes also catch changed geometry without metadata, excluding newly occluded
    # pixels of unchanged neighbours (including the background).
    residual=(old_ids!=ids) & ~np.isin(ids,list(kinds)) & ~np.isin(old_ids,list(kinds))
    for n in set(np.unique(ids[residual])) | set(np.unique(old_ids[residual])):
        if n:
            kinds[int(n)]='deformed'
    for n,kind in sorted(kinds.items()):
        a,b=before.get(n),after.get(n)
        delta=offsets.get(n)
        region = Image.fromarray(((old_ids == n) | (ids == n)).astype('uint8')*255)
        area = region.filter(ImageFilter.MaxFilter(2*MASK_RADIUS+1)) if region.getbbox() else region
        num = len(changes)+1
        row = dict(number=num, kind=kind, asset_label=(b or a)['asset_label'], visible=bool(area.getbbox()))
        if kind == 'moved':
            local = basis(camera['quaternion']).T @ delta
            row.update(distance=round(float(np.linalg.norm(delta)),3),
                       direction=(('right','left'),('up','down'),('toward camera','away from camera'))[
                           int(np.argmax(abs(local)))][int(local[np.argmax(abs(local))]<0)])
        changes.append(row)
        if area.getbbox():
            union = ImageChops.lighter(union, area)
        if annotation_ids is not None:
            region=Image.fromarray(((annotation_ids[0]==n)|(annotation_ids[1]==n)).astype('uint8')*255)
            area=region.filter(ImageFilter.MaxFilter(2*MASK_RADIUS+1)) if region.getbbox() else region
        if not area.getbbox():
            continue
        marked.paste('red',mask=ImageChops.subtract(area,area.filter(ImageFilter.MinFilter(5))))
        x,y,_,_ = area.getbbox()
        labels.append((min(marked.width-16,x), max(0,y-15),num))
    draw=ImageDraw.Draw(marked)
    for x,y,num in labels:
        draw.rectangle((x,y,x+16,y+14), fill='#b40000')
        draw.text((x+2,y),str(num),fill='white')
    marked.save(folder/'annotated.png')
    union.save(folder/'change-mask.png')
    return changes


def spatial_relations(row, rows):
    """Conservative AABB contact hypotheses. The 3D set has no physical contact sensors."""
    relations=list(row.get('relations',[]))
    low,high=np.array(row['min']),np.array(row['max'])
    tolerance=max(.001,.08*(high[1]-low[1]))
    for other in rows.values():
        if row is other:
            continue
        label=other['asset_label']
        lo,hi=np.array(other['min']),np.array(other['max'])
        overlap=np.minimum(high,hi)-np.maximum(low,lo)
        if any(word in label.lower() for word in ('台面','桌','table','counter','shelf','架')):
            if min(overlap[0],overlap[2])>0 and abs(low[1]-hi[1])<tolerance:
                relations.append('on '+label+' (inferred from contact)')
        elif '墙' in label or 'wall' in label.lower():
            if overlap[1]>0 and min(abs(overlap[0]),abs(overlap[2]))<tolerance and max(overlap[0],overlap[2])>0:
                relations.append('beside '+label+' (inferred from proximity)')
    return relations


def visible_scene(camera, rows, ids, delta, lighting=None):
    h,w = ids.shape
    rot = basis(camera['quaternion'])
    pos = np.array(camera['position'])
    forward = -rot[:,2]
    visible = []
    for n,r in rows.items():
        ys,xs = np.nonzero(ids == n)
        if not xs.size:
            continue
        box = np.round(100*np.array([xs.min()/w,ys.min()/h,(xs.max()+1)/w,(ys.max()+1)/h]),1).tolist()
        obj = dict(asset_label=r['asset_label'],id=n,bbox_percent=box,
                   horizontal=['left','center','right'][min(2,int(3*xs.mean()/w))],
                   vertical=['upper','middle','lower'][min(2,int(3*ys.mean()/h))],
                   coverage_percent=round(100*xs.size/(w*h),2), depth=round(float((r['center']-pos) @ forward),3),
                   occluded_by=[rows[i]['asset_label'] for i in r.get('occluded_by',[]) if i in rows],
                   relations=spatial_relations(r,rows), provenance='observed in 3D render')
        obj.update({k:r[k] for k in ('track','animal','prop','held_by') if k in r})
        if r.get('person') or r.get('animal'):
            facing = r.get('front')
            toward = pos - r['center']
            angle = degrees(np.dot(facing,toward)/max(1e-9,np.linalg.norm(toward)*np.linalg.norm(facing))) if facing else None
            obj.update(person=bool(r.get('person')),track=r.get('track'),pose_evidence=r.get('pose_evidence'),action=r.get('action') or 'unknown',
                       gaze=r.get('gaze') or 'unknown', facing='unknown' if angle is None else
                       'facing camera' if angle < 55 else 'back to camera' if angle > 125 else 'side-on')
        visible.append(obj)
    people = [r for r in visible if r.get('person')]
    focal = abs(camera['projection_matrix'][0])*18
    relative_height = framing = None
    if people:
        lead = max(people,key=lambda r:r['coverage_percent'])
        r=rows[lead['id']]
        relative_height=(pos[1]-r['min'][1])/max(1e-6,r['max'][1]-r['min'][1])
        # Project full body height before clipping; a close shot may show only a head.
        projected=(r['max'][1]-r['min'][1])*abs(camera['projection_matrix'][5])/(2*max(.001,lead['depth']))
        framing='wide' if projected < .75 else 'full' if projected < 1.15 else 'medium' if projected < 2.5 else 'close'
    return dict(camera=dict(equivalent_focal_mm=round(focal,1),pitch_deg=round(math.degrees(math.asin(float(np.clip(forward[1],-1,1)))),1),
                            height_body_ratio=None if relative_height is None else round(relative_height,2),
                            framing=framing or 'unknown',relative_to_source=delta),
                visible=sorted(visible,key=lambda r:r['depth']),lighting_observation=lighting,
                observed='Source photographs show appearance. Positions and visibility are observed in the staged render.',
                inferred='Appearance behind occluders and outside the photographed views is inferred.')


def check_image(folder, task, result):
    resample=Image.Resampling.BILINEAR
    with Image.open(folder/'render.png') as guide:
        size=guide.size
        k=min(1,384/max(size))
        size=tuple(max(1,round(d*k)) for d in size)
        guide=guide.convert('L').resize(size,resample)
    with Image.open(result) as image:
        image=image.convert('RGB').resize(size,resample)
    if task['mode']=='edit_original':
        with Image.open(folder/task['references'][0]['path']) as source:
            delta=np.abs(np.array(source.convert('RGB').resize(size,resample),float)-np.asarray(image)).mean(axis=2)/255
        with Image.open(folder/'change-mask.png') as m:
            inside=np.asarray(m.resize(size,Image.Resampling.NEAREST))>0
        outside=round(1-float(delta[~inside].mean()),4) if (~inside).any() else None
        return dict(outside_similarity=outside,inside_mean_change=round(float(delta[inside].mean()),4) if inside.any() else None,
                    warning='未改动区域变化较大' if outside is not None and outside<.90 else None)
    def edges(im):
        a=np.asarray(im.filter(ImageFilter.GaussianBlur(1)),float)
        gy,gx=np.gradient(a)
        mag=np.hypot(gx,gy)
        return Image.fromarray((mag>max(8,np.percentile(mag,85))).astype('uint8')*255)
    a,b=edges(guide),edges(image.convert('L'))
    def overlap(edge, other):
        mask=np.asarray(edge)>0
        return float((np.asarray(other.filter(ImageFilter.MaxFilter(7)))[mask]>0).mean()) if mask.any() else None
    precision,recall=overlap(b,a),overlap(a,b)
    return dict(edge_alignment=None if None in (precision,recall) else round(2*precision*recall/max(1e-9,precision+recall),4),
                guide_edge_recall=recall, result_edge_precision=precision)

