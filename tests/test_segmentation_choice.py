import asyncio
import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch

from spatial_harness.agent.look import choose_segmentation
from spatial_harness.reconstruction.gpu_perception import GpuPerception
from spatial_harness.reconstruction import planning_views, segment_targets as st
from spatial_harness.reconstruction.worker import manifest_targets


class ChoiceTests(unittest.TestCase):
    caption = {'pictures': [{'numbers': [1, 2], 'description': 'A woman holds a blue cup.'}], 'summary': 'A woman at a desk.'}
    target = {'prompt': 'cup', 'why': 'Held in pictures 1–2', 'pictures': [1, 2], 'held_by': 'woman'}
    plan = {'targets': [target], 'reasoning': 'The cup is being held.', 'left_out': ['logo: too small'], 'visible_layout': ['desk']}

    def call(self, first, second):
        def response(value):
            if isinstance(value, Exception):
                return value
            return {'reply': json.dumps(value), 'agent': 'codex', 'model': 'm'}
        images = [Path('one.jpg'), Path('two.jpg')]
        with patch('spatial_harness.agent.look.ask', new_callable=AsyncMock,
                   side_effect=[response(first), response(second)]) as ask:
            choice = asyncio.run(choose_segmentation([], Path('.'), images, 'video', model='m'))
        a, b = ask.await_args_list
        self.assertEqual([a.args[3], b.args[3]], [st.CAPTION_INSTRUCTIONS, st.INSTRUCTIONS])
        self.assertIs(a.args[2], b.args[2])
        self.assertEqual(json.loads(a.args[4])['numbers'], [1, 2])
        self.assertNotIn('description', json.loads(a.args[4]))
        self.assertEqual(a.kwargs['model'], b.kwargs['model'])
        return choice, json.loads(b.args[4])['description']

    def save_choice(self, folder, choice):
        root = Path(folder)
        for name in ('one.jpg', 'two.jpg'):
            (root / name).touch()
        gpu = GpuPerception({})
        gpu._choose_targets('test', {'references': [{'path': 'one.jpg'}, {'path': 'two.jpg'}]},
                            root, 'multiview', root, lambda *_: choice)
        return root / 'segmentation-choice.json'

    def test_numbered_caption_and_plan_survive_disk_and_manifest(self):
        choice, passed = self.call(self.caption, self.plan)
        self.assertEqual(passed, self.caption)
        with tempfile.TemporaryDirectory() as tmp:
            path = self.save_choice(tmp, choice)
            saved = json.loads(path.read_text())
            rows = [{'sam_prompt': p} for p in saved['used']]
            self.assertEqual(saved['used'], ['cup', 'person', 'desk'])
            self.assertEqual(saved['targets'][1]['pictures'], [1, 2])
            manifest = manifest_targets(rows, path)
            for data in (saved, manifest):
                self.assertEqual({key: data[key] for key in self.caption}, self.caption)
                self.assertEqual(data['reasoning'], self.plan['reasoning'])
                self.assertEqual(data['left_out'], self.plan['left_out'])
                self.assertEqual({key: data['targets'][0][key] for key in self.target}, self.target)
            self.assertIs(manifest_targets(rows, None), rows)
            with self.assertRaises(ValueError):
                manifest_targets([], path)

    def test_second_turn_reconnects_after_first_closes_the_transport(self):
        from types import SimpleNamespace
        connection = SimpleNamespace(process=object(), was_connected=True, execution_lock=asyncio.Lock(),
                                     status=AsyncMock(return_value={'connected': True}))
        answers = iter([self.caption, self.plan])
        async def run(bridge, *args, **kwargs):
            bridge.process = None
            return {'model': 'local', 'reply': json.dumps(next(answers))}
        with patch('spatial_harness.agent.director_runtime.run', side_effect=run) as turns:
            result = asyncio.run(choose_segmentation([('codex', connection)], Path('.'), [Path('a'), Path('b')], 'video'))
        self.assertEqual(turns.await_count, 2)
        self.assertEqual(connection.status.await_count, 2)
        self.assertEqual(result['planning_status'], 'ok')

    def test_caption_error_still_plans_with_pixels(self):
        record, passed = self.call(ValueError('bad caption'), self.plan)
        self.assertIsNone(passed)
        self.assertEqual(record['caption_error'], 'bad caption')
        self.assertEqual(record['planning_status'], 'ok')
        self.assertEqual(record['prompts'], ['cup'])

    def test_partial_caption_is_passed_on_with_missing_number_recorded(self):
        partial = {'pictures': [{'numbers': [2], 'description': 'Curtained window.'}], 'summary': ''}
        record, passed = self.call(partial, self.plan)
        self.assertEqual(passed, partial)
        self.assertEqual(record['missing_picture_numbers'], [1])
        self.assertEqual(record['caption_status'], 'partial')

    def test_failed_planning_uses_defaults_and_keeps_caption_status(self):
        for first, status in [(self.caption, 'ok'), ({}, 'failed')]:
            with self.subTest(status=status), tempfile.TemporaryDirectory() as tmp:
                choice, _ = self.call(first, TimeoutError())
                saved = json.loads(self.save_choice(tmp, choice).read_text())
                self.assertEqual(saved['used'], st.DEFAULT)
                self.assertEqual(saved['caption_status'], status)
                self.assertEqual(saved['pictures'], self.caption['pictures'] if status == 'ok' else [])
                self.assertEqual(saved['planning_status'], 'failed')

    def test_legacy_and_prompt_validation(self):
        reply = json.dumps({'targets': [{'prompt': '  RED   Cup '}, {'prompt': 'red cup'}, {'prompt': '123'}]})
        self.assertEqual(st.parse(reply), (['red cup'], {'red cup': ''}))
        detail = st.parse(reply, details=True)
        self.assertEqual(detail['targets'], [{'prompt': 'red cup', 'why': '', 'pictures': [], 'held_by': None}])
        self.assertEqual(st.supplement(['door'], [], {'summary': 'No people are visible.'}), ['door'])
        full = ['desk', 'cup', 'window', 'plant', 'book', 'pen', 'phone', 'lamp']
        self.assertEqual(st.supplement(full, ['shelf'], self.caption), full[:7] + ['person'])

    @unittest.skipUnless(shutil.which('ffmpeg') and shutil.which('ffprobe'), 'requires video decoder')
    def test_video_includes_late_shot_and_last_frame(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            video = root / 'cut.mp4'
            subprocess.run(['ffmpeg', '-v', 'error', '-f', 'lavfi', '-i', 'color=black:s=48x32:r=10:d=1.7',
                            '-f', 'lavfi', '-i', 'color=white:s=48x32:r=10:d=0.3', '-filter_complex',
                            '[0:v][1:v]concat=n=2:v=1:a=0', '-threads', '1', str(video)], check=True)
            views = planning_views.from_video(video, root / 'pictures')
            indices = [view['source_frame_index'] for view in views]
            self.assertEqual((indices[0], indices[-1]), (0, 19))
            self.assertIn(17, indices)
            self.assertEqual(len(views), 8)
            self.assertTrue(all(view['path'].is_file() for view in views))
            self.assertEqual(planning_views.indices(list(range(20)), list(range(3, 15))),
                             [0, *range(3, 15), 19])
