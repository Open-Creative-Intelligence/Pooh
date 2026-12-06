import asyncio
import json
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import AsyncMock, patch
from spatial_harness.core import Workspace
from spatial_harness.reconstruction.video_frames import VideoFrames
from spatial_harness.tools import local_tools


class VideoFrameTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.ws=Workspace(self.tmp.name);self.frames=VideoFrames(self.ws)
        self.ws.path('evidence/videos').mkdir()
        self.ws.path('evidence/videos/clip.mp4').write_bytes(b'fixture')
        self.ws.path('evidence/feedback.json').write_text(json.dumps({'videos':[{'id':'v1','path':'evidence/videos/clip.mp4','name':'clip.mp4'}]}))

    async def test_invalid_requests_do_not_start_decoder(self):
        with patch('spatial_harness.reconstruction.video_frames.command',new_callable=AsyncMock) as decoder:
            for times in [[],[0,1,2,3],[-1],[float('nan')],[float('inf')],[True]]:
                with self.assertRaises(ValueError):await self.frames.extract('v1',times,'need side view')
            with self.assertRaises(ValueError):await self.frames.extract('unknown',[0],'view')
            with self.assertRaises(ValueError):await self.frames.extract('v1',[0],'')
            decoder.assert_not_called()

    async def test_idempotence_budget_and_time_range(self):
        calls=[]
        async def decode(args,timeout=25):
            calls.append(args)
            if '-show_entries' in args:return b'{"format":{"duration":"20"}}'
            from pathlib import Path
            Path(args[-1]).write_bytes(b'\xff\xd8\xffimage');return b''
        with patch('spatial_harness.reconstruction.video_frames.command',side_effect=decode),patch('shutil.which',side_effect=lambda x:x):
            first=await self.frames.extract('v1',[1,1],'side view');self.assertEqual(len(first['frames']),1)
            again=await self.frames.extract('v1',[1],'reuse');self.assertEqual(first['frames'],again['frames'])
            self.assertEqual(sum('-frames:v' in a for a in calls),1)
            for group in [[2,3,4],[5,6,7],[8,9,10],[11,12]]:await self.frames.extract('v1',group,'detail')
            with self.assertRaisesRegex(ValueError,'budget'):await self.frames.extract('v1',[13],'more')
            with self.assertRaises(ValueError):await self.frames.extract('v1',[20],'end')
            self.assertEqual((await self.frames.extract('v1',[1],'reuse'))['remaining_new_frames'],0)
            self.assertEqual(len(json.loads(self.ws.path('logs/video-frames.json').read_text())),12)

    async def test_tools_registered_and_errors_are_recoverable(self):
        tools={t.__name__:t for t in local_tools(self.ws)}
        self.assertIn('list_input_videos',tools)
        result=await tools['request_video_frames']('missing',[0],'view')
        self.assertFalse(result['ok'])

    @unittest.skipUnless(shutil.which('ffmpeg') and shutil.which('ffprobe'),'FFmpeg integration dependency')
    async def test_real_video_extracts_jpeg_and_caches_timestamp(self):
        source=self.ws.path('evidence/videos/clip.mp4')
        subprocess.run(['ffmpeg','-nostdin','-v','error','-y','-f','lavfi','-i','testsrc=size=160x120:rate=4','-t','2','-pix_fmt','yuv420p',str(source)],check=True,capture_output=True)
        original=source.read_bytes()
        result=await self.frames.extract('v1',[.25,1.25],'inspect two views')
        self.assertEqual(len(result['frames']),2)
        self.assertTrue(self.ws.path(result['frames'][0]['path']).read_bytes().startswith(b'\xff\xd8'))
        again=await self.frames.extract('v1',[.25],'reuse')
        self.assertEqual(again['remaining_new_frames'],10)
        self.assertEqual(source.read_bytes(),original)
