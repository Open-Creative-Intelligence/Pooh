"""Deterministic coarse layout guides, preserving the frozen camera pixel grid."""
import math
import numpy as np
from PIL import Image, ImageDraw, ImageFilter
from spatial_harness.scene.view_image_scene import basis

STRENGTHS=('strict','moderate','loose')
MEANINGS={
 'strict':{'zh':'严格：推荐，站位和大小最准。','en':'Strict: retain exact silhouettes and alignment; source references still supply appearance details.'},
 'moderate':{'zh':'适中：白模头手很差时用。','en':'Moderate: preserve camera, placement and occlusion; simplify heads and hands; recover face, expression and fabric detail from sources.'},
 'loose':{'zh':'宽松：允许重新构图，探索用。','en':'Loose: use coarse IDs, depth and skeleton for overall layout, without a white-model detail image.'}}


def pixels(points,camera):
    p=np.asarray(points,float)
    if p.ndim!=2 or p.shape[1]!=3 or not np.isfinite(p).all():raise ValueError('细节区域坐标无效')
    local=(p-camera['position'])@basis(camera['quaternion'])
    clip=np.c_[local,np.ones(len(p))]@np.asarray(camera['projection_matrix']).reshape(4,4)
    good=clip[:,3]>1e-8
    xy=(clip[:,:2]/np.maximum(clip[:,3:4],1e-8)*[.5,-.5]+.5)*[camera['width'],camera['height']]
    return xy,good,-local[:,2]


def regions(row,camera,mask):
    """Project explicit mesh/bone boxes; only an unrigged head uses a labelled estimate."""
    result=[];h,w=mask.shape
    for part in row.get('detail_regions',[])[:24]:
        if part.get('kind') not in ('head','hand'):continue
        lo=np.asarray(part.get('min'),float);hi=np.asarray(part.get('max'),float)
        if lo.shape!=(3,) or hi.shape!=(3,) or not np.isfinite([lo,hi]).all() or np.any(hi<lo):raise ValueError('细节区域范围无效')
        points=np.array([[x,y,z] for x in [lo[0],hi[0]] for y in [lo[1],hi[1]] for z in [lo[2],hi[2]]])
        xy,good,z=pixels(points,camera)
        if not good.all():continue
        a=xy.min(0);b=xy.max(0)
        if part.get('screen_box') is not None:
            box=np.asarray(part['screen_box'],float)
            if box.shape!=(4,) or not np.isfinite(box).all() or np.any(box[2:]<box[:2]):raise ValueError('细节投影范围无效')
            a=box[:2].copy();b=box[2:].copy()
        pad=np.maximum((b-a)*.12,2);a-=pad;b+=pad
        box=[max(0,int(a[0])),max(0,int(a[1])),min(w,math.ceil(b[0])),min(h,math.ceil(b[1]))]
        x,y,r,t=box
        if r<=x or t<=y or not mask[y:t,x:r].any():continue
        result.append(dict(kind=part['kind'],box=box,z=float(z.mean()),basis='projected mesh or bone bounds'))
    if not any(r['kind']=='head' for r in result) and mask.any():
        yy,xx=np.where(mask);x,r=int(xx.min()),int(xx.max())+1;y,b=int(yy.min()),int(yy.max())+1
        result.append(dict(kind='head',box=[x,y,r,max(y+1,round(y+.3*(b-y)))],z=None,basis='estimated upper subject region; no head landmarks'))
    return result


def simplify(folder,camera,scene,rows,ids,strength,encoding=None):
    """Keep raw render/IDs/depth intact; produce separately named transport guides."""
    if strength=='strict':return dict(regions=[],limitations=[])
    with Image.open(folder/'render.png') as im:rgb=np.array(im.convert('RGB').filter(ImageFilter.GaussianBlur(1.3)))
    coarse=ids.copy();details=[];limits=[];shape=ids.shape
    from .view_image_controls import decode_depth
    depth=decode_depth(folder/'depth.png',encoding) if encoding else None
    # Occluding neighbours retain their pixels. Only the same subject or empty background is replaced.
    for obj in scene['visible']:
        if not (obj.get('person') or obj.get('animal')):continue
        mask=ids==obj['id'];row=rows.get(obj['id'],{})
        for region in regions(row,camera,mask):
            x,y,r,b=region['box'];part=mask[y:b,x:r]
            if region['basis'].startswith('estimated'):limits.append(obj['asset_label']+': '+region['basis'])
            outline=Image.new('L',(r-x,b-y));draw=ImageDraw.Draw(outline)
            box=(max(0,round((r-x)*.1)),max(0,round((b-y)*.1)),max(1,round((r-x)*.9)-1),max(1,round((b-y)*.9)-1))
            if box[2]<box[0] or box[3]<box[1]:continue
            if region['kind']=='head':draw.ellipse(box,fill=255)
            else:draw.rounded_rectangle(box,radius=max(1,min(r-x,b-y)//4),fill=255)
            fill=np.asarray(outline)>0
            # Stay within the object's visible footprint: never paint over a foreground occluder.
            allowed=part|(ids[y:b,x:r]==0)
            if depth is not None and region['z'] is not None:allowed |= depth[y:b,x:r]>region['z']*1.02
            fill &= allowed
            patch=rgb[y:b,x:r];neighbour=rgb[max(0,y-4):min(shape[0],b+4),max(0,x-4):min(shape[1],r+4)]
            near_ids=ids[max(0,y-4):min(shape[0],b+4),max(0,x-4):min(shape[1],r+4)]
            background=neighbour[near_ids!=obj['id']]
            tone=np.median(background,axis=0).astype('uint8') if len(background) else np.array([110,110,110],dtype='uint8')
            patch[part]=tone;patch[fill]=[190,190,190]
            dest=coarse[y:b,x:r];dest[part]=0;dest[fill]=obj['id']
            details.append(dict(region,object_id=obj['id'],person=obj['asset_label']))
    Image.fromarray(rgb).save(folder/'render-layout.png')
    # Smooth silhouette microgeometry without moving the camera or resampling the grid.
    colour=np.full((*shape,3),128,np.uint8)
    for obj in scene['visible']:
        if not obj.get('colour_rgb'):continue
        mask=Image.fromarray((coarse==obj['id']).astype('uint8')*255).filter(ImageFilter.GaussianBlur(2 if strength=='moderate' else 4))
        support=np.asarray(mask)>127
        colour[support]=obj['colour_rgb']
    Image.fromarray(colour).save(folder/'colour-ids-layout.png')
    with Image.open(folder/'depth.png') as im:im.convert('L').filter(ImageFilter.GaussianBlur(4 if strength=='moderate' else 9)).save(folder/'depth-layout.png')
    return dict(regions=details,limitations=limits)


def allocate(refs,controls,mode,maximum=10,*,keyframe=False):
    """One priority budget across logical controls and references; stable within each role."""
    rank={'design-card':1,'established-look':0,'base':-2,'alignment-mask':-1,'render':0,'colour-ids':1,'identity':2,'expression':3,'source-colour':1,'prop':5,'setting':5,'lighting':5,'appearance':5,'depth':6,'skeleton':7,'style':8,'consistency':9}
    if keyframe:rank.update(render=-5,**{'colour-ids':-4,'depth':-3,'skeleton':-2,'style':-1})
    extra=2 if mode=='edit_original' else 0
    choices=[('control',i,dict(purpose=k,name=k)) for i,k in enumerate(controls)]+[('ref',i,r) for i,r in enumerate(refs)]
    ranked=sorted(choices,key=lambda c:(rank.get(c[2]['purpose'],10),not c[2].get('manual',False),c[1]))
    kept={(kind,i) for kind,i,_ in ranked[:maximum-extra]}
    dropped=[dict(name=r.get('name'),purpose=r['purpose'],person=r.get('person'),reason=f'Input limit {maximum}: lower role priority than retained layout, identity and current-time expression evidence') for kind,i,r in choices if (kind,i) not in kept]
    return [r for i,r in enumerate(refs) if ('ref',i) in kept],[k for i,k in enumerate(controls) if ('control',i) in kept],dropped
