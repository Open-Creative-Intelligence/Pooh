"""Bounded, on-demand local video decoding. No model calls and no source mutation."""
import asyncio
import hashlib
import json
import math
import os
from pathlib import Path
import shutil
import uuid


async def command(args, timeout=25, *, output='stdout'):
    proc=None
    try:
        proc=await asyncio.create_subprocess_exec(*args,stdout=asyncio.subprocess.PIPE if output=='stdout' else asyncio.subprocess.DEVNULL,
            stderr=asyncio.subprocess.PIPE if output=='stderr' else asyncio.subprocess.DEVNULL)
        out,err=await asyncio.wait_for(proc.communicate(),timeout)
        if proc.returncode:raise ValueError('Video decoder could not read this input or timestamp')
        return err.decode(errors="replace") if output=="stderr" else out
    except TimeoutError:
        raise TimeoutError('Video decoding timed out') from None
    finally:
        if proc and proc.returncode is None:
            try:proc.kill()
            except ProcessLookupError:pass
            await proc.wait()


class VideoFrames:
    def __init__(self,ws):self.ws=ws;self.lock=asyncio.Lock()

    def catalog(self):
        p=self.ws.path('evidence/feedback.json')
        data=json.loads(p.read_text()) if p.exists() else {}
        videos=data.get('videos',[])
        observed=[r.get('source_video') for r in data.get('references',[]) if r.get('source_video')]
        return {'videos':videos,'selected_frame_origins':observed,'max_frames_per_call':3,'max_new_frames_per_task':12,
                'note':'Request precise seconds only when existing frames are insufficient; inspect returned paths with view_scene_image. Duration is returned by extraction; out-of-range errors report the valid range.'}

    async def extract(self,video_id,timestamps,reason):
        async with self.lock:return await self._extract(video_id,timestamps,reason)

    async def _extract(self,video_id,timestamps,reason):
        if not isinstance(reason,str) or not reason.strip() or len(reason)>500:raise ValueError('Give a brief reason for requesting additional frames')
        if not 1<=len(timestamps)<=3:raise ValueError('Request 1–3 timestamps per call')
        if any(isinstance(t,bool) or not isinstance(t,(float,int)) or not math.isfinite(t) or t<0 for t in timestamps):raise ValueError('Timestamps must be finite non-negative seconds')
        video=next((v for v in self.catalog()['videos'] if v['id']==video_id),None)
        if video is None:raise ValueError('Video is not part of this task')
        source=self.ws.path(video['path'])
        if not source.is_relative_to(self.ws.root/'evidence/videos') or source.suffix not in {'.mp4','.webm'}:raise ValueError('Expected an uploaded local video')
        if not source.is_file():raise ValueError('Source video is missing')
        ffmpeg=shutil.which(os.getenv('FFMPEG_BIN','ffmpeg'));probe=shutil.which(os.getenv('FFPROBE_BIN','ffprobe'))
        if not ffmpeg or not probe:raise ValueError('Install FFmpeg and ffprobe, or configure FFMPEG_BIN / FFPROBE_BIN')
        raw=await command([probe,'-v','error','-protocol_whitelist','file,pipe','-show_entries','format=duration','-of','json',str(source)])
        try:duration=float(json.loads(raw)['format']['duration'])
        except (ValueError,KeyError,TypeError):raise ValueError('Video duration is unavailable') from None
        if not math.isfinite(duration) or duration<=0:raise ValueError('Video duration is invalid')
        if any(t>=duration for t in timestamps):raise ValueError(f'Timestamp must be in [0, {duration}) seconds')
        # Millisecond keys make repeated requests idempotent and prevent duplicate charges to quota.
        times=list(dict.fromkeys(round(t,3) for t in timestamps))
        if any(t>=duration for t in times):raise ValueError('Timestamp rounds beyond the video duration')
        log=self.ws.path('logs/video-frames.json')
        records=json.loads(log.read_text()) if log.exists() else []
        keys=[hashlib.sha256(f'{video_id}:{t:.3f}'.encode()).hexdigest()[:24] for t in times]
        known={r['id']:r for r in records}
        if len(records)+sum(k not in known for k in keys)>12:raise ValueError('Task video-frame budget reached (12 new frames); reuse existing images')
        results=[]
        for key,at in zip(keys,times):
            if key in known and self.ws.path(known[key]['path']).is_file():results.append(known[key]);continue
            relative=f'evidence/references/video-{key}.jpg'
            target=self.ws.path(relative);target.parent.mkdir(exist_ok=True)
            temp=target.with_name('.'+uuid.uuid4().hex+'.jpg')
            try:
                await command([ffmpeg,'-nostdin','-v','error','-protocol_whitelist','file,pipe','-ss',str(at),'-i',str(source),
                               '-frames:v','1','-vf','scale=1280:1280:force_original_aspect_ratio=decrease','-q:v','3',str(temp)])
                if not temp.is_file() or not temp.stat().st_size:raise ValueError('No frame at this timestamp')
                temp.replace(target)
            finally:temp.unlink(missing_ok=True)
            entry={'id':key,'path':relative,'name':f'{video.get("name","Video")} @ {at:.3f}s',
                   'source_video':{'id':video_id,'path':video['path'],'time_seconds':at},'reason':reason}
            if key not in known:records.append(entry)
            known[key]=entry;results.append(entry)
            tmp=log.with_suffix('.tmp');tmp.write_text(json.dumps(records,ensure_ascii=False));tmp.replace(log)
        return {'ok':True,'frames':results,'duration_seconds':duration,'remaining_new_frames':12-len(records),
                'next_action':'Use view_scene_image on only relevant frames. Its 3-source-images-per-edit budget still applies.',
                'limitations':'Frames are observations, not reconstructed geometry or recovered motion.'}
