"""Validated import contract; reconstruction files are untrusted evidence, never code."""
import hashlib
import io
import json
import math
from pathlib import PurePosixPath
import shutil
import tempfile
import zipfile
from .frame_timeline import MAX_TOTAL_FRAMES


def import_bundle(ws,raw):
    destination=ws.path('evidence/reconstruction')
    if destination.exists():raise ValueError('Import into a new project; existing reconstruction is immutable')
    try:
        z=zipfile.ZipFile(io.BytesIO(raw))
    except zipfile.BadZipFile:raise ValueError('Invalid reconstruction ZIP') from None
    with z:
        items=z.infolist();names=[i.filename for i in items]
        # Dense video: up to MAX_TOTAL_FRAMES frames, each with an image, maps, a residual cloud and per-object clouds and masks.
        if len(items)>20000 or len(set(names))!=len(names) or sum(i.file_size for i in items)>4_000_000_000:raise ValueError('Bundle exceeds limits or has duplicate entries')
        for i in items:
            p=PurePosixPath(i.filename)
            if str(p)!=i.filename or p.is_absolute() or '..' in p.parts or '\\' in i.filename or i.is_dir() or (i.external_attr>>16)&0o170000==0o120000:
                raise ValueError('Unsafe bundle path')
            if p.suffix not in {'.json','.ply','.jpg','.png'}:raise ValueError('Only geometry, images and JSON are accepted')
        if 'manifest.json' not in names or z.getinfo('manifest.json').file_size>16_000_000:raise ValueError('Manifest missing or too large')
        try:m=json.loads(z.read('manifest.json'))
        except (ValueError,UnicodeError):raise ValueError('Invalid manifest JSON') from None
        if not isinstance(m,dict) or m.get('schema')!='spatial-perception-v1' or not isinstance(m.get('research_only'),bool):raise ValueError('Expected research perception bundle v1')
        try:
            from spatial_harness.scene.correspondence import Calibration
            if not isinstance(m['coordinates'],str) or not isinstance(m['units'],str):raise ValueError('Invalid coordinate metadata')
            if not 1<=len(m['frames'])<=MAX_TOTAL_FRAMES or len(m['objects'])>256:raise ValueError('Invalid frame/object count')
            if len({f['index'] for f in m['frames']})!=len(m['frames']):raise ValueError('Duplicate frame index')
            if len({o['id'] for o in m['objects']})!=len(m['objects']):raise ValueError('Duplicate object ID')
            global_times={f['index']:f['time_seconds'] for f in m['frames']}
            times=[f['time_seconds'] for f in m['frames']]
            if any(b<=a for a,b in zip(times,times[1:])):raise ValueError('Frame times must increase')
            for frame in m['frames']:
                if not isinstance(frame['index'],int) or not isinstance(frame['image'],str) or not isinstance(frame['residual'],str):raise ValueError('Invalid frame metadata')
                if not math.isfinite(frame['time_seconds']) or frame['time_seconds']<0:raise ValueError('Invalid timestamp')
                Calibration.model_validate(frame['calibration'])
            for obj in m['objects']:
                if not isinstance(obj['id'],str) or not isinstance(obj['label'],str) or not obj['frames']:raise ValueError('Invalid object')
                if not any(f['frame_index']==obj['representative_frame'] for f in obj['frames']):raise ValueError('Missing representative frame')
                if len(obj['frames'])>MAX_TOTAL_FRAMES or len({f['frame_index'] for f in obj['frames']})!=len(obj['frames']):raise ValueError('Invalid object observations')
                for f in obj['frames']:
                    if f['frame_index'] not in global_times or f['time_seconds']!=global_times[f['frame_index']]:raise ValueError('Object timestamps do not match source frames')
                    if not isinstance(f['path'],str) or not f['path'].endswith('.ply'):raise ValueError('Invalid object path')
                    if 'mask' in f and (not isinstance(f['mask'],str) or not f['mask'].endswith('.png')):raise ValueError('Invalid mask path')
                    if 'pose' in f and (not isinstance(f['pose'],str) or not f['pose'].endswith('.json')):raise ValueError('Invalid pose path')
        except (KeyError,TypeError,OverflowError):raise ValueError('Incomplete reconstruction metadata') from None
        artifacts=m.get('artifacts',{})
        if not isinstance(artifacts,dict):raise ValueError('Invalid inventory')
        if set(artifacts)!=set(names)-{'manifest.json'}:raise ValueError('Artifact inventory mismatch')
        refs=[m.get('preview_cloud')]
        for frame in m.get('frames',[]):refs.extend([frame['image'],frame['residual']])
        for frame in m.get('frames',[]):
            if 'evidence_maps' in frame:
                ref=frame['evidence_maps']
                if not isinstance(ref,str) or ref not in artifacts or not ref.endswith('.json'):
                    raise ValueError('Invalid evidence maps reference')
                maps=json.loads(z.read(ref))
                if not isinstance(maps,dict):raise ValueError('Invalid evidence maps')
                refs.append(ref)
                refs.extend(maps[k] for k in ('depth','valid','normal','normal_valid') if maps.get(k) is not None)
                if maps.get('confidence_encoding')=='float32_le_rgba8':
                    refs.append(maps.get('confidence'))
                    refs.append(maps.get('high_confidence',{}).get('cloud'))
        for obj in m.get('objects',[]):
            refs.extend(f['path'] for f in obj['frames'])
            refs.extend(f['pose'] for f in obj['frames'] if 'pose' in f)
            refs.extend(f['mask'] for f in obj['frames'] if 'mask' in f)
        if 'body_observations' in m:
            ref=m['body_observations']
            if ref!='body/manifest.json' or ref not in artifacts:raise ValueError('Invalid body observations reference')
            body=json.loads(z.read(ref))
            if not isinstance(body,dict) or not isinstance(body.get('tracks'),dict):raise ValueError('Invalid body observations')
            refs.append(ref)
            refs.extend(body['tracks'].values())
            if any(not isinstance(r,str) or not r.startswith('body/') or not r.endswith('.json') for r in body['tracks'].values()):
                raise ValueError('Invalid body observation path')
        if any(not isinstance(r,str) or r not in artifacts for r in refs):raise ValueError('Manifest references missing files')
        with tempfile.TemporaryDirectory(prefix='perception-import-',dir=ws.root) as temp:
            from pathlib import Path
            stage=Path(temp)/'bundle';stage.mkdir()
            for i in items:
                content=z.read(i)
                if i.filename!='manifest.json' and hashlib.sha256(content).hexdigest()!=artifacts[i.filename]:raise ValueError('Artifact checksum mismatch')
                if i.filename.endswith('.ply') and not content.startswith(b'ply\n'):raise ValueError('Invalid PLY')
                target=stage/i.filename;target.parent.mkdir(parents=True,exist_ok=True);target.write_bytes(content)
            # Imported claims cannot override product validation status.
            m['geometry_verified']=False;m['motion_recovered']=False
            (stage/'manifest.json').write_text(json.dumps(m,ensure_ascii=False,indent=2))
            shutil.move(str(stage),destination)
    return m


def summary(ws):
    p=ws.path('evidence/reconstruction/manifest.json')
    if not p.exists():return {'available':False}
    m=json.loads(p.read_text());prefix='evidence/reconstruction/'
    return {'available':True,'research_only':True,'manifest':prefix+'manifest.json',
        'coordinates':m['coordinates'],'units':m['units'],'geometry_verified':False,
        'source_kind':m.get('source_kind','unknown'),
        'camera_pose_status':m.get('camera_pose_status','unspecified'),
        'objects':[{'id':o['id'],'label':o['label'],'motion':'unknown',
                    'frame_count':len(o['frames']),'pose_frame_count':sum(bool(f.get('pose')) for f in o['frames']),'representative':next(
                        ({**f,'path':prefix+f['path']} for f in o['frames'] if f['frame_index']==o['representative_frame']),None)} for o in m['objects']],
        'warning':'Do not merge dynamic frames or normalize objects independently. Use point clouds as constraints for editable meshes, not final assets.'}
