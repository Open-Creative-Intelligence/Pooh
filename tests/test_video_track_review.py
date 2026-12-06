import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

import numpy as np
from PIL import Image

from spatial_harness.core import Workspace
from spatial_harness.reconstruction.frame_timeline import sha256
from spatial_harness.reconstruction.video_track_review import prepare


class TrackReviewTests(unittest.TestCase):
    def test_cut_sides_and_same_frame_labels_reach_the_visual_packet(self):
        with tempfile.TemporaryDirectory() as tmp:
            ws = Workspace(tmp)
            base = ws.path('evidence/reconstruction')
            base.mkdir()
            videos = ws.path('evidence/videos')
            videos.mkdir()
            video = videos / 'clip.mp4'
            pixels = np.indices((32, 48)).sum(axis=0).astype('uint8') * 2
            frames = []
            observations = []
            for i in range(4):
                image = Image.fromarray(pixels if i < 2 else 255 - pixels).convert('RGB')
                image.save(base / f'{i}.png')
                frames.append({'index':i, 'image':f'{i}.png', 'calibration':{'width':48,'height':32},
                               'source_frame_index':i, 'source_pts_seconds':i / 4})
                observations.append({'frame_index':i, 'mask':'mask.png', 'source_frame_index':i,
                                     'source_pts_seconds':i / 4 if i != 2 else 0.0})
            Image.new('L', (48, 32), 255).save(base / 'mask.png')
            subprocess.run([os.getenv('FFMPEG_BIN') or 'ffmpeg', '-v','error','-framerate','4',
                            '-i',str(base / '%d.png'),'-threads','1','-c:v','libx264rgb','-crf','0',str(video)],check=True)
            (base / 'manifest.json').write_text(json.dumps({'source_video_sha256':sha256(video), 'frames':frames,
                'objects':[{'id':'t1','label':'person','frames':observations}]}))
            result = prepare(ws,'clip',[{'id':'clip','path':'evidence/videos/clip.mp4'}])
            self.assertEqual((result['status'],result['matched']), ('ready',4))
            self.assertTrue(ws.path(result['pages'][0]).is_file())
            report = json.loads(ws.path(result['report']).read_text())
            self.assertEqual(report['candidate_cut_source_indices'], [2])
            self.assertEqual([len(f['tracks']) for f in report['frames']], [1,1,0,1])
            (videos / 'other.mp4').write_bytes(b'different source')
            self.assertEqual(prepare(ws,'other',[{'id':'other','path':'evidence/videos/other.mp4'}])['status'],
                             'different_source_video')
