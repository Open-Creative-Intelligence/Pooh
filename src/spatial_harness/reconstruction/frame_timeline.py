"""Explicit original-frame identity shared by geometry, masks and motion.

Indices are decoded video-frame indices; time is decoder PTS minus the first
video PTS. Never manufacture observations by interpolating depth or masks.
"""
import bisect,hashlib,json,math,subprocess
from pathlib import Path

def sha256(path):
    with Path(path).open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()

def probe(video):
    result=subprocess.run(['ffprobe','-v','error','-select_streams','v:0','-show_frames','-show_entries','frame=best_effort_timestamp_time','-of','json',str(video)],capture_output=True,check=True)
    frames=json.loads(result.stdout)['frames']
    pts=[float(f['best_effort_timestamp_time']) for f in frames]
    if len(pts)<2 or not all(math.isfinite(t) for t in pts) or any(b<=a for a,b in zip(pts,pts[1:])):raise ValueError('Missing or nonmonotonic source video PTS')
    return pts

SAMPLING=('all','auto','every:2','every:4','fps:5','fps:1')   # choices offered in the import window
AUTO_FPS=12

def sampling_fps(sampling,native):
    """Target rate for a user's sampling choice. 'all' keeps every frame; 'auto' about 12 per second;
    'every:N' one frame in N; 'fps:N' N per second. Never above the video's own rate."""
    sampling=sampling or 'all'
    if sampling not in SAMPLING:raise ValueError('未知的采样方式')
    if not math.isfinite(native) or native<=0:raise ValueError('Video frame rate must be positive')
    if sampling=='all':return native
    if sampling=='auto':return min(AUTO_FPS,native)
    kind,n=sampling.split(':');n=float(n)
    return native/n if kind=='every' else min(n,native)

def select_indices(pts,start=0,stop=None,target_fps=None):
    stop=len(pts) if stop is None else stop
    if not 0<=start<stop<=len(pts) or stop-start<2:raise ValueError('Need at least two source frames in the window')
    if target_fps is None:return list(range(start,stop))
    if not math.isfinite(target_fps) or target_fps<=0:raise ValueError('Target FPS must be positive')
    if target_fps>=1/min(b-a for a,b in zip(pts[start:stop-1],pts[start+1:stop])):return list(range(start,stop))
    selected={start,stop-1};duration=pts[stop-1]-pts[start]
    for n in range(1,math.floor(duration*target_fps)+1):
        target=pts[start]+n/target_fps;j=bisect.bisect_left(pts,target,start,stop)
        candidates=[i for i in (j-1,j) if start<=i<stop]
        selected.add(min(candidates,key=lambda i:(abs(pts[i]-target),i)))
    return sorted(selected)

# Frames VGGT-Omega takes in one batch. 100 consecutive frames at 512 px peaked at 14.5 GB on an H200 (fp32, model 4.6 GB),
# so a 24 GB card is enough; denser frames matter for motion (steps, tracking), not for static camera accuracy.
MAX_FRAMES=100
# Frames per clip in all: every original frame of short clips, run in overlapping batches of MAX_FRAMES (worker.predict_geometry).
MAX_TOTAL_FRAMES=600

def spread(items,count):
    """At most count items, evenly over the whole list (first and last kept), for budgets such as pictures shown to an agent."""
    items=list(items)
    if len(items)<=count:return items
    return [items[round(i*(len(items)-1)/(count-1))] for i in range(count)] if count>1 else items[:1]

def windows(indices,maximum=MAX_FRAMES,overlap=4):
    if maximum<2 or not 1<=overlap<maximum:raise ValueError('Invalid window/overlap size')
    result=[];start=0
    while start<len(indices):
        chunk=indices[start:start+maximum]
        if len(chunk)<2:raise ValueError('Insufficient frames in window')
        result.append(chunk)
        if start+maximum>=len(indices):break
        start+=maximum-overlap
    return result

def dense_fps(pts,target_fps,maximum=MAX_TOTAL_FRAMES):
    """Highest rate <= target_fps whose selection fits one batch, so a long video is still covered end to end."""
    if not math.isfinite(target_fps) or target_fps<=0:raise ValueError('Target FPS must be positive')
    fps=target_fps
    while len(select_indices(pts,target_fps=fps))>maximum:
        fps*=.9
    return fps

def make_plan(video,start=0,stop=None,target_fps=None,pts=None):
    pts=probe(video) if pts is None else pts;indices=select_indices(pts,start,stop,target_fps)
    return {'schema':'spatial-source-frame-selection-v1','source_video_sha256':sha256(video),'source_frame_count':len(pts),'timestamp_origin_seconds':pts[0],
            'requested_fps':target_fps,'selection':'all_source_frames' if target_fps is None else 'nearest_original_pts_with_window_endpoints',
            'window_start_index':start,'window_stop_index':len(pts) if stop is None else stop,
            'frames':[{'sample_index':j,'source_frame_index':i,'pts_seconds':pts[i],'clip_time_seconds':pts[i]-pts[0]} for j,i in enumerate(indices)],
            'observation_semantics':'Selected real decoded images; no interpolated observations; frame identity does not imply cross-frame point correspondence'}

def extract(plan_path,video,folder,maximum=MAX_TOTAL_FRAMES):
    plan=json.loads(Path(plan_path).read_text());pts=probe(video)
    if plan.get('schema')!='spatial-source-frame-selection-v1' or plan.get('source_video_sha256')!=sha256(video):raise ValueError('Selection refers to a different source video')
    frames=plan['frames']
    if not 2<=len(frames)<=maximum:raise ValueError('Selection exceeds the verified batch limit; use explicit overlapping windows, never silently drop frames')
    if plan['source_frame_count']!=len(pts) or abs(plan['timestamp_origin_seconds']-pts[0])>1e-6:raise ValueError('Source timeline changed')
    indices=[]
    for j,f in enumerate(frames):
        i=f['source_frame_index']
        if not isinstance(i,int) or not 0<=i<len(pts) or (indices and i<=indices[-1]) or f['sample_index']!=j:raise ValueError('Invalid source frame identity')
        if not all(math.isfinite(f[k]) for k in ['pts_seconds','clip_time_seconds']) or abs(f['pts_seconds']-pts[i])>1e-6 or abs(f['clip_time_seconds']-(pts[i]-pts[0]))>1e-6:raise ValueError('Frame timestamp does not match decoder PTS')
        indices.append(i)
    folder=Path(folder);folder.mkdir(parents=True,exist_ok=False)
    expression='+'.join(f'eq(n\\,{i})' for i in indices)
    subprocess.run(['ffmpeg','-nostdin','-v','error','-i',str(video),'-vf','select='+expression,'-fps_mode','passthrough','-start_number','0',str(folder/'%06d.png')],check=True,capture_output=True)
    paths=sorted(folder.glob('*.png'))
    if len(paths)!=len(frames):raise ValueError('Decoded image count does not match selected frame identities')
    plan['source_image_sha256']=[sha256(p) for p in paths]
    (folder/'sampling.json').write_text(json.dumps(plan,indent=2))
    return [str(p) for p in paths],[f['clip_time_seconds'] for f in frames],plan
