"""Pack logical references into the native tool's five-file attachment limit.

Keep original files and hashes in the plan. Panels have explicit roles and
coordinates; a sheet is a transport container, never an extra source observation.
"""
import hashlib
import math

from PIL import Image, ImageDraw, ImageFont, ImageOps

MAX_ATTACHMENTS = 5


def pack(folder, images):
    if len(images)<=MAX_ATTACHMENTS:
        return images
    singles=[];groups={'layout':[],'identity':[],'appearance':[]}
    for item in images:
        role=item['role']
        if role in ('render','source-colour','base'):
            singles.append(item)
        elif role in ('colour-ids','depth','skeleton','before','annotation','alignment-mask'):
            groups['layout'].append(item)
        elif role in ('identity','expression'):
            groups['identity'].append(item)
        else:
            groups['appearance'].append(item)
    # Edit-original has an additional base; combine all appearance references
    # into one sheet if needed, while retaining each panel's explicit role.
    if len(singles)+sum(bool(v) for v in groups.values())>MAX_ATTACHMENTS:
        groups['appearance']=groups['identity']+groups['appearance'];groups['identity']=[]
    result=list(singles)
    for kind,items in groups.items():
        if not items:continue
        if len(items)==1:
            result.append(items[0]);continue
        cols=min(3,len(items));rows=math.ceil(len(items)/cols)
        tile_w=640;tile_h=640
        canvas=Image.new('RGB',(cols*tile_w,rows*tile_h),'#202329');draw=ImageDraw.Draw(canvas)
        try:font=ImageFont.truetype('DejaVuSans.ttf',20)
        except OSError:font=ImageFont.load_default()
        panels=[]
        for i,item in enumerate(items):
            x=(i%cols)*tile_w;y=(i//cols)*tile_h;label=chr(65+i)
            with Image.open(folder/item['path']) as im:
                # Keep aspect and preserve blank projection pixels if ever grouped.
                fitted=ImageOps.contain(im.convert('RGB'),(tile_w-16,tile_h-64),Image.Resampling.LANCZOS)
                left=x+(tile_w-fitted.width)//2;top=y+54+(tile_h-64-fitted.height)//2
                canvas.paste(fitted,(left,top))
            draw.text((x+12,y+12),f"Panel {label} | {item['role']}",font=font,fill='white')
            panels.append(dict(item,panel=label,panel_bounds=[left,top,left+fitted.width,top+fitted.height]))
        path=f'{kind}-sheet.png';canvas.save(folder/path)
        purpose=('Layout sheet — each panel fixes layout only; do not reproduce its colours, lines or labels.' if kind=='layout' else
                 'Identity and expression sheet — each panel fixes the named subject’s appearance or current-time expression and hand detail, never placement.' if kind=='identity' else
                 'Appearance reference sheet — use each labelled panel only for its stated role below.')
        result.append(dict(path=path,role=kind+'-sheet',purpose=purpose,panels=panels,
            source='packed original references; see panel provenance',reason='native image tool accepts at most five attached image files',
            sha256=hashlib.sha256((folder/path).read_bytes()).hexdigest()))
    if len(result)>MAX_ATTACHMENTS:
        raise ValueError('输入图板仍超过图片工具的 5 张上限')
    return result


def locations(images):
    result={}
    for number,item in enumerate(images,1):
        result[item['path']]=(number,None)
        for panel in item.get('panels',[]):result[panel['path']]=(number,panel['panel'])
    return result
