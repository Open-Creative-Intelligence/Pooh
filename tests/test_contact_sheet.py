import hashlib
import json
from pathlib import Path
import struct
import sys
import tempfile
import unittest
from unittest.mock import patch

from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts/validation'))
import contact_sheet


class ContactSheetTests(unittest.TestCase):
    def test_sampling_uses_original_pts_and_indices_with_no_duplicate_endpoints(self):
        frames = [{'index': j, 'source_frame_index': i, 'source_pts_seconds': t}
                  for j, (i, t) in enumerate([(5, 2.), (8, 2.48), (10, 2.52), (21, 3.05), (23, 3.10)])]
        self.assertEqual(contact_sheet.sample_indices(frames, .5), [5, 8, 21, 23])
        self.assertEqual(contact_sheet.sample_indices(frames[:1], .5), [5])
        with self.assertRaises(ValueError):
            contact_sheet.sample_indices(frames, 0)

    def test_only_confirmed_track_intervals_and_per_frame_pose_receipts(self):
        meta = {'source_tracks': 'a:12–20; b:21–31; later uncertain', 'pooh_pose_track': 'b'}
        self.assertEqual([contact_sheet.source_track('hero', meta, i, {'a', 'b'}) for i in (20, 21, 32)],
                         ['a', 'b', None])
        meta['source_tracks'] += '; a:21–22'
        self.assertIsNone(contact_sheet.source_track('hero', meta, 21, {'a', 'b'}))
        self.assertEqual(contact_sheet.follow_indices({'pooh_pose_times': '{"21": 8.5}',
                                                      'pooh_follow_frames': 1}), ({21}, 'last_call'))
        self.assertEqual(contact_sheet.follow_indices({'pooh_follow_frames': 10}), (set(), 'unavailable'))
        self.assertEqual(contact_sheet.follow_indices({'pooh_follow_source_indices': '[21]',
                                                      'pooh_follow_history_partial': True}), ({21}, 'partial_history'))

    def test_single_frame_audits_produce_ordered_pairs_and_nullable_per_person_metrics(self):
        with tempfile.TemporaryDirectory() as directory:
            branch = Path(directory) / 'branch'
            work = branch / 'work'
            work.mkdir(parents=True)
            (work / 'scene.blend').touch()
            doc = {'scenes': [{'nodes': [0, 1]}], 'nodes': [
                {'name': 'hero', 'extras': {'pooh_actor': True, 'source_tracks': 'a:0–10; b:11–20',
                                            'pooh_follow_source_indices': '[11]',
                                            'pooh_follow_part_evidence': '{"11":{"inferred":["hips"]}}'}},
                {'name': 'extra', 'extras': {'pooh_actor': True}}]}
            chunk = json.dumps(doc).encode()
            chunk += b' ' * (-len(chunk) % 4)
            glb = b'glTF' + struct.pack('<III', 2, 20 + len(chunk), len(chunk)) + b'JSON' + chunk
            (work / 'scene.glb').write_bytes(glb)
            evidence = branch / 'evidence/reconstruction'
            evidence.mkdir(parents=True)
            (evidence / 'manifest.json').write_text(json.dumps({
                'frames': [{'source_frame_index': i, 'source_pts_seconds': i * .05} for i in (0, 11)],
                'objects': [{'id': 'a'}, {'id': 'b'}]}))
            windows = []

            def audit(ws, subjects, tracks, start, stop, beats, origin):
                windows.append((start, stop, beats, tracks.copy(), origin))
                folder = work / str(start)
                folder.mkdir()
                pair = Image.new('RGB', (400, 102), 'black')
                pair.paste('red', (0, 22, 200, 102))
                pair.paste('blue', (200, 22, 400, 102))
                pair.save(folder / 'pair.png')
                paths = {k: str((folder / k).relative_to(branch)) for k in ('pair.png', 'review.json', 'report.json')}
                (folder / 'review.json').write_text(json.dumps({'beats': [{'pair': paths['pair.png']}]}))
                (folder / 'report.json').write_text(json.dumps({'frames': [{
                    'pts': start * .05, 'registration': {'status': 'matched'},
                    'source_matches': {'hero': {'visible_iou': 0.0}} if start == 0 else {}}]}))
                return {'camera_role': 'source_video', 'report': paths['report.json'], 'original_frames': 15,
                        'beat_review': {'report': paths['review.json']}, 'candidate_sha256': 'blend', 'source_sha256': 'video'}

            output = Path(directory) / 'report'
            record = Path(directory) / 'history.json'
            record.write_text(json.dumps({'glb_sha256': hashlib.sha256(glb).hexdigest(), 'actors': {'extra': []}}))
            with patch.object(contact_sheet, 'check_previs_timeline', side_effect=audit):
                contact_sheet.generate(branch, output, frame_at_origin=1, follow_records=record)
            self.assertEqual(windows, [(0, 1, [0], {'hero': 'a'}, 1), (11, 12, [11], {'hero': 'b'}, 1)])
            data = json.loads((output / 'contact-sheet.json').read_bytes())
            self.assertEqual(data['recorded_follow_counts'], {'hero': 1, 'extra': 0})
            first, second = data['frames']
            self.assertEqual([(r['source_index'], r['pts']) for r in data['frames']], [(0, 0), (11, .55)])
            self.assertEqual([p['followed'] for p in first['people'] + second['people']], [False, False, True, False])
            self.assertEqual(first['people'][0]['visible_iou'], 0)
            self.assertIsNone(first['people'][0]['follow_part_evidence'])
            self.assertEqual(second['people'][0]['follow_part_evidence'], {'inferred': ['hips']})
            self.assertIsNone(second['people'][0]['visible_iou'])
            self.assertEqual(second['people'][0]['iou_status'], 'no_source_mask')
            with Image.open(output / 'contact-sheet.png') as sheet:
                self.assertEqual((sheet.getpixel((20, 55)), sheet.getpixel((220, 55))),
                                 ((255, 0, 0), (0, 0, 255)))
