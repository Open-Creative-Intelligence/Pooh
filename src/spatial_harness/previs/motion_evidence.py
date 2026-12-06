"""Bounded video observations for motion; never synthesize 3D evidence between frames."""
import asyncio, hashlib, json, math, os, shutil
from pathlib import Path
from PIL import Image, ImageDraw
from spatial_harness.reconstruction.video_frames import command, VideoFrames


def choose_frames(pts, start, end, fps):
    if any(isinstance(x,bool) or not isinstance(x,(int,float)) or not math.isfinite(x) for x in (start,end,fps)):
        raise ValueError('Finite numeric window and rate required')
    if not 0 <= start < end or end-start>2.001 or not 1<=fps<=8:
        raise ValueError('Choose a window up to 2 seconds and 1–8 fps')
    valid=[(i,t) for i,t in enumerate(pts) if start<=t<end]
    if not valid:raise ValueError('No actual video frames in this window')
    selected=[]
    for j in range(math.ceil((end-start)*fps-1e-8)):
        item=min(valid,key=lambda pair:abs(pair[1]-(start+j/fps)))
        if item not in selected:selected.append(item)
    return selected


class MotionEvidence:
    def __init__(self,ws):self.ws=ws;self.lock=asyncio.Lock()

    async def request_motion_window(self, video_id: str, start_seconds: float, end_seconds: float,
                                    fps: float = 4, reason: str = '') -> dict:
        """Inspect fast motion with up to 16 actual frames in a <=2s window (1–8fps). Returns timestamped contact sheets for view_scene_image, not inferred 3D. 72 new frames per task. Use only needed intervals; exact decoded PTS are retained."""
        if not reason.strip() or len(reason)>500:raise ValueError('Give a short observation question')
        async with self.lock:
            video=next((v for v in VideoFrames(self.ws).catalog()['videos'] if v['id']==video_id),None)
            if video is None:raise ValueError('Video is not in this task')
            source=self.ws.path(video['path'])
            if not source.is_relative_to(self.ws.root/'evidence/videos'):raise ValueError('Expected task video')
            ff=shutil.which(os.getenv('FFMPEG_BIN','ffmpeg'));fp=shutil.which(os.getenv('FFPROBE_BIN','ffprobe'))
            if not ff or not fp:raise ValueError('Video decoder missing')
            raw=await command([fp,'-v','error','-protocol_whitelist','file,pipe','-select_streams','v:0','-show_frames','-show_entries','frame=best_effort_timestamp_time','-of','json',str(source)])
            frames=json.loads(raw)['frames']
            pts=[float(f['best_effort_timestamp_time']) for f in frames]
            if not pts or not all(math.isfinite(t) for t in pts) or any(b<a for a,b in zip(pts,pts[1:])):raise ValueError('Invalid video timestamps')
            if end_seconds>pts[-1]+0.1:raise ValueError('Window extends past video')
            selected=choose_frames(pts,start_seconds,end_seconds,fps)
            folder=self.ws.path('evidence/motion-observations');folder.mkdir(exist_ok=True)
            digest=hashlib.sha256(source.read_bytes()).hexdigest()
            log=self.ws.path('logs/motion-observations.json')
            records=json.loads(log.read_text()) if log.exists() else {}
            keys=[digest[:16]+'-'+str(i) for i,t in selected]
            if len(records)+sum(k not in records for k in keys)>72:raise ValueError('72-frame motion budget exhausted; reuse observed windows')
            result=[]
            for (index,time),key in zip(selected,keys):
                path=folder/(key+'.jpg')
                if not path.exists():
                    await command([ff,'-nostdin','-v','error','-protocol_whitelist','file,pipe','-i',str(source),'-vf',f'select=eq(n\\,{index}),scale=640:-2','-frames:v','1','-vsync','0','-q:v','3','-y',str(path)],timeout=40)
                if not path.exists() or not path.stat().st_size:raise ValueError('Frame decoding failed')
                entry={'path':str(path.relative_to(self.ws.root)),'frame_index':index,'time_seconds':time,'source_sha256':digest,'video_id':video_id}
                records[key]=entry;result.append(entry)
                temp=log.with_suffix('.tmp');temp.write_text(json.dumps(records));temp.replace(log)
            sheets=[]
            for offset in range(0,len(result),8):
                batch=result[offset:offset+8];canvas=Image.new('RGB',(1280,384*math.ceil(len(batch)/2)),(25,25,25));draw=ImageDraw.Draw(canvas)
                for j,item in enumerate(batch):
                    with Image.open(self.ws.path(item['path'])) as im:
                        im.thumbnail((640,354));x=(j%2)*640;y=(j//2)*384;canvas.paste(im,(x,y+26))
                    draw.text((x+8,y+5),f"frame {item['frame_index']} | {item['time_seconds']:.3f} s",fill='white')
                tag=hashlib.sha256(json.dumps(batch,sort_keys=True).encode()).hexdigest()[:20]
                path=folder/('sheet-'+tag+'.jpg');canvas.save(path,quality=86);sheets.append(str(path.relative_to(self.ws.root)))
            return {'ok':True,'sheets':sheets,'frames':result,'reason':reason,'remaining_new_frames':72-len(records),'next_action':'Inspect sheets with view_scene_image; record identities, local pose, contacts and occlusions with these timestamps. Request tighter windows only for ambiguity.','limitations':'2D observations only. No new point clouds, 3D tracks or pose labels have been inferred.'}
