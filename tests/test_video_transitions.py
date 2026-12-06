"""Check fades and blends with known frame boundaries and an actual FFmpeg decode."""
import asyncio
from pathlib import Path
import tempfile
import unittest

import numpy as np

from spatial_harness.reconstruction import video_breakdown, video_transitions
from spatial_harness.reconstruction.planning_views import scene_filter, scene_times
from spatial_harness.reconstruction.video_frames import command


FPS = 25


async def fixture(root):
    width, height = 80, 60
    a = np.full((height, width, 3), [225,100,68], np.uint8)
    b = np.full((height, width, 3), [52,165,235], np.uint8)
    c = np.full((height, width, 3), [218,204,53], np.uint8)
    for image, box, color in (
        (a, (6,42,9,30), [80,180,85]), (b, (20,48,40,67), [200,82,125]),
        (c, (8,31,12,75), [110,146,243]),
    ):
        y1,y2,x1,x2=box
        image[y1:y2,x1:x2]=color
    black=np.zeros_like(a)

    def blend(first, second, n, denominator):
        alpha=n/denominator
        return np.rint(first*(1-alpha)+second*alpha).astype(np.uint8)

    items=[a]*42
    items += [blend(a,black,i,12) for i in range(1,13)]
    items += [black]*5
    fade_frame=len(items)
    items += [blend(black,b,i,12) for i in range(1,13)]
    items += [b]*27
    dissolve_frame=len(items)+7  # 8/16: first frame of the second half
    items += [blend(b,c,i,16) for i in range(1,17)]
    items += [c]*26
    hard_frame=len(items)
    items += [a]*23
    # A hand-style wipe moves an opaque boundary. It is not a global blend.
    for x in range(4,width+1,4):
        wipe=a.copy()
        wipe[:,:x]=b[:,:x]
        items.append(wipe)
    items += [b]*21
    # Abrupt edits to and from black belong to the existing hard detector.
    items += [black]*12 + [a]*21
    raw=root/'fixture.rgb'
    raw.write_bytes(np.stack(items).tobytes())
    result=root/'gradual-fixture.mp4'
    await command([*video_breakdown.ffmpeg(), '-v','error','-f','rawvideo','-pixel_format','rgb24',
                   '-video_size',f'{width}x{height}','-framerate',str(FPS),'-i',str(raw),
                   '-c:v','libx264','-preset','ultrafast','-threads','1','-crf','0',
                   '-pix_fmt','yuv444p','-y',str(result)])
    return result, fade_frame, dissolve_frame, hard_frame


class VideoTransitions(unittest.TestCase):
    def test_gradual_types_and_baseline_hard_cuts_through_ffmpeg(self):
        async def run(root):
            source, fade, dissolve, hard = await fixture(root)
            config=video_breakdown.settings({})
            args=[*video_breakdown.ffmpeg(),'-threads','2','-i',str(source),'-map','0:v:0',
                  '-an','-vf',scene_filter(config['threshold']),'-f','null','-']
            baseline=scene_times(await command(args,output='stderr'))
            result=await video_breakdown.inspect(source,root/'thumbs',config)
            cuts=[s['start'] for s in result['shots'] if s['hard_cut']]
            self.assertEqual(cuts,baseline)
            self.assertIn(hard/FPS,cuts)
            gradual=[s for s in result['shots'] if s.get('transition')]
            self.assertEqual([s['transition']['kind'] for s in gradual],['fade_through_black','cross_dissolve'])
            self.assertAlmostEqual(gradual[0]['start'],fade/FPS,delta=1/FPS)
            self.assertAlmostEqual(gradual[1]['start'],dissolve/FPS,delta=2/FPS)
            self.assertTrue(all(s['jump']=='possible' and s['transition_hint']=='possible_scene_or_time_change'
                                for s in gradual))
            first=gradual[0]['transition']
            self.assertLess(first['start'],first['black_start'])
            self.assertLess(first['black_start'],first['black_end'])
            self.assertEqual(first['black_end'],first['boundary'])
            self.assertLess(first['boundary'],first['end'])
        with tempfile.TemporaryDirectory() as tmp:
            asyncio.run(run(Path(tmp)))

    def test_merge_does_not_move_or_remove_existing_hard_cut(self):
        fade=dict(kind='fade_through_black',start=.3,end=.9,boundary=.76)
        result=video_breakdown.shot_boundaries([.8, 1.4],[fade],2,25)
        self.assertEqual([t for t,_ in result],[0,.8,1.4])
        self.assertEqual(result[1][1],dict(hard_cut=True,transition=fade))
