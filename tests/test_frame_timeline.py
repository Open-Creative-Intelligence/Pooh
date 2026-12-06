import json,shutil,subprocess,tempfile,unittest
from pathlib import Path
from spatial_harness.reconstruction.frame_timeline import select_indices,windows,make_plan,extract

class FrameTimelineTests(unittest.TestCase):
    def test_dense_never_duplicates_or_invents_frames(self):
        pts=[2+i/24 for i in range(31)]
        self.assertEqual(select_indices(pts,target_fps=1000),list(range(31)))
        self.assertEqual(select_indices(pts,target_fps=2),[0,12,24,30])

    def test_variable_rate_uses_actual_pts_not_average_fps(self):
        pts=[10,10.02,10.10,10.21,10.29,10.50]
        self.assertEqual(select_indices(pts,target_fps=5),[0,3,5])
        self.assertEqual(select_indices(pts,start=2,stop=5),[2,3,4])

    def test_windows_cover_every_selected_frame_and_keep_overlap(self):
        ids=list(range(0,191,2));w=windows(ids,maximum=32)
        self.assertEqual(sorted(set(sum(w,[]))),ids)
        self.assertTrue(all(2<=len(x)<=32 for x in w))
        for a,b in zip(w,w[1:]):self.assertEqual(a[-4:],b[:4])

    def test_invalid_rates_and_ranges(self):
        for fps in [0,-1,float('nan')]:
            with self.assertRaises(ValueError):select_indices([0,.1,.2],target_fps=fps)
        with self.assertRaises(ValueError):select_indices([0,.1],start=1)
        with self.assertRaises(ValueError):windows([0,1],maximum=32,overlap=32)

    @unittest.skipUnless(shutil.which('ffmpeg') and shutil.which('ffprobe'),'ffmpeg and ffprobe required')
    def test_decoded_images_match_selected_original_frames_and_reject_wrong_pts(self):
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp);video=root/'source.mkv'
            subprocess.run(['ffmpeg','-nostdin','-v','error','-f','lavfi','-i','testsrc=size=64x48:rate=10:duration=1','-c:v','ffv1',str(video)],check=True,capture_output=True)
            sparse=make_plan(video,start=2,stop=9,target_fps=2);dense=make_plan(video)
            for label,plan in [('sparse',sparse),('dense',dense)]:
                path=root/(label+'.json');path.write_text(json.dumps(plan));extract(path,video,root/label)
            for f in sparse['frames']:
                self.assertEqual((root/'sparse'/f"{f['sample_index']:06}.png").read_bytes(),(root/'dense'/f"{f['source_frame_index']:06}.png").read_bytes())
            self.assertAlmostEqual(sparse['frames'][0]['clip_time_seconds'],.2)
            sparse['frames'][0]['clip_time_seconds']+=.01;(root/'bad.json').write_text(json.dumps(sparse))
            with self.assertRaises(ValueError):extract(root/'bad.json',video,root/'bad')
            sparse['frames'][0]['clip_time_seconds']=float('nan');(root/'bad.json').write_text(json.dumps(sparse))
            with self.assertRaises(ValueError):extract(root/'bad.json',video,root/'bad-nan')

if __name__=='__main__':unittest.main()


class SpreadTests(unittest.TestCase):
    def test_spread_keeps_both_ends_and_covers_the_clip(self):
        from spatial_harness.reconstruction.frame_timeline import spread
        self.assertEqual(spread(range(10), 32), list(range(10)))
        s = spread(range(191), 32)
        self.assertEqual((len(s), s[0], s[-1]), (32, 0, 190))
        self.assertTrue(all(b > a for a, b in zip(s, s[1:])))
        self.assertEqual(spread(range(5), 1), [0])


class SamplingChoiceTests(unittest.TestCase):
    def test_each_choice_maps_to_a_rate_no_faster_than_the_video(self):
        from spatial_harness.reconstruction.frame_timeline import sampling_fps, SAMPLING
        self.assertEqual(sampling_fps('all', 60), 60)
        self.assertEqual(sampling_fps(None, 60), 60)
        self.assertEqual(sampling_fps('auto', 60), 12)
        self.assertEqual(sampling_fps('auto', 8), 8)
        self.assertEqual(sampling_fps('every:4', 60), 15)
        self.assertEqual(sampling_fps('fps:5', 60), 5)
        self.assertEqual(sampling_fps('fps:5', 3), 3)
        for choice in SAMPLING:
            self.assertLessEqual(sampling_fps(choice, 30), 30)
        with self.assertRaises(ValueError):
            sampling_fps('every:3', 60)
