"""SAM 3 + geometry (VGGT-Omega by default, or Depth Anything 3) batch worker. No GPU imports in the web server."""
from spatial_harness.reconstruction.evidence_maps import add_vggt_confidence, encode_maps
import argparse
from spatial_harness.reconstruction.frame_timeline import MAX_FRAMES,MAX_TOTAL_FRAMES,windows
import asyncio
import gc
import hashlib
import json
import os
import sys
from pathlib import Path
import subprocess
import tempfile
import time
import zipfile
import shutil
import numpy as np
from .geometry import unproject,valid_depth,write_ply,merge_windows


def numpy(value):
    return value.detach().float().cpu().numpy() if hasattr(value,'detach') else np.asarray(value)


def video_hash(path):
    if path.is_dir():  # multi-view photos: hash the ordered list of image hashes
        return hashlib.sha256(''.join(video_hash(p) for p in view_images(path)).encode()).hexdigest()
    with path.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()


IMAGE_SUFFIXES={'.jpg','.jpeg','.png','.webp'}


def view_images(folder):
    """Photos of one scene from several viewpoints, in file-name order (not a time series)."""
    paths=sorted(p for p in Path(folder).iterdir() if p.suffix.lower() in IMAGE_SUFFIXES and p.is_file())
    if not 1<=len(paths)<=32:raise ValueError('Photo input needs 1–32 images')   # one photo runs through VGGT-Ω too
    return paths


def sample(video,folder,count):
    result=subprocess.run(['ffprobe','-v','error','-show_entries','format=duration','-of','json',str(video)],check=True,capture_output=True)
    duration=float(json.loads(result.stdout)['format']['duration'])
    if not np.isfinite(duration) or duration<=0:raise ValueError('Invalid duration')
    folder.mkdir();times=[duration*(i+.5)/count for i in range(count)]
    paths=[]
    for i,t in enumerate(times):
        path=folder/f'{i:06}.jpg'
        subprocess.run(['ffmpeg','-nostdin','-v','error','-ss',str(t),'-i',str(video),'-frames:v','1','-vf',r'scale=min(1280\,iw):-2',str(path)],check=True,capture_output=True)
        paths.append(str(path))
    return paths,times


def predict_geometry(paths,checkpoint,resolution,batch=MAX_FRAMES,overlap=10,extra=(),backend='vggt_omega'):
    """Depth and cameras over every given frame (VGGT-Omega by default, or Depth Anything 3): one batch when it fits,
    else overlapping batches of `batch` frames joined into the first batch's world (geometry.merge_windows).
    Returns rgb, depth, confidence, extrinsics, intrinsics and a report."""
    from .geometry_models import Geometry
    model=Geometry(backend,checkpoint,resolution)
    # extra: photos beside the video, after the frames; they join every batch, so all land in one world.
    allp=list(paths)+list(extra);n=len(paths);anchors=list(range(n,len(allp)))
    if len(allp)<=batch:wins=[list(range(len(allp)))]
    else:wins=[w+anchors for w in windows(list(range(n)),maximum=batch-len(anchors),overlap=overlap)]
    parts=[model.predict([allp[i] for i in w]) for w in wins]
    model.close()
    if len(parts)==1:return (*parts[0],[{'frames':[0,n-1],'scale':1.0,'median_residual_relative':0.0}])
    return merge_windows(parts,wins,anchors)


def crop_to(path,like,dest):
    """A photo centre-cropped to the aspect of a video frame, so both share one image grid (VGGT pads mixed shapes)."""
    from PIL import Image
    with Image.open(like) as f:aw,ah=f.size
    with Image.open(path) as im:
        im=im.convert('RGB');w,h=im.size;target=aw/ah
        if w/h>target:cw,ch=round(h*target),h
        else:cw,ch=w,round(w/target)
        im.crop(((w-cw)//2,(h-ch)//2,(w-cw)//2+cw,(h-ch)//2+ch)).save(dest,quality=95)
    return str(dest)


def build(args):
    from .geometry_models import LABELS,checkpoint_file,licence
    backend=getattr(args,'geometry',None) or 'vggt_omega'
    geometry_checkpoint=getattr(args,'geometry_checkpoint',None) or args.omega_checkpoint
    if geometry_checkpoint is None:raise ValueError('Give the geometry model checkpoint')
    geometry_licence=licence(backend,geometry_checkpoint)
    if not geometry_licence['commercial'] and not args.research_use:
        raise ValueError(f"{LABELS[backend]} ({geometry_licence['name']}) is noncommercial; pass --research-use only for eligible research")
    for extra_path in getattr(args,'geometry_path',None) or []:
        sys.path.insert(0,str(extra_path))
    import torch
    from PIL import Image
    from sam3.model_builder import build_sam3_video_predictor
    if not torch.cuda.is_available():raise RuntimeError('A CUDA GPU is required')
    for checkpoint in [checkpoint_file(backend,geometry_checkpoint),args.sam_checkpoint]:
        if not Path(checkpoint).is_file():raise ValueError('Download approved model checkpoints first')
    out=args.output.resolve();out.mkdir(parents=True,exist_ok=False);started=time.monotonic()
    with tempfile.TemporaryDirectory(prefix='spatial-perception-') as temp:
        sampling=None
        if getattr(args,'frame_selection',None) and getattr(args,'manual_targets',None):
            raise ValueError('Explicit frame selection cannot be combined with manual seed insertion')
        manual=None
        if getattr(args,'manual_targets',None):
            from .manual_targets import load
            manual,manual_paths=load(args.manual_targets,temp,video_hash(args.video))
        if manual and manual['source_type']=='images':
            paths=list(dict.fromkeys(manual_paths));times=list(range(len(paths)))
        else:
            if getattr(args,'frame_selection',None):
                from .frame_timeline import extract
                paths,times,sampling=extract(args.frame_selection,args.video.resolve(),Path(temp)/'source')
                shutil.copy2(Path(temp)/'source/sampling.json',out/'sampling.json')
            elif args.video.is_dir():
                paths=[str(p) for p in view_images(args.video.resolve())];times=[float(i) for i in range(len(paths))]
            else:paths,times=sample(args.video.resolve(),Path(temp)/'source',args.frames)
            if manual:
                by_time=dict(zip(times,paths))
                for target,path in zip(manual['targets'],manual_paths):by_time[target['time_seconds']]=path
                times=sorted(by_time);paths=[by_time[t] for t in times]
                if len(paths)>MAX_TOTAL_FRAMES:raise ValueError(f'Manual seed frames plus sampled frames exceed {MAX_TOTAL_FRAMES}; reduce --frames')
        from .segmentation_plan import generate, load_plan, tracking_request
        source_hash=video_hash(args.video)
        plan=None
        if manual:
            targets=[]
            for i,(target,path) in enumerate(zip(manual['targets'],manual_paths)):
                seed=i if manual['source_type']=='images' else times.index(target['time_seconds'])
                targets.append({**target,'frame_index':seed,'sam_prompt':target['label'],'motion_status':'unknown','manual_box':True})
            (out/'manual-targets.json').write_text(json.dumps(manual,ensure_ascii=False))
        elif getattr(args,'plan',None):
            plan=load_plan(args.plan,source_hash,paths,times)
        elif getattr(args,'auto_plan',False):
            plan=asyncio.run(generate(paths,times,args.instruction,args.planner_model,source_hash))
        if plan is not None:
            (out/'segmentation-plan.json').write_text(json.dumps(plan,ensure_ascii=False,indent=2))
            if plan['status']!='ready':raise ValueError('Segmentation planning failed; report saved, no GPU inference started')
            targets=plan['targets']
        elif not manual:
            targets=[{'label':p,'sam_prompt':p,'frame_index':0,'independent_asset':True,
                      'motion_status':'unknown','purpose':'model_asset','reason':'Explicit user prompt'} for p in args.prompts]
        extra=[crop_to(p,paths[0],Path(temp)/f'extra-{j:02}.jpg') for j,p in enumerate(getattr(args,'extra_images',None) or [])] if paths and not args.video.is_dir() else []
        rgb,depth,confidence,extrinsics,intrinsics,batches=predict_geometry(paths,geometry_checkpoint,args.resolution,extra=extra,backend=backend)
        # The photos' geometry comes last; tracking and the timeline cover the video frames only.
        n=len(paths);views=(rgb[n:],depth[n:],confidence[n:],extrinsics[n:],intrinsics[n:])
        rgb,depth,confidence,extrinsics,intrinsics=rgb[:n],depth[:n],confidence[:n],extrinsics[:n],intrinsics[:n]
        frame_dir=out/'frames';frame_dir.mkdir()
        # SAM sees EXACTLY the geometry model's resized/cropped grid, not original-size pixels.
        for i,frame in enumerate(rgb):Image.fromarray(frame).save(frame_dir/f'{i:06}.jpg',quality=95)
        points=[unproject(d,k,e)*np.array([1,-1,-1]) for d,k,e in zip(depth,intrinsics,extrinsics)]
        valid=[valid_depth(d,c) for d,c in zip(depth,confidence)]
        unions=[np.zeros(d.shape,dtype=bool) for d in depth];objects=[]
        manifest={'schema':'spatial-perception-v1','research_only':not geometry_licence['commercial'],'geometry_verified':False,
            'models':{'geometry':{'vggt_omega':'VGGT-Omega','da3':'Depth Anything 3'}[backend],'segmentation':'SAM 3'},
            'geometry_model':{'id':backend,**geometry_licence},'units':'unknown, shared reconstruction scale',
            'checkpoint_sha256':{'geometry':video_hash(Path(checkpoint_file(backend,geometry_checkpoint))),'segmentation':video_hash(args.sam_checkpoint)},
            'source_revisions':{'sam3':os.getenv('SAM3_REV'),'vggt_omega':os.getenv('OMEGA_REV'),'da3':os.getenv('DA3_REV')},
            'coordinates':'glTF-compatible world axes via diag(1,-1,-1); NOT gravity aligned',
            'world_transform':np.diag([1,-1,-1,1]).tolist(),'source_video_sha256':source_hash,
            'frames':[],'objects':objects,'motion_recovered':False,
            'limitations':['Track IDs are not dense point correspondences.','Unsegmented pixels are NOT certified static background.',
                            'Cross-prompt objects may overlap; no cross-prompt identity merging.','Sparse sampling may lose tracks; use short clips.',
                            'Single-frame visible geometry only; no unseen-surface completion or rigging.']}
        manifest['segmentation_targets'] = manifest_targets(targets, getattr(args, 'segmentation_choice', None))
        # Geometry batches (frame_timeline.MAX_FRAMES each, overlapping) and how well each was joined to the first.
        manifest['geometry_batches']=batches
        if len(batches)>1:manifest['limitations'].append('Geometry was predicted in overlapping batches and joined by a similarity fit on the shared frames; see geometry_batches for each join residual.')
        if sampling is not None:
            manifest['sampling']=sampling
            manifest['frame_identity_contract']='Geometry, SAM masks, camera and point cloud share source_frame_index and decoder PTS; sample index is not original frame index'
        if args.video.is_dir() and not manual:
            manifest['source_kind']='multi_view_images';manifest['time_basis']='view_order_not_time'
        elif not manual:manifest['source_kind']='video'
        if manual:
            manifest['manual_targets']='manual-targets.json'
            manifest['time_basis']='video_seconds' if manual['source_type']=='video' else 'view_order_not_time'
        if plan is not None:manifest['segmentation_plan']='segmentation-plan.json'
        pose_estimator=None
        if args.pose_model:
            from .pose import PoseEstimator
            pose_estimator=PoseEstimator(args.pose_model)
            manifest['models']['pose']='MediaPipe Pose Landmarker, masked depth lift'
            manifest['checkpoint_sha256']['pose']=video_hash(args.pose_model)
        predictor=build_sam3_video_predictor(checkpoint_path=str(args.sam_checkpoint),gpus_to_use=[0])
        # One session over the frames for every prompt (loading hundreds of frames per prompt was most of SAM's time).
        session=predictor.handle_request({'type':'start_session','resource_path':str(frame_dir)})['session_id']
        for prompt_index,target in enumerate(targets):
            prompt=target['sam_prompt'];seed=target['frame_index']
            if prompt_index:predictor.handle_request({'type':'reset_session','session_id':session})
            tracks={}
            try:
                if target.get('manual_box'):
                    from .manual_targets import map_box
                    from .geometry_models import RESOLUTION,preprocessor
                    b=map_box(paths[seed],target['bbox'],preprocessor(backend),args.resolution or RESOLUTION[backend],depth[seed].shape,temp)
                    predictor.handle_request({'type':'add_prompt','session_id':session,'frame_index':seed,
                        'bounding_boxes':[b],'bounding_box_labels':[1],'obj_id':1})
                else:
                    predictor.handle_request({'type':'add_prompt','session_id':session,'frame_index':seed,'text':prompt})
                seen_frames=set()
                for event in predictor.handle_stream_request(tracking_request(session,seed,len(depth))):
                    i=int(event['frame_index']);result=event['outputs']
                    if not 0<=i<len(depth):raise ValueError('Invalid segmentation frame index')
                    if i in seen_frames:continue
                    seen_frames.add(i)
                    ids=numpy(result['out_obj_ids']).astype(int);masks=numpy(result['out_binary_masks'])
                    scores=numpy(result['out_probs'])
                    for oid,mask,score in zip(ids,masks,scores):
                        if float(score)<.5:continue
                        mask=np.squeeze(mask)
                        if mask.ndim!=2:raise ValueError('Unexpected SAM mask shape')
                        if mask.shape!=depth[i].shape:
                            mask=np.asarray(Image.fromarray((mask>.5).astype('uint8')).resize((depth[i].shape[1],depth[i].shape[0]),Image.Resampling.NEAREST))
                        mask=mask>.5;unions[i]|=mask;keep=mask&valid[i]
                        if keep.sum()<10:continue
                        track=f'p{prompt_index}-o{oid}'
                        relative=f'objects/{track}/{i:06}.ply'
                        stats=write_ply(out/relative,points[i][keep],rgb[i][keep])
                        entry=tracks.setdefault(track,{'id':track,'label':prompt,'motion':'unknown','frames':[]})
                        entry['planning_hint']=target
                        frame_entry={'frame_index':i,'time_seconds':times[i],'path':relative,'mask_score':float(score),**stats}
                        if sampling is not None:
                            frame_entry.update(source_frame_index=sampling['frames'][i]['source_frame_index'],source_pts_seconds=sampling['frames'][i]['pts_seconds'])
                        mask_path=f'objects/{track}/{i:06}-mask.png'
                        Image.fromarray(mask.astype('uint8')*255).save(out/mask_path)
                        frame_entry['mask']=mask_path
                        if pose_estimator and prompt.casefold().strip() in {'person','people','human','人','人物'}:
                            pose=pose_estimator.estimate(rgb[i],mask,points[i],valid[i])
                            if pose is not None:
                                pose_path=f'objects/{track}/{i:06}-pose.json'
                                (out/pose_path).write_text(json.dumps(pose))
                                frame_entry['pose']=pose_path
                        entry['frames'].append(frame_entry)
            finally:pass   # the session is shared by all prompts and closed after them
            for obj in tracks.values():
                obj['frames'].sort(key=lambda f:f['frame_index'])
                obj['representative_frame']=max(obj['frames'],key=lambda f:f['point_count'])['frame_index']
                objects.append(obj)
        predictor.handle_request({'type':'close_session','session_id':session})
        if pose_estimator:pose_estimator.close()
        for i in range(len(depth)):
            path=f'residual/{i:06}.ply';write_ply(out/path,points[i][valid[i]&~unions[i]],rgb[i][valid[i]&~unions[i]])
            e=np.eye(4);e[:3]=extrinsics[i][:3];e=e@np.diag([1,-1,-1,1])
            maps=encode_maps(out,i,depth[i],valid[i],units='shared reconstruction units, not verified metres',scale_status='unknown_reconstruction_scale',
                             confidence_note='pixels below the 20th depth-confidence percentile are invalid; not a calibrated probability')
            add_vggt_confidence(out,i,maps,confidence[i],depth[i],points[i],rgb[i])
            (out/f'maps/{i:06d}.json').write_text(json.dumps(maps,indent=2))
            manifest['frames'].append({'evidence_maps':f'maps/{i:06d}.json','index':i,'time_seconds':times[i],'image':f'frames/{i:06}.jpg','residual':path,
                'calibration':{'width':depth.shape[2],'height':depth.shape[1],'fx':float(intrinsics[i,0,0]),'fy':float(intrinsics[i,1,1]),
                  'cx':float(intrinsics[i,0,2]),'cy':float(intrinsics[i,1,2]),'world_to_camera':e.tolist()}})
        # Photos beside the video: their cameras, depth and maps in the same world, apart from the timed frames.
        if len(views[0]):
            manifest['extra_views']=[];(out/'views').mkdir()
            for j,(vr,vd,vc,ve,vk) in enumerate(zip(*views)):
                i=n+j;Image.fromarray(vr).save(out/f'views/{j:06}.jpg',quality=95)
                vp=unproject(vd,vk,ve)*np.array([1,-1,-1]);vv=valid_depth(vd,vc);write_ply(out/f'views/{j:06}.ply',vp[vv],vr[vv])
                e=np.eye(4);e[:3]=ve[:3];e=e@np.diag([1,-1,-1,1])
                maps=encode_maps(out,i,vd,vv,units='shared reconstruction units, not verified metres',scale_status='unknown_reconstruction_scale',
                                 confidence_note='pixels below the 20th depth-confidence percentile are invalid; not a calibrated probability')
                add_vggt_confidence(out,i,maps,vc,vd,vp,vr)
                (out/f'maps/{i:06d}.json').write_text(json.dumps(maps,indent=2))
                manifest['extra_views'].append({'name':Path(getattr(args,'extra_images')[j]).name,'image':f'views/{j:06}.jpg','evidence_maps':f'maps/{i:06d}.json','points':f'views/{j:06}.ply',
                    'observation_kind':'user_photo_extra_view','cropped_to':'video frame aspect, centred',
                    'calibration':{'width':vd.shape[1],'height':vd.shape[0],'fx':float(vk[0,0]),'fy':float(vk[1,1]),'cx':float(vk[0,2]),'cy':float(vk[1,2]),'world_to_camera':e.tolist()}})
        # Preview only one time slice: never merge moving surfaces into ghosts.
        if sampling is not None:
            for i,frame in enumerate(manifest['frames']):
                frame.update(source_frame_index=sampling['frames'][i]['source_frame_index'],source_pts_seconds=sampling['frames'][i]['pts_seconds'],observation_kind='reconstructed_source_frame')
        write_ply(out/'scene.ply',points[0][valid[0]],rgb[0][valid[0]],limit=100000)
        manifest['preview_cloud']='scene.ply';manifest['elapsed_seconds']=time.monotonic()-started
        manifest['artifacts']={str(p.relative_to(out)):hashlib.sha256(p.read_bytes()).hexdigest() for p in out.rglob('*') if p.is_file()}
        # Dense tracks repeat many records; keep the transfer manifest inside the import budget.
        (out/'manifest.json').write_text(json.dumps(manifest,ensure_ascii=False,separators=(',', ':')))
        with zipfile.ZipFile(out.with_suffix('.zip'),'x',zipfile.ZIP_DEFLATED) as z:
            for p in out.rglob('*'):
                if p.is_file():z.write(p,p.relative_to(out))
    return out.with_suffix('.zip')


def manifest_targets(targets, choice_path):
    if choice_path is None:
        return targets
    choice = json.loads(choice_path.read_text())
    if choice['used'] != [row['sam_prompt'] for row in targets] or choice['used'] != [row['prompt'] for row in choice['targets']]:
        raise ValueError('Recorded SAM prompts differ from the worker targets')
    rows = [{**target, **detail, 'reason': detail['why']} for target, detail in zip(targets, choice['targets'])]
    return {**choice, 'targets': rows}


def main():
    p=argparse.ArgumentParser();p.add_argument('video',type=Path);p.add_argument('output',type=Path)
    p.add_argument('--geometry',choices=['vggt_omega','da3'],default='vggt_omega',help='Depth and camera model (default VGGT-Omega)')
    p.add_argument('--omega-checkpoint',type=Path,help='VGGT-Omega weights file')
    p.add_argument('--geometry-checkpoint',type=Path,help='Weights for --geometry; a DA3 model folder (config.json + model.safetensors)')
    p.add_argument('--geometry-path',nargs='*',type=Path,default=[],help='Extra import paths for the geometry model code')
    p.add_argument('--sam-checkpoint',required=True,type=Path)
    p.add_argument('--segmentation-choice', type=Path, help='Workbench picture descriptions and selection evidence for --prompts')
    mode=p.add_mutually_exclusive_group(required=True)
    mode.add_argument('--prompts',nargs='+',help='Explicit concept prompts; skips LLM planning')
    mode.add_argument('--plan',type=Path,help='Validated plan from segmentation_plan CLI')
    mode.add_argument('--auto-plan',action='store_true',help='One multimodal call before reconstruction')
    mode.add_argument('--manual-targets',type=Path,help='Workbench box-selection ZIP; skips planning LLM. For photo-only packages use the ZIP as the positional input too.')
    p.add_argument('--instruction',default='');p.add_argument('--planner-model',default='')
    p.add_argument('--frames',type=int,default=16)
    p.add_argument('--frame-selection',type=Path,help='Verified original-frame manifest; geometry and SAM use exactly these source images and PTS (maximum MAX_FRAMES per batch)')
    p.add_argument('--extra-images',nargs='*',type=Path,default=[],help='Photos beside the video: reconstructed in the same world as extra views (at most 8)')
    p.add_argument('--pose-model',type=Path,help='Optional local MediaPipe pose_landmarker task model for person tracks')
    p.add_argument('--resolution',type=int,choices=[416,504,512],default=None,help='Default 512 for VGGT-Omega, 504 for DA3');p.add_argument('--research-use',action='store_true')
    a=p.parse_args()
    if len(a.extra_images)>8:p.error('At most 8 extra photos')
    if not (a.geometry_checkpoint or (a.geometry=='vggt_omega' and a.omega_checkpoint)):p.error('Give --geometry-checkpoint (or --omega-checkpoint for VGGT-Omega)')
    if not 2<=a.frames<=MAX_TOTAL_FRAMES or (a.prompts is not None and not 1<=len(a.prompts)<=8):p.error(f'Use 2–{MAX_TOTAL_FRAMES} frames and 1–8 concept prompts')
    if a.auto_plan and (not a.instruction.strip() or ':' not in a.planner_model):p.error('--auto-plan requires --instruction and --planner-model provider:model')
    print(build(a))


if __name__=='__main__':main()
