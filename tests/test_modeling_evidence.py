import hashlib
import json
import shutil
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from PIL import Image

from spatial_harness.agent import evidence_skill
from spatial_harness.agent.modeling_evidence import PACKET_PATH, read_packet, save_packet
from spatial_harness.core import Workspace
from spatial_harness.tools import local_tools


class ModelingEvidenceTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.ws = Workspace(Path(tmp.name) / 'candidate')

    def photo(self, name, color):
        path = self.ws.path(name)
        path.parent.mkdir(parents=True, exist_ok=True)
        Image.new('RGB', (8, 6), color).save(path)
        return hashlib.sha256(path.read_bytes()).hexdigest()

    def branch(self):
        branch = Workspace(self.ws.root.parent / 'correction')
        for name in ('work', 'evidence'):
            shutil.copytree(self.ws.path(name), branch.path(name), dirs_exist_ok=True)
        return branch

    def test_still_layout_survives_an_independent_correction_and_legacy_summary(self):
        photo = 'evidence/reconstruction/room.png'
        digest = self.photo(photo, 'beige')
        manifest = {'source_kind': 'single_image', 'frames': [{'index': 0, 'image': 'room.png', 'time_seconds': 0}],
                    'artifacts': {'room.png': digest}}
        self.ws.path('evidence/reconstruction/manifest.json').write_text(json.dumps(manifest))
        legacy = {'packet': {'scope': 'meeting room'}, 'sources': [{'path': photo, 'sha256': digest}],
                  'schema': 'modeling-evidence-v1', 'model_authored': True, 'verified': False}
        self.ws.path(PACKET_PATH).write_text(json.dumps(legacy))
        entry = {t.__name__: t for t in local_tools(self.ws)}
        self.assertEqual(entry['read_modeling_evidence']()['packet'], legacy['packet'])
        floor = {'objects': ['floor', 'left-wall'], 'kind': 'observation', 'finding': 'The aisle follows the left wall.',
                 'use': 'Reserve the aisle in the blockout.', 'check': 'Compare the aisle edges from the source camera.'}
        table = {'objects': ['table'], 'kind': 'hypothesis', 'finding': 'The table may extend behind the column.',
                 'use': 'Estimate the footprint.', 'check': 'Look for the hidden edge in another view.'}
        for key, claim in [('aisle', floor), ('table-depth', table)]:
            self.assertEqual(entry['save_modeling_evidence'](claim, [photo], claim_id=key)['revision'], 1)
        floor_record = entry['read_modeling_evidence']('aisle')
        self.assertEqual(floor_record['sources'][0]['view'], {'kind': 'single_image', 'bundle_index': 0, 'image_path': photo})

        next_round = self.branch()
        corrected = {**table, 'kind': 'unknown', 'finding': 'The back edge is occluded in the only source view.'}
        args = (next_round, corrected, [photo], 'table-depth', 1, 'The rear edge cannot be checked in the original.')
        self.assertEqual(save_packet(*args)['revision'], 2)
        self.assertEqual(save_packet(*args)['revision'], 2)  # resend after a lost response
        with self.assertRaisesRegex(ValueError, 'at revision 2'):
            save_packet(next_round, table, [photo], 'table-depth', 1, 'Stale update.')
        save_packet(next_round, {'scope': 'corrected table'}, [photo])
        self.assertEqual(read_packet(next_round, 'aisle'), floor_record)
        changed = read_packet(next_round, 'table-depth', include_history=True)
        self.assertEqual((changed['kind'], changed['revision'], changed['history'][0]['finding']),
                         ('unknown', 2, table['finding']))
        self.assertEqual(read_packet(self.ws, 'table-depth')['revision'], 1)
        self.assertEqual(read_packet(next_round, include_history=True)['previous_packets'],
                         [{'packet': legacy['packet'], 'sources': legacy['sources']}])
        self.assertEqual(evidence_skill.load(next_round)['revision'], 0)

    def test_video_claim_preserves_shared_frame_identity_and_reference_aliases(self):
        image = 'evidence/reconstruction/shared.png'
        digest = self.photo(image, 'green')
        frames = [{'index': 3, 'source_frame_index': 50, 'source_pts_seconds': 5.25, 'time_seconds': 2.0,
                   'image': 'shared.png'}]
        manifest = {'source_kind': 'video', 'source_video_sha256': 'a' * 64, 'frames': frames,
                    'artifacts': {'shared.png': digest}}
        self.ws.path('evidence/reconstruction/manifest.json').write_text(json.dumps(manifest))
        self.ws.path('evidence/references').mkdir()
        aliases = ['evidence/references/registered.png', 'evidence/references/byte-copy.png']
        for alias in aliases:
            shutil.copyfile(self.ws.path(image), self.ws.path(alias))
        self.ws.path('evidence/feedback.json').write_text(json.dumps({'references': [
            {'path': aliases[0], 'id': 'r1', 'reconstruction_frame': 3}]}))
        extra = 'evidence/references/extra.png'
        self.photo(extra, 'blue')
        video = {'id': 'v1', 'time_seconds': 2.01, 'timestamp_basis': 'requested'}
        self.ws.path('logs/video-frames.json').write_text(json.dumps([{'path': extra, 'id': 'r2', 'source_video': video}]))
        claim = {'objects': ['person-a', 'dog'], 'kind': 'unknown', 'finding': 'Their outlines overlap.',
                 'use': 'Leave the point of contact unresolved.', 'check': 'Inspect both subjects in adjacent frames.'}
        save_packet(self.ws, claim, [image, *aliases, extra], 'contact')
        copied = read_packet(self.branch(), 'contact')
        self.assertEqual(copied['objects'], ['person-a', 'dog'])
        for source in copied['sources'][:3]:
            view = source['view']
            self.assertEqual((view['bundle_index'], view['source_frame_index'], view['source_pts_seconds'],
                              view['time_seconds'], view['image_path']), (3, 50, 5.25, 2.0, image))
            self.assertEqual(view['source_video_sha256'], 'a' * 64)
        self.assertEqual(copied['sources'][1]['view']['reference_id'], 'r1')
        self.assertEqual(copied['sources'][3]['view'], {'kind': 'reference_image', 'reference_id': 'r2', 'source_video': video})
        self.assertFalse(copied['verified'])

        # Byte-identical views at two times cannot identify an unregistered reference's time.
        manifest['frames'].append({**frames[0], 'index': 4, 'source_frame_index': 51, 'image': 'repeated.png'})
        manifest['artifacts']['repeated.png'] = digest
        self.ws.path('evidence/reconstruction/manifest.json').write_text(json.dumps(manifest))
        save_packet(self.ws, claim, aliases, 'ambiguous')
        refs = read_packet(self.ws, 'ambiguous')['sources']
        self.assertEqual(refs[0]['view']['source_frame_index'], 50)
        self.assertEqual(refs[1]['view'], {'kind': 'reference_image'})

    def test_claim_requires_citations_and_explicit_limits_for_missing_views(self):
        cloud = 'evidence/cloud.ply'
        self.ws.path(cloud).write_text('ply')
        claim = {'objects': ['floor'], 'kind': 'measurement', 'finding': 'A plane fit is available.',
                 'use': 'Place a floor candidate.', 'check': 'Compare residuals across the visible footprint.'}
        with self.assertRaisesRegex(ValueError, 'missing_view'):
            save_packet(self.ws, claim, [cloud], 'floor')
        limited = {**claim, 'missing_view': 'The input is a cloud without a calibrated photo.'}
        with self.assertRaisesRegex(ValueError, 'source_paths.*packet.view'):
            save_packet(self.ws, {**claim, 'view': {'source_frame_index': 0, 'source_pts_seconds': 0}},
                        [cloud], 'floor')
        with self.assertRaises(ValueError):
            save_packet(self.ws, {**limited, 'check': ' '}, [cloud], 'floor')
        with self.assertRaises(ValueError):
            save_packet(self.ws, limited, ['evidence/absent.ply'], 'floor')
        save_packet(self.ws, limited, [cloud], 'floor')
        with self.assertRaisesRegex(ValueError, 'reason'):
            save_packet(self.ws, {**limited, 'kind': 'unknown'}, [cloud], 'floor', 1)
        self.assertEqual(read_packet(self.ws, 'floor')['revision'], 1)

    def test_recorded_check_follows_its_cited_artifact_and_exposes_stale_sources(self):
        photo = 'evidence/references/original.png'
        self.photo(photo, 'white')
        report = 'work/view-comparison.json'
        self.ws.path(report).write_text('{"round": 1}')
        claim = {'objects': ['column'], 'kind': 'observation', 'finding': 'The foreground column is on the right.',
                 'use': 'Keep its position.', 'check': 'Compare placement in the same camera.',
                 'check_result': {'outcome': 'consistent', 'detail': 'Both views place it on the right.',
                                  'evidence_path': report}}
        with self.assertRaisesRegex(ValueError, 'evidence_path'):
            save_packet(self.ws, claim, [photo], 'column-side')
        save_packet(self.ws, claim, [photo, report], 'column-side')
        self.assertEqual(read_packet(self.ws)['claims'][0]['check_outcome'], 'consistent')
        self.assertEqual(read_packet(self.ws, 'column-side')['source_issues'], [])
        self.ws.path(report).write_text('{"round": 2}')
        self.ws.path(photo).unlink()
        reopened = read_packet(self.ws, 'column-side')
        self.assertEqual(reopened['source_issues'], [{'path': photo, 'status': 'missing'}, {'path': report, 'status': 'changed'}])
        self.assertFalse(reopened['verified'])

    def test_concurrent_writers_preserve_independent_ids_and_detect_same_revision_conflicts(self):
        photo = 'evidence/source.png'
        self.photo(photo, 'white')
        self.ws.path('evidence/brief.json').write_text(json.dumps({'source': 'source.png'}))
        claim = {'objects': ['panel'], 'kind': 'observation', 'finding': 'An edge is visible.',
                 'use': 'Place the panel.', 'check': 'Reproject its outline.'}
        with ThreadPoolExecutor(max_workers=4) as pool:
            ids = ['left', 'right', 'top', 'bottom']
            jobs = [pool.submit(save_packet, self.ws, claim, [photo], key) for key in ids]
            self.assertEqual([job.result()['revision'] for job in jobs], [1] * len(ids))
            updates = [pool.submit(save_packet, self.ws, {**claim, 'finding': change}, [photo], 'left', 1, change)
                       for change in ['Partly hidden.', 'Edge visible throughout.']]
        self.assertCountEqual([row['claim_id'] for row in read_packet(self.ws)['claims']], ids)
        self.assertEqual(sum(job.exception() is None for job in updates), 1)
        self.assertIsInstance(next(job.exception() for job in updates if job.exception()), ValueError)
        self.assertEqual(read_packet(self.ws, 'left')['revision'], 2)
