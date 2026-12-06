"""Compare a saved previs camera and its subject meshes at original video presentation times."""
import json
import hashlib
import os
import re
import subprocess
import uuid

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageOps

from spatial_harness.blender.blender_runtime import blender_command
from spatial_harness.previs.body_facing import torso_facing
from spatial_harness.reconstruction.evidence_maps import read_vggt_confidence
from spatial_harness.reconstruction.frame_timeline import MAX_TOTAL_FRAMES, sha256
from spatial_harness.reconstruction.source_frame_alignment import match_pixels, original_decoder, original_video

MOTION_CHECKS = ('line_of_action','rhythm','speed_and_weight','story_contacts','facing')


# Camera-relative yaw, in the same convention as previs_facing.facing_in_view.
FACING_SECTORS = ('front', 'front_right', 'right', 'back_right',
                  'back', 'back_left', 'left', 'front_left')


def compare_facing(model, source):
    """Compare each measured yaw with the coarse sectors supported by the original image."""
    if not isinstance(source, dict) or set(source) != {'head', 'chest'}:
        raise ValueError('Record separate source_facing cues for head and chest')
    result = {}
    for part in ('head', 'chest'):
        evidence = source[part]
        if not isinstance(evidence, dict):
            raise ValueError('Supply source facing sectors and a cue for each part')
        sectors, cue = evidence.get('sectors'), evidence.get('cue')
        if (not isinstance(sectors, list) or any(s not in FACING_SECTORS for s in sectors)
                or not isinstance(cue, str) or not cue.strip()):
            raise ValueError('Choose source facing sectors or [] for unknown, and explain the cue')
        measurement = model.get(part) or {}
        yaw = measurement.get('view_yaw_deg')
        gap = None
        verdict = 'unverified'
        if yaw is not None and sectors:
            distances = [abs((yaw - 45 * FACING_SECTORS.index(s) + 180) % 360 - 180) for s in sectors]
            gap = max(0., min(distances) - 22.5)
            if gap < 1e-6:
                verdict = 'within_source_range'
            elif gap <= 5:
                # A small residual next to a coarse visual boundary needs adjacent frames.
                verdict = 'near_source_boundary'
            else:
                verdict = 'outside_source_range'
        result[part] = {'sectors':sectors, 'cue':cue, 'model':measurement or None,
                        'outside_range_deg':gap, 'status':verdict}
    return result


def frame_depth_support(frame, source_file):
    """Read a frame's ranked depth once for all SAM masks on its native grid."""
    if not frame.get('evidence_maps'):
        return None
    maps = json.loads(source_file(frame['evidence_maps']).read_text())
    tier = maps.get('high_confidence')
    if maps.get('confidence_encoding') != 'float32_le_rgba8' or not tier:
        return None
    cutoff = tier.get('threshold')
    if not tier.get('distinct_scores') or cutoff is None:
        return {'status': 'no_distinct_scores', 'threshold': cutoff,
                'quantile': tier.get('quantile'), 'mask': None}
    scores = read_vggt_confidence(source_file(maps['confidence']))
    with Image.open(source_file(maps['valid'])) as image:
        valid = np.asarray(image) > 0
    shape = (frame['calibration']['height'], frame['calibration']['width'])
    if valid.shape != shape or scores.shape != shape:
        raise ValueError('Raw confidence, valid depth and calibrated frame grids differ')
    return {'status': 'ranked', 'threshold': cutoff, 'quantile': tier.get('quantile'),
            'mask': valid & np.isfinite(scores) & (scores >= cutoff)}


def subject_depth_support(source_mask, tier):
    """Count original mask pixels, including its unsupported part in the denominator."""
    if tier is None:
        return None
    result = {key: tier[key] for key in ('status', 'threshold', 'quantile')}
    pixels = int(source_mask.sum())
    count = None if tier['mask'] is None else int(np.count_nonzero(source_mask & tier['mask']))
    return {**result, 'mask_pixels': pixels, 'high_confidence_pixels': count,
            'fraction_of_mask': count / pixels if count is not None and pixels else None}


def visible_masks(source_mask, candidate_ids, group_id, alignment):
    """Put source and candidate on the same sampled rays inside the registered crop."""
    w,h = alignment['source_size']
    left,top,right,bottom = alignment['source_rect_xyxy']
    rows,cols = candidate_ids.shape
    xs=(np.arange(cols)+.5)*w/cols
    ys=(np.arange(rows)+.5)*h/rows
    domain=(xs[None,:]>=left)&(xs[None,:]<right)&(ys[:,None]>=top)&(ys[:,None]<bottom)
    gh,gw=source_mask.shape
    if alignment['grid_size']!=[gw,gh]:
        raise ValueError('SAM mask and registered inference grid differ')
    xx=np.clip(np.floor((xs-left)*gw/(right-left)).astype(int),0,gw-1)
    yy=np.clip(np.floor((ys-top)*gh/(bottom-top)).astype(int),0,gh-1)
    return source_mask[np.ix_(yy,xx)] & domain, (candidate_ids==group_id) & domain


def visibility_statistics(a,b):
    rows,cols=a.shape
    union=int((a|b).sum())
    offset=None
    def box(mask):
        yy,xx=np.nonzero(mask)
        return [float(xx.min()/cols),float(yy.min()/rows),float((xx.max()+1)/cols),
                float((yy.max()+1)/rows)] if len(xx) else None
    a_box,b_box=box(a),box(b)
    height_ratio=None
    if a_box and b_box:
        offset=[(b_box[0]+b_box[2]-a_box[0]-a_box[2])/2,(b_box[1]+b_box[3]-a_box[1]-a_box[3])/2]
        height_ratio=(b_box[3]-b_box[1])/(a_box[3]-a_box[1])
    return {'source_pixels':int(a.sum()),'candidate_pixels':int(b.sum()),
            'visible_iou':int((a&b).sum())/union if union else None,'bbox_center_offset_xy':offset,
            'source_bbox_xyxy':a_box,'candidate_bbox_xyxy':b_box,'visible_height_ratio':height_ratio}


def compare_visibility(source_mask, candidate_ids, group_id, alignment):
    return visibility_statistics(*visible_masks(source_mask,candidate_ids,group_id,alignment))


def visibility_overlay(original, source, candidate, source_index):
    """Two diagnostic contours on an actual source frame. White pixels are coincident edges."""
    photo=ImageOps.contain(original.convert('RGB'),(550,340))
    edges=[]
    for mask in (source,candidate):
        im=Image.fromarray(mask.astype('uint8')*255).resize(photo.size,Image.Resampling.NEAREST)
        edges.append(np.asarray(im)>np.asarray(im.filter(ImageFilter.MinFilter(5))))
    overlay=np.array(photo)
    overlay[edges[0]]=(22,238,180)
    overlay[edges[1]]=(255,147,29)
    overlay[edges[0]&edges[1]]=(255,255,255)
    sheet=Image.new('RGB',(photo.width,photo.height+21),'#1c2429')
    sheet.paste(Image.fromarray(overlay),(0,21))
    draw=ImageDraw.Draw(sheet)
    draw.text((4,3),f'f{source_index}   SAM',fill=(22,238,180))
    draw.text((112,3),'PREVIS',fill=(255,147,29))
    return sheet


def beat_pair(original, candidate, index, pts):
    size = (min(original.width, 720), min(original.height, 720))
    left = ImageOps.contain(original.convert('RGB'),size)
    right = ImageOps.contain(candidate.convert('RGB'),left.size)
    w,h = left.size
    sheet = Image.new('RGB',(w*2,h+22),'#222831')
    sheet.paste(left,(0,22))
    sheet.paste(right,(w+(w-right.width)//2,22+(h-right.height)//2))
    draw = ImageDraw.Draw(sheet)
    draw.text((4,4),f'Original  f{index}  PTS {pts:.6f}s',fill='white')
    draw.text((w+4,4),'Saved scene  |  source camera',fill='white')
    return sheet


def check(ws, subjects, source_tracks=None, start_index=0, stop_index=None, beat_indices=None, frame_at_origin=0):
    from spatial_harness.agent.codex_runtime import skill_root
    candidate=ws.path('work/scene.blend')
    if not candidate.is_file():
        raise ValueError('Export the candidate scene.blend before checking its timeline')
    if not subjects or len(subjects)>32 or len(set(subjects))!=len(subjects):
        raise ValueError('Supply the distinct root names of 1–32 editable subjects')
    tracks=source_tracks or {}
    if set(tracks)-set(subjects) or len(set(tracks.values()))!=len(tracks):
        raise ValueError('Map each named subject to at most one distinct source track')
    base=ws.path('evidence/reconstruction')
    def source_file(relative):
        path=(base/relative).resolve()
        if not path.is_relative_to(base) or not path.is_file():
            raise ValueError('Referenced image outside the reconstruction or missing')
        return path
    manifest=json.loads((base/'manifest.json').read_text())
    track_lookup={o['id']:o for o in manifest['objects']}
    if set(tracks.values())-set(track_lookup):
        raise ValueError('Unknown SAM track, consult prepare_scene_evidence first')
    digest=manifest.get('source_video_sha256')
    video,(w,h),pts=original_video(ws,digest)
    stop=len(pts) if stop_index is None else stop_index
    if not 0<=start_index<stop<=len(pts) or stop-start_index>MAX_TOTAL_FRAMES:
        raise ValueError(f'Choose an original [start_index, stop_index) window of at most {MAX_TOTAL_FRAMES} frames; cover longer clips in consecutive windows')
    if any(type(i) is not int or not start_index<=i<stop for i in beat_indices or []):
        raise ValueError('Beat indices must be original frames inside the requested interval')
    beats=sorted(set(beat_indices or []))
    frames=[{'source_index':i,'pts':pts[i]} for i in range(start_index,stop)]
    out=ws.path('work/previs-audits/'+uuid.uuid4().hex)
    out.mkdir(parents=True)
    plan={'source_size':[w,h],'frames':frames,'subjects':subjects,'output':str(out),'origin_seconds':pts[0]}
    if type(frame_at_origin) not in (int, float) or not np.isfinite(frame_at_origin):
        raise ValueError('Supply the finite Blender frame corresponding to the first original PTS')
    plan['frame_at_origin'] = frame_at_origin
    if beats:
        plan['beat_indices']=beats
    plan_file=out/'plan.json'
    plan_file.write_text(json.dumps(plan))
    skill = skill_root()
    checker = skill / 'scripts/check_previs_frames.py'
    header = (skill / 'SKILL.md').read_text().partition('---')[2].partition('---')[0]
    version = re.search(r'''(?m)^\s*version:\s*["']?([\w.+-]+)''', header)
    with (out/'blender.log').open('w') as log:
        try:
            ran=subprocess.run([*blender_command(os.getenv('BLENDER_BIN','blender')),'--disable-autoexec',
                str(candidate),'-t','2','--python-exit-code','1','--python',str(checker),'--',str(plan_file)],
                stdout=log,stderr=subprocess.STDOUT,timeout=360)
        except subprocess.TimeoutExpired as error:
            raise ValueError('Frame audit timed out; use smaller consecutive windows') from error
    if ran.returncode:
        raise ValueError(f'Frame audit failed. Check the subject root names and {out.relative_to(ws.root)}/blender.log')
    geom=json.loads((out/'candidate-frames.json').read_text())
    with np.load(out/'candidate-grids.npz',allow_pickle=False) as grids:
        ids=grids['ids']
    observed={f['source_frame_index']:f for f in manifest['frames'] if 'source_frame_index' in f}
    track_entries={tid:{e['frame_index']:e for e in track_lookup[tid]['frames'] if e.get('mask')}
                   for tid in tracks.values()}
    masks={name:{i:e['mask'] for i,e in track_entries[tid].items()} for name,tid in tracks.items()}
    decoder=original_decoder(video,start_index,stop)
    rows=[]
    windows=min(6,len(frames))
    difficult={}
    beat_records=[]
    beat_masks={tid:{} for tid in tracks.values()}
    try:
        for j,row in enumerate(geom['frames']):
            data=decoder.stdout.read(w*h*3)
            if len(data)!=w*h*3:
                raise ValueError('Original video ended before the requested frame')
            if row['source_index'] in beats:
                render=row.get('beat_render',{})
                pair=None
                if render.get('status')=='rendered':
                    pair=out/'beats'/f"pair-{row['source_index']:06d}.jpg"
                    with Image.open(out/render['file']) as candidate_image:
                        beat_pair(Image.frombytes('RGB',(w,h),data),candidate_image,row['source_index'],row['pts']).save(pair,quality=94)
                beat_records.append({'source_index':row['source_index'],'pts':row['pts'],'camera':row.get('camera'),
                    'first_pose_hold':row.get('first_pose_hold',False),'status':render.get('status','missing_render'),
                    'pair':str(pair.relative_to(ws.root)) if pair else None,
                    'people':[{'root':name,'source_track':tracks.get(name),'verdict':None,'cue':None,
                        'checks':dict.fromkeys(MOTION_CHECKS),
                        **({'model_facing':row['model_facing'][name]} if name in row.get('model_facing', {}) else {})}
                        for name in subjects]})
            f=observed.get(row['source_index'])
            align={'status':'no_reconstruction_observation'}
            measurements={}
            source_pts=f.get('source_pts_seconds') if f else None
            if f and not isinstance(source_pts,(int,float)):
                align={'status':'unavailable','reason':'The reconstruction frame lacks its original decoder PTS'}
            elif f and not np.isclose(source_pts,row['pts'],rtol=0.,atol=1e-5):
                align={'status':'unavailable','reason':'The reconstruction PTS differs from the original video'}
            elif f:
                original=Image.frombytes('RGB',(w,h),data)
                with Image.open(source_file(f['image'])) as image:
                    align=match_pixels(original,image,f['calibration'])
                if align['status']=='matched' and row['status']=='evaluated':
                    tier = frame_depth_support(f, source_file) if any(f['index'] in lookup for lookup in masks.values()) else None
                    for name,lookup in masks.items():
                        if f['index'] in lookup:
                            with Image.open(source_file(lookup[f['index']])) as im:
                                source_mask = np.asarray(im) > 0
                            if row['source_index'] in beats and source_mask.any():
                                tid=tracks[name]
                                entry=track_entries[tid][f['index']]
                                if (entry.get('source_frame_index',row['source_index'])==row['source_index']
                                        and isinstance(entry.get('source_pts_seconds',row['pts']),(int,float))
                                        and np.isclose(entry.get('source_pts_seconds',row['pts']),row['pts'],rtol=0.,atol=1e-5)):
                                    beat_masks[tid][row['source_index']]=lookup[f['index']]
                            a,b=visible_masks(source_mask,ids[j],geom['group_ids'][name],align)
                            value=visibility_statistics(a,b)
                            value['frame_high_confidence'] = subject_depth_support(source_mask, tier)
                            measurements[name]=value
                            band=j*windows//len(frames)
                            if value['source_pixels']>=4 and value['visible_iou']<difficult.get(band,{}).get('visible_iou',2):
                                overlay=out/f'visible-window-{band}.png'
                                visibility_overlay(original,a,b,row['source_index']).save(overlay)
                                difficult[band]={'subject':name,'track':tracks[name],'source_index':row['source_index'],'pts':row['pts'],
                                    'visible_iou':value['visible_iou'],'center_offset_xy':value['bbox_center_offset_xy'],
                                    'height_ratio':value['visible_height_ratio'],'overlay':str(overlay.relative_to(ws.root)),
                                    'frame_high_confidence':value['frame_high_confidence']}
            rows.append({**row,'registration':align,'source_matches':measurements})
        if decoder.stdout.read(1) or decoder.wait():
            raise ValueError('Original decoded frame count differs from the requested interval')
    finally:
        decoder.kill();decoder.stdout.close();decoder.wait()
    flagged=[r for r in rows if r.get('flags')]
    worst=sorted((dict(f,source_index=r['source_index'],pts=r['pts']) for r in flagged for f in r['flags']),
                 key=lambda f:-f['depth_over_extent'])[:12]
    overlaps=[x['visible_iou'] for r in rows for x in r['source_matches'].values() if x['visible_iou'] is not None]
    depth_coverage = {}
    for name in tracks:
        observed_support = [r['source_matches'][name]['frame_high_confidence'] for r in rows
                            if name in r['source_matches']]
        ranked = [item for item in observed_support if item and item['status'] == 'ranked' and item['mask_pixels']]
        depth_coverage[name] = {
            'frames_with_source_mask': len(observed_support),
            'frames_with_ranked_depth': len(ranked),
            'frames_with_zero_high_confidence_pixels': sum(item['high_confidence_pixels'] == 0 for item in ranked),
        }
    evaluated = sum(r['status'] == 'evaluated' for r in rows)
    camera_role = geom.get('camera_role', 'unknown')
    report={'source_sha256':digest,'candidate_sha256':sha256(candidate),'checker_sha256':sha256(checker),
        'review_skill_version':version.group(1) if version else None,
        'facing_checker_sha256':sha256(checker.with_name('previs_facing.py')),
        'mesh_checker_sha256':sha256(checker.with_name('previs_intersections.py')),
        'original_frames':len(pts),'checked_frames':len(rows),'original_index_interval':[start_index,stop],
        'frame_at_origin':frame_at_origin,
        'evaluated_camera_frames':evaluated, 'camera_role':camera_role,
        'frames_with_tagged_video_camera':evaluated if camera_role=='source_video' else 0,
        'depth_coverage_by_subject':depth_coverage,
        'registered_frames':sum(r['registration']['status']=='matched' for r in rows),
        'frames_with_sam_comparisons':sum(bool(r['source_matches']) for r in rows),
        'deep_intersection_frames':len(flagged),'deep_pair_observations':sum(len(r['flags']) for r in flagged),
        'worst_intersections':worst,'visible_iou_median':float(np.median(overlaps)) if overlaps else None,
        'lowest_visible_overlap_by_time_window':[difficult[k] for k in sorted(difficult)],
        'subject_tracks':tracks,'report':str((out/'comparison.json').relative_to(ws.root)),
        'limitations':geom['limitations']}
    if beats:
        if tracks and (base/'body/manifest.json').is_file():
            # Each beat is independent: never smooth across a cut or impute a missing frame.
            body=torso_facing(ws,source_file,tracks.values(),{i:observed[i] for i in beats if i in observed},
                              start_index,stop,set(beats),beat_masks)
            for beat in beat_records:
                for person in beat['people']:
                    r=body['rows'].get(person['source_track'],{}).get(beat['source_index'])
                    if r is None:
                        continue
                    hint=r.get('raw_view_yaw_deg') if r['status']=='observed' else r.get('shoulder_candidate_yaw_deg')
                    cue={'status':r['status'],'shoulders_only':'shoulder_candidate_yaw_deg' in r,
                         'candidate_view_yaw_deg':hint}
                    index=beat['source_index']
                    if index not in observed:
                        # Offer exact source images to inspect, without borrowing their pose for this beat.
                        lookup=masks[person['root']]
                        cue['nearby_sample_indices']=[i for i in range(max(0,index-2),min(len(pts),index+3))
                                                      if i in observed and observed[i]['index'] in lookup
                                                      and abs(pts[i]-pts[index])<=.05]
                    cue['temporal_check']='single_frame'
                    model=(person.get('model_facing',{}).get('chest') or {}).get('view_yaw_deg')
                    if hint is not None and model is not None and camera_role=='source_video':
                        cue['candidate_minus_model_deg']=round((hint-model+180)%360-180,1)
                    person['body_chest_evidence']=cue
        review=out/'beat-review.json'
        review.write_text(json.dumps({'source_sha256':digest,'candidate_sha256':report['candidate_sha256'],
            'review_skill_version':report['review_skill_version'],
            'review_state':'awaiting_visual_review','beats':beat_records},allow_nan=False))
        report['beat_review']={'requested':len(beats),'paired':sum(bool(b['pair']) for b in beat_records),
                               'report':str(review.relative_to(ws.root))}
    (out/'comparison.json').write_text(json.dumps({**report,'frames':rows},allow_nan=False))
    return report


def record_beat_review(ws, report, observations):
    """Save visual judgements against their original paired witnesses as a separate, versioned record."""
    path = ws.path(report)
    folder = ws.path('work/previs-audits')
    if path.parent.parent != folder or path.name != 'beat-review.json' or not path.is_file():
        raise ValueError('Choose the beat_review.report returned by check_previs_timeline')
    worksheet = json.loads(path.read_text())
    expected = {(beat['source_index'], person['root']): beat for beat in worksheet['beats'] for person in beat['people']}
    if not observations:
        raise ValueError('Supply a visual judgement for at least one person and beat')
    reviewed = {}
    allowed = {'pass', 'fail', 'unverified', 'not_applicable'}
    for row in observations:
        key = row.get('source_index'), row.get('root')
        if type(key[0]) is not int or not isinstance(key[1],str) or key not in expected or key in reviewed:
            raise ValueError('Each judgement must identify a distinct person and original beat in this worksheet')
        beat = expected[key]
        checks = row.get('checks')
        cue = row.get('cue')
        if (not isinstance(checks,dict) or set(checks) != set(MOTION_CHECKS)
                or any(not isinstance(v,str) or v not in allowed for v in checks.values())
                or not isinstance(cue,str) or not cue.strip()):
            raise ValueError('Record the five checks and the visible cue or reason for missing evidence')
        verdict = row.get('verdict')
        states = set(checks.values())
        if verdict not in {'pass','fail','unverified','out_of_view'}:
            raise ValueError('Mark a visible person pass, fail or unverified, or a confirmed exit as out_of_view')
        if not beat.get('pair') or beat.get('status') != 'rendered':
            raise ValueError('This beat has no matched source-camera pair to review')
        if verdict == 'pass' and ('pass' not in states or states & {'fail','unverified'}):
            raise ValueError('A required failed or unresolved cue keeps this person and beat open')
        if verdict == 'out_of_view' and states != {'not_applicable'}:
            raise ValueError('For a confirmed source exit mark all checks not_applicable and cite the exit')
        if verdict == 'unverified' and ('unverified' not in states or 'fail' in states):
            raise ValueError('An unverified beat needs an unresolved cue and no known failure')
        person = next(person for person in beat['people'] if person['root'] == key[1])
        facing = None
        if 'model_facing' in person and verdict != 'out_of_view':
            facing = compare_facing(person['model_facing'], row.get('source_facing'))
            statuses = {part['status'] for part in facing.values()}
            if 'outside_source_range' in statuses and checks['facing'] != 'fail':
                raise ValueError('A head or chest outside the observed facing range requires a failed facing check')
            if statuses & {'unverified', 'near_source_boundary'} and checks['facing'] not in {'unverified','fail'}:
                raise ValueError('Unresolved head or chest facing must remain unverified')
            if checks['facing'] == 'not_applicable':
                raise ValueError('Record a facing judgement for the visible actor')
        correction = row.get('correction')
        if verdict == 'fail' and (not isinstance(correction,str) or not correction.strip()):
            raise ValueError('For a failed beat identify the first correction or evidence to inspect')
        reviewed[key] = {'source_index':key[0],'pts':beat['pts'],'root':key[1],'pair':beat['pair'],
                         'checks':checks,'verdict':verdict,'cue':cue,'correction':correction,
                         **({'facing_comparison':facing} if facing is not None else {})}
    result = {'worksheet':report,'source_sha256':worksheet['source_sha256'],'candidate_sha256':worksheet['candidate_sha256'],
              'review_skill_version':worksheet.get('review_skill_version'),
              'reviewed':[reviewed[k] for k in sorted(reviewed)],'unreviewed':[
                  {'source_index':i,'root':name} for i,name in sorted(expected.keys()-reviewed.keys())]}
    data = json.dumps(result,ensure_ascii=False,sort_keys=True,allow_nan=False).encode()
    dest = path.with_name('reviewed-'+hashlib.sha256(data).hexdigest()+'.json')
    tmp = dest.with_suffix('.'+uuid.uuid4().hex+'.tmp')
    try:
        tmp.write_bytes(data)
        tmp.replace(dest)
    finally:
        tmp.unlink(missing_ok=True)
    return {'report':str(dest.relative_to(ws.root)), 'reviewed':len(reviewed), 'unreviewed':len(result['unreviewed']),
            'failed':[{'source_index':i,'root':name,'correction':r['correction']}
                      for (i,name),r in sorted(reviewed.items()) if r['verdict']=='fail']}
