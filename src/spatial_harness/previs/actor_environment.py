"""Generate the persistent source-camera evidence pack for a saved workbench candidate."""
import json
import os
from pathlib import Path
import subprocess
import tempfile

from PIL import Image, ImageDraw, ImageFont, ImageOps

from spatial_harness.blender.blender_runtime import blender_command
from spatial_harness.paths import skill_root
from spatial_harness.reconstruction.frame_timeline import sha256
from spatial_harness.reconstruction.source_frame_alignment import original_decoder, original_video


def carriers(path):
    from spatial_harness.scene.scene_sanity import glb_document
    with path.open('rb') as stream:
        doc = glb_document(stream)
    nodes = doc.get('nodes', [])
    def meshes(index):
        node = nodes[index]
        return 'mesh' in node or any(meshes(child) for child in node.get('children', []))
    stack = list(doc['scenes'][doc.get('scene',0)].get('nodes',[]))
    result = []
    while stack:
        index = stack.pop()
        node = nodes[index]
        stack.extend(node.get('children',[]))
        if node.get('extras',{}).get('pooh_actor') and meshes(index):
            result.append(node)
    return result


def original_frames(ws, indices):
    if not indices:
        return {}
    path = ws.path('evidence/reconstruction/manifest.json')
    if not path.is_file():
        return {}
    manifest=json.loads(path.read_bytes())
    digest=manifest.get('source_video_sha256')
    if not digest:
        return {}
    try:
        video,size,pts=original_video(ws,digest)
    except (ValueError,OSError,subprocess.SubprocessError):
        return {}
    result={}
    valid=sorted(i for i in indices if 0<=i<len(pts))
    if valid:
        proc=original_decoder(video,valid[0],valid[-1]+1)
        try:
            for i in range(valid[0],valid[-1]+1):
                data=proc.stdout.read(size[0]*size[1]*3)
                if len(data)!=size[0]*size[1]*3:
                    break
                if i in indices:
                    im=Image.frombytes('RGB',size,data)
                    im.thumbnail((700,480))
                    result[i]=im
        finally:
            proc.stdout.close()
            proc.wait()
    return result


def below_pair(solid, section, destination):
    with Image.open(solid) as a, Image.open(section) as b:
        w,h=a.size
        pair=Image.new('RGB',(2*w,h+26),'#20242b')
        pair.paste(a,(0,26))
        pair.paste(b.resize((w,h)),(w,26))
        draw=ImageDraw.Draw(pair)
        draw.text((6,6),'Below-floor camera / solid scene',fill='white')
        draw.text((w+6,6),'Same camera / yellow = support, red = below surface',fill='white')
        pair.save(destination)


def evidence(ws, folder, doc):
    images=doc['images']
    if images.get('contact_section'):
        below_pair(folder/images['below_floor'],folder/images['contact_section'],folder/'below-floor-review.png')
        images['below_floor']='below-floor-review.png'
    photos=original_frames(ws,{r['source_index'] for r in doc['issues'] if r['source_index'] is not None})
    try:
        font=ImageFont.truetype('DejaVuSans.ttf',14)
    except OSError:
        font=ImageFont.load_default()
    thumbs=[]
    for i,row in enumerate(doc['issues'],1):
        source=photos.get(row['source_index'])
        name=images.get(str(row['worst_frame']))
        model=Image.open(folder/name).convert('RGB') if name else None
        w,h=560,320
        sheet=Image.new('RGB',(w*2,h+54),'#20242b')
        draw=ImageDraw.Draw(sheet)
        for j,(im,title) in enumerate(((source,'Original'),(model,'Source camera / editable scene'))):
            draw.text((j*w+5,2),title if im else title+' unavailable',font=font,fill='white')
            if im is None:
                continue
            tile=ImageOps.contain(im,(w,h))
            ox=j*w+(w-tile.width)//2
            oy=20+(h-tile.height)//2
            sheet.paste(tile,(ox,oy))
            boxes=[row.get('source_box')] if j==0 else [row.get('object_box'),row.get('part_box')]
            if j==0 and row.get('part_box') and row.get('source_box'):
                part=row['part_box']
                l,t,r,b=row['source_box']
                if l <= (part[0]+part[2])/2 <= r and t <= (part[1]+part[3])/2 <= b:
                    boxes.append(part)
                    draw.text((ox+4,oy+4),'small box = model projection',fill='white',font=font,
                              stroke_width=1,stroke_fill='black')
            contact = row.get('object_contact')
            if j and contact and all(0<=v<=1 for v in contact):
                x,y = ox+contact[0]*tile.width,oy+contact[1]*tile.height
                draw.ellipse((x-6,y-6,x+6,y+6),outline='#ff3333',width=2)
            for box in boxes:
                if box and box[0]<1 and box[2]>0 and box[1]<1 and box[3]>0:
                    draw.rectangle((ox+max(0,box[0])*(tile.width-1),oy+max(0,box[1])*(tile.height-1),
                                    ox+min(1,box[2])*(tile.width-1),oy+min(1,box[3])*(tile.height-1)),
                                   outline='#ff3333',width=3)
        ratio=row['severity_ratio']
        amount=f"{ratio:.2f} actor heights" if ratio is not None else 'no support hit'
        caption=f"{i}. {row['type']}  |  {row['part']}  |  frames {row['start_frame']}-{row['end_frame']}  |  worst {row['worst_frame']}  |  {amount}"
        draw.text((6,h+25),caption,font=font,fill='white')
        file=folder/f'issue-{i:03d}.jpg'
        sheet.save(file,quality=90)
        row.update(id=f'issue-{i:03d}',image=str(file.relative_to(ws.root)),
                   original_status='matched' if source else 'unavailable',camera_status='rendered' if model else 'unavailable')
        if len(thumbs)<12:
            thumbs.append(sheet.resize((560,187),Image.Resampling.LANCZOS))
    if thumbs:
        cols=min(2,len(thumbs))
        overview=Image.new('RGB',(560*cols,187*((len(thumbs)+cols-1)//cols)),'#20242b')
        for i,thumb in enumerate(thumbs):
            overview.paste(thumb,(560*(i%cols),187*(i//cols)))
    else:
        overview=Image.new('RGB',(640,80),'#20242b')
        ImageDraw.Draw(overview).text((12,22),'0 persistent issues. See JSON for unknown and airborne frames.',font=font,fill='white')
    overview.save(folder/'overview.jpg',quality=90)
    doc['overview']=str((folder/'overview.jpg').relative_to(ws.root))
    doc['images']={k:str((folder/v).relative_to(ws.root)) for k,v in images.items()}


def check(ws, *, explanations=None, comparison_frame=None):
    import fcntl
    checks=ws.path('work/checks')
    checks.mkdir(parents=True,exist_ok=True)
    with (checks/'.actor-environment.lock').open('a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX)
        return _check(ws,checks,explanations,comparison_frame)


def _check(ws,checks,explanations,comparison_frame):
    report=checks/'actor-environment.json'
    blend,glb=ws.path('work/scene.blend'),ws.path('work/scene.glb')
    candidate=blend if blend.is_file() else glb
    if not candidate.is_file():
        raise ValueError('Save the candidate before checking the actors')
    routes=sorted(ws.path('work/motion-observations').glob('routes-*.json'))
    manifest=ws.path('evidence/reconstruction/manifest.json')
    stamp={'manifest':sha256(manifest) if manifest.is_file() else None,'scene':sha256(candidate), 'export':sha256(glb) if glb.is_file() else None,
           'routes':[sha256(p) for p in routes],'comparison_frame':comparison_frame,
           'checker':[sha256(p) for p in (Path(__file__),(Path(__file__).resolve().parents[1] / 'blender' / 'actor_environment_blender.py'),
                      Path(__file__).with_name('actor_environment_report.py'),skill_root()/'scripts/previs_settle.py',
                      skill_root()/'scripts/previs_support.py',skill_root()/'scripts/previs_intersections.py')]}
    previous=json.loads(report.read_bytes()) if report.is_file() else {}
    if previous.get('inputs')==stamp:
        doc=previous
    else:
        folder=Path(tempfile.mkdtemp(dir=checks,prefix='actor-environment-'))
        plan=dict(workspace=str(ws.root),out=str(folder),scripts=str(skill_root()/'scripts'),
                  comparison_frame=comparison_frame)
        args=[str(blend)] if blend.is_file() else []
        if not args:
            plan['import_glb']=str(glb)
        (folder/'plan.json').write_text(json.dumps(plan))
        command=[*blender_command(os.getenv('BLENDER_BIN','blender')),'--disable-autoexec',*args,
                 '-t','3','--python-exit-code','1','-P',str((Path(__file__).resolve().parents[1] / 'blender' / 'actor_environment_blender.py')),
                 '--',str(folder/'plan.json')]
        with (folder/'blender.log').open('w') as log:
            proc=subprocess.run(command,stdout=log,stderr=subprocess.STDOUT,timeout=1200)
        if proc.returncode:
            raise ValueError('Actor/environment Blender check failed, see '+str((folder/'blender.log').relative_to(ws.root)))
        doc=json.loads((folder/'measurements.json').read_bytes())
        evidence(ws,folder,doc)
        doc['inputs']=stamp
        doc['report']=str(report.relative_to(ws.root))
        doc['units']='reconstruction units; ratios use world-space standing height'
        doc['before_settle_count']=doc['before_count']
        doc['before_basis']='same scene evaluated with saved carrier offsets removed'
        last=previous.get('inputs',{})
        if (last.get('scene')!=stamp['scene'] and last.get('checker')==stamp['checker']
                and last.get('manifest')==stamp['manifest'] and 'after_count' in previous):
            doc['before_count']=previous['after_count']
            doc['before_basis']='previous candidate checked with the same rules and source'
        if sha256(candidate)!=stamp['scene'] or (glb.is_file() and sha256(glb)!=stamp['export']):
            raise ValueError('Candidate changed during the actor/environment check. Rerun the saved candidate.')
        receipts=doc['settle'].values()
        doc['settle_summary']={'corrected_actor_frames':sum(r['pooh_settle_frames'] or 0 for r in receipts),
                              'max_offset_units':max((r['pooh_settle_max_offset'] or 0 for r in receipts),default=0),
                              'max_offset_ratio':max((r['pooh_settle_max_offset_ratio'] or 0 for r in receipts),default=0)}
    if explanations:
        issues={r['id']:r for r in doc['issues']}
        for key,reason in explanations.items():
            if key not in issues or not isinstance(reason,str) or not reason.strip():
                raise ValueError('Supply an existing issue ID and the source-based reason')
            issues[key]['explanation']=reason
    if doc is not previous or explanations:
        with tempfile.NamedTemporaryFile(mode='w',dir=checks,delete=False) as f:
            json.dump(doc,f,ensure_ascii=False,allow_nan=False,indent=2)
        Path(f.name).replace(report)
    return doc

