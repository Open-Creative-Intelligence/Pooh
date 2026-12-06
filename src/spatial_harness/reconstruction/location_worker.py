"""Single-batch geometry and independent shot verification. Runs in the geometry model environment."""
import argparse
import json
import sys
import time
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile, ZIP_DEFLATED

import numpy as np
from PIL import Image
from . import frame_timeline, geometry_models
from .evidence_maps import encode_maps
from .geometry import unproject, valid_depth, write_ply
from .location_alignment import evaluate
from .location_sampling import sample


def dump(path, data):
    path.write_text(json.dumps(data,ensure_ascii=False,allow_nan=False))


def run(video, out, config, backend):
    request=json.loads((out/'request.json').read_text())
    start=time.monotonic()
    pts=frame_timeline.probe(video)
    plan=sample(request,pts,config)
    dump(out/'sampling.json',plan)
    frames=plan['frames']
    if not frames:
        raise ValueError('所选镜头没有可解码的原片帧')
    with TemporaryDirectory(dir=out.parent) as temp:
        temp=Path(temp)
        # frame_timeline.extract validates the source hash and exact decoder indices.
        identity=dict(schema='spatial-source-frame-selection-v1',source_video_sha256=frame_timeline.sha256(video),
                      source_frame_count=len(pts),timestamp_origin_seconds=pts[0],
                      frames=[dict(sample_index=i,source_frame_index=f['source_frame_index'],
                                   pts_seconds=f['pts_seconds'],clip_time_seconds=f['time_seconds']) for i,f in enumerate(frames)])
        if len(frames)==1:
            import subprocess
            path=temp/'single.png'
            subprocess.run(['ffmpeg','-v','error','-i',str(video),'-vf',f"select=eq(n\\,{frames[0]['source_frame_index']})",
                            '-frames:v','1',str(path)],check=True)
            paths=[str(path)]
        else:
            dump(temp/'selection.json',identity)
            paths,_,_=frame_timeline.extract(temp/'selection.json',video,temp/'source')
        for path in config.get('geometry_paths',{}).get(backend,[]):
            sys.path.insert(0,str(path))
        if backend not in [m['id'] for m in geometry_models.describe(config) if m['available']]:
            raise ValueError('所选模型或研究许可不可用')
        checkpoint=config['checkpoints'][backend]
        gpu_start=time.monotonic()
        geometry=geometry_models.Geometry(backend,checkpoint)
        try:
            rgb,depth,confidence,e,k=geometry.predict(paths)
        finally:
            geometry.close()
        gpu_seconds=time.monotonic()-gpu_start
        # Retain the native predictions separately so threshold/calibration audits need no second GPU pass.
        raw=out/'native-geometry.npz'
        np.savez_compressed(raw,rgb=rgb,depth=depth,confidence=confidence,intrinsics=k,extrinsics=e)
        result=evaluate(plan,rgb,depth,confidence,k,e)
        located={n for shot in result['shots'] for n in shot['frames']}
        bundle=temp/'bundle'
        bundle.mkdir()
        cloud_xyz=[]
        cloud_rgb=[]
        records=[]
        audit=[]
        for i,f in enumerate(frames):
            d=depth[i]
            valid=valid_depth(d,confidence[i])
            ext=np.eye(4)
            ext[:3]=e[i][:3]
            ext=ext@np.diag([1,-1,-1,1])
            h,w=d.shape
            calibration=dict(width=w,height=h,fx=float(k[i,0,0]),fy=float(k[i,1,1]),cx=float(k[i,0,2]),
                             cy=float(k[i,1,2]),world_to_camera=ext.tolist())
            audit.append(dict(f,index=i,calibration=calibration,confidence_median=float(np.median(confidence[i][valid])) if valid.any() else None))
            if i not in located:
                continue
            im=f'frame-{i}.jpg'
            residual=f'points-{i}.ply'
            xyz=unproject(d,k[i],e[i])*[1,-1,-1]
            colors=rgb[i][valid]
            xyz=xyz[valid]
            step=max(1,len(xyz)//2000)
            cloud_xyz.append(xyz[::step])
            cloud_rgb.append(colors[::step])
            Image.fromarray(rgb[i]).save(bundle/im,quality=92)
            write_ply(bundle/residual,xyz,colors,limit=10000)
            maps=encode_maps(bundle,i,d,valid,units='shared reconstruction units',scale_status='unknown_reconstruction_scale')
            mp=f'maps/{i}.json'
            dump(bundle/mp,maps)
            records.append(dict(audit[-1],image=im,residual=residual,evidence_maps=mp))
        if records:
            write_ply(bundle/'scene.ply',np.concatenate(cloud_xyz),np.concatenate(cloud_rgb),120000)
            lic=geometry_models.licence(backend,checkpoint)
            manifest=dict(schema='spatial-perception-v1',source_kind='video',geometry_verified=False,interpolation='step',
                          models=dict(geometry=geometry_models.LABELS[backend],segmentation=None),
                          geometry_model=dict(id=backend,**lic),research_only=not lic['commercial'],
                          coordinates='glTF-compatible world axes via diag(1,-1,-1); not gravity aligned',
                          units='unknown shared reconstruction scale',objects=[],preview_cloud='scene.ply',frames=records,
                          source_video_sha256=identity['source_video_sha256'],
                          artifacts={p.relative_to(bundle).as_posix():frame_timeline.sha256(p) for p in bundle.rglob('*') if p.is_file()})
            dump(bundle/'manifest.json',manifest)
            with ZipFile(out/'geometry.zip','x',ZIP_DEFLATED) as archive:
                for p in bundle.rglob('*'):
                    if p.is_file():
                        archive.write(p,p.relative_to(bundle))
        result.update(frames=audit,limit=plan['limit'],group=plan['group'],model=backend,
                      native_geometry='evidence/location-verification/native-geometry.npz',source_video_sha256=identity['source_video_sha256'],gpu_seconds=round(gpu_seconds,2),
                      elapsed_seconds=round(time.monotonic()-start,2))
        dump(out/'result.json',result)


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    for field in ('video','output','config'):
        parser.add_argument(field,type=Path)
    parser.add_argument('backend',choices=geometry_models.BACKENDS)
    args=parser.parse_args()
    run(args.video,args.output,json.loads(args.config.read_text()),args.backend)
