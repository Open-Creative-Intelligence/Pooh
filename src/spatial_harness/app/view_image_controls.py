"""Aligned visual controls and visibility-based source coverage for frozen views.

All reprojection uses the registered model cameras and rendered camera-Z maps,
so no unregistered GPU/world coordinate systems or predicted metric units mix.
"""
import colorsys
import math

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

from spatial_harness.scene.view_image_scene import basis
from . import view_image_sources as sources

KINDS = ('render', 'source-colour', 'colour-ids', 'depth', 'skeleton')
DEFAULTS = ('render', 'source-colour', 'colour-ids')
PALETTE = [('red', (230, 45, 45)), ('blue', (40, 95, 235)), ('green', (30, 190, 80)),
           ('yellow', (245, 210, 35)), ('magenta', (220, 45, 200)), ('cyan', (25, 200, 210))]


def decode_depth(path, encoding):
    lo, hi = encoding.get('z_min'), encoding.get('z_max')
    if any(type(v) not in (int, float) or not math.isfinite(v) for v in (lo, hi)) or not 0 < lo <= hi < 1e12:
        raise ValueError('深度编码无效')
    with Image.open(path) as image:
        code = np.asarray(image.convert('L'), float)
    return np.where(code > 0, lo * np.exp(np.log(hi / lo) * (1 - code / 255)), 0)


def world_points(camera, z):
    h, w = z.shape
    y, x = np.indices((h, w))
    ndc = np.stack([2*(x+.5)/w-1, 1-2*(y+.5)/h, np.ones((h,w)), np.ones((h,w))], -1)
    inv = np.linalg.inv(np.asarray(camera['projection_matrix']).reshape(4,4).T)
    rays = ndc @ inv.T
    rays = rays[...,:3] / rays[...,3:4]
    points = rays * (-z / rays[...,2])[...,None]
    return points @ basis(camera['quaternion']).T + camera['position']


def project(points, camera):
    pose = np.asarray(camera['pose'], float)
    local = (points - pose[:3,3]) @ pose[:3,:3]
    z = -local[...,2]
    den = np.maximum(z, 1e-9)
    u = camera['fx'] * local[...,0] / den + camera.get('cx',camera['width']/2)
    v = camera.get('cy',camera['height']/2) - camera['fy'] * local[...,1] / den
    valid = (z > 0) & (u >= 0) & (u < camera['width']) & (v >= 0) & (v < camera['height'])
    return u, v, z, valid


def coverage(points, valid, camera, source_depth=None):
    u,v,z,inside = project(points,camera)
    good = inside & valid
    if source_depth is not None:
        h,w = source_depth.shape
        x = np.clip((u*w/camera['width']).astype(int),0,w-1)
        y = np.clip((v*h/camera['height']).astype(int),0,h-1)
        observed = source_depth[y,x]
        # Two quantised depth passes and small source-map pixels need tolerance.
        good &= (observed > 0) & (np.abs(z-observed) <= np.maximum(.025*observed,1e-5))
    return good, u, v


def greedy_cover(candidates, limit=3):
    selected=[]
    remaining=list(candidates)
    covered=None
    while remaining and len(selected)<limit:
        def score(row):
            fresh=row['coverage'] if covered is None else row['coverage'] & ~covered
            return int(fresh.sum()) * (1 + .03*math.log1p(row.get('sharpness',0)))
        best=max(remaining,key=score)
        if score(best)<=0:
            break
        selected.append(best)
        covered=best['coverage'].copy() if covered is None else covered | best['coverage']
        remaining=[r for r in remaining if r is not best]
    return selected


def colour_ids(folder, scene, ids):
    rgb=np.full((*ids.shape,3),128,dtype=np.uint8)
    cast=[]
    for obj in scene['visible']:
        i=len(cast)
        name,colour=PALETTE[i] if i<len(PALETTE) else ('colour '+str(i+1),tuple(round(v*255) for v in colorsys.hsv_to_rgb((i*.61803398875)%1,.8,.9)))
        rgb[ids==obj['id']]=colour
        obj.update(colour=name,colour_rgb=list(colour))
        cast.append(dict(id=obj['id'],name=obj['asset_label'],colour=name,rgb=list(colour)))
    Image.fromarray(rgb).save(folder/'colour-ids.png')
    return cast


def skeleton(folder, camera, rows, ids):
    image=Image.new('RGB',(camera['width'],camera['height']),'black')
    draw=ImageDraw.Draw(image)
    projection=np.asarray(camera['projection_matrix']).reshape(4,4).T
    rot=basis(camera['quaternion'])
    segments=0
    for row in rows.values():
        for a,b in row.get('skeleton',[])[:256]+([row['head_direction']] if row.get('head_direction') else []):
            p=np.asarray([a,b],float)
            if p.shape!=(2,3) or not np.isfinite(p).all():
                raise ValueError('骨架坐标无效')
            local=(p-camera['position'])@rot
            clip=np.c_[local,np.ones(2)]@projection.T
            if (clip[:,3]<=0).any():
                continue
            ndc=clip[:,:2]/clip[:,3:4]
            pixels=(ndc*[.5,-.5]+.5)*image.size
            # Draw only on this object's visible ID pixels; hidden joints stay hidden.
            layer=Image.new('RGB',image.size,'black');d=ImageDraw.Draw(layer)
            d.line([tuple(x) for x in pixels],fill='white',width=max(2,image.width//300))
            mask=Image.fromarray((ids==row['id']).astype('uint8')*255)
            from PIL import ImageChops
            image=ImageChops.lighter(image,Image.composite(layer,Image.new('RGB',image.size,'black'),mask));segments+=1
    image.save(folder/'skeleton.png')
    return segments


async def prepare(ws, folder, camera, scene, rows, ids, encoding, cameras, packets, png, bundle=None, manifest=None):
    z=decode_depth(folder/'depth.png',encoding)
    points=world_points(camera,z)
    valid=z>0
    candidates=[]
    unavailable=[]
    moving=np.isin(ids,[r['id'] for r in scene['visible'] if r.get('person') or r.get('animal') or r.get('held_by')])
    dynamic_tracks={r.get('track') for r in scene['visible'] if r.get('person') or r.get('animal') or r.get('held_by')}
    manifest=manifest or {}
    if not isinstance(packets,list) or len(packets)>24:
        raise ValueError('原片投影数据无效')
    for packet in packets:
        index=packet.get('camera_index')
        if type(index) is not int or not 0<=index<len(cameras):
            raise ValueError('原片投影机位无效')
        raw,size=png(packet.get('depth'))
        depth_path=folder/f'source-depth-{index}.png';depth_path.write_bytes(raw)
        source_depth=decode_depth(depth_path,packet.get('encoding',{}))
        source=cameras[index]
        good,u,v=coverage(points,valid & ~moving,source,source_depth)
        # The white-model silhouette is approximate. SAM masks additionally stop
        # original people being painted onto newly exposed walls or floor.
        timestamp=source['source'].get('time_seconds')
        frames=manifest.get('frames',[])
        frame=min(frames,key=lambda f:abs(f.get('time_seconds',0)-timestamp)) if frames and timestamp is not None else None
        sample_camera=source
        matched_frame=frame and abs(frame['time_seconds']-timestamp)<.025 and bundle
        if matched_frame:
            calibration=frame.get('calibration') or {}
            if all(k in calibration for k in ('fx','fy','width','height')):
                sample_camera=dict(source,**{k:calibration[k] for k in ('fx','fy','cx','cy','width','height') if k in calibration})
                u,v,_,inside=project(points,sample_camera)
                good &= inside
            for obj in manifest.get('objects',[]):
                label=str(obj.get('label','')).lower()
                if obj['id'] not in dynamic_tracks and not any(word in label for word in ('person','panda','cat','dog','bear','horse','bird')):
                    continue
                observed=next((o for o in obj['frames'] if o['frame_index']==frame['index']),{})
                if not observed.get('mask'):
                    continue
                path=sources.source_image(ws,str((bundle/observed['mask']).relative_to(ws.root)))
                with Image.open(path) as im:
                    mask=np.asarray(im.convert('L').filter(ImageFilter.MaxFilter(5)))>0
                x=np.clip((u*mask.shape[1]/sample_camera['width']).astype(int),0,mask.shape[1]-1)
                y=np.clip((v*mask.shape[0]/sample_camera['height']).astype(int),0,mask.shape[0]-1)
                good &= ~mask[y,x]
        out=folder/f'projection-source-{index}.png'
        try:
            await sources.materialize(ws,dict(source_path=str((bundle/frame['image']).relative_to(ws.root))) if matched_frame else source['source'],out)
        except (ValueError,TimeoutError) as exc:
            unavailable.append(dict(source=source['source'],reason=str(exc)))
            continue
        candidates.append(dict(camera=source,sample_camera=sample_camera,coverage=good,u=u,v=v,path=out,sharpness=sources.sharpness(out)))
    chosen=greedy_cover(candidates)
    rgba=np.zeros((*ids.shape,4),np.uint8)
    # Moving subjects need identity evidence, never static colour copied at a different time.
    settings=[]
    for row in chosen:
        good=row['coverage'] & ~moving & (rgba[...,3]==0)
        with Image.open(row['path']) as im:
            rgb=np.asarray(im.convert('RGB'))
        source=row['sample_camera']
        x=np.clip((row['u']*rgb.shape[1]/source['width']).astype(int),0,rgb.shape[1]-1)
        y=np.clip((row['v']*rgb.shape[0]/source['height']).astype(int),0,rgb.shape[0]-1)
        rgba[good,:3]=rgb[y[good],x[good]];rgba[good,3]=255
        settings.append(dict(row['camera']['source'],purpose='setting',reason='visible surface coverage with source-camera depth occlusion and sharpness',coverage_pixels=int(row['coverage'].sum())))
    Image.fromarray(rgba).save(folder/'source-colour.png')
    # Exact object boundaries, independent of image colour or source composition.
    edge=np.zeros(ids.shape,bool)
    edge[1:] |= ids[1:]!=ids[:-1];edge[:,1:] |= ids[:,1:]!=ids[:,:-1]
    Image.fromarray(edge.astype('uint8')*255).save(folder/'alignment-mask.png')
    cast=colour_ids(folder,scene,ids)
    segments=skeleton(folder,camera,rows,ids)
    return dict(settings=settings,cast=cast,unavailable_sources=unavailable,source_colour_pixels=int((rgba[...,3]>0).sum()),skeleton_segments=segments,
                limitations=[] if chosen else ['Source-colour projection unavailable: no registered source-depth observations; blank pixels are not observations.'])
