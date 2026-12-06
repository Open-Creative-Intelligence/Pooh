"""Compare a saved job branch to its original video. Run on a copy: timeline audits write to branch/work.

    python scripts/validation/contact_sheet.py PROJECT/jobs/JOB/branch OUTPUT_DIR
"""
import argparse
from bisect import bisect_left
from collections import Counter
import hashlib
import json
import math
from pathlib import Path
import re
import sys

from PIL import Image, ImageDraw

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'src'))
from spatial_harness.core import Workspace
from spatial_harness.previs.previs_timeline import check as check_previs_timeline
from spatial_harness.scene.scene_sanity import glb_document


def sample_indices(frames, interval):
    if not math.isfinite(interval) or interval <= 0:
        raise ValueError('The sampling interval must be positive and finite')
    samples = sorted((f['source_pts_seconds'], f['source_frame_index']) for f in frames
                     if f.get('source_frame_index') is not None and f.get('source_pts_seconds') is not None)
    if not samples:
        raise ValueError('The reconstruction has no samples with original frame indices and PTS')
    times = [t for t, _ in samples]
    selected = {0, len(times) - 1}
    for step in range(1, math.ceil((times[-1] - times[0]) / interval)):
        target = times[0] + step * interval
        pos = bisect_left(times, target)
        selected.add(min((pos - 1, pos), key=lambda i: round(abs(times[i] - target), 9)))
    return [samples[i][1] for i in sorted(selected)]


def actor_metadata(doc):
    actors = {}

    def visit(index):
        node = doc['nodes'][index]
        extras = node.get('extras', {})
        if extras.get('pooh_actor'):
            actors[node['name']] = extras
        for child in node.get('children', []):
            visit(child)

    for root in doc['scenes'][doc.get('scene', 0)]['nodes']:
        visit(root)
    if not actors:
        raise ValueError('No pooh_actor roots in the exported scene')
    return actors


def source_track(root, meta, index, known):
    declared = meta.get('source_tracks')
    if declared:
        matches = set()
        for clause in str(declared).split(';'):
            span = re.fullmatch(r'\s*([^:\s]+)\s*:\s*(\d+)\s*[-–—]\s*(\d+)\s*', clause)
            if span and int(span[2]) <= index <= int(span[3]):
                matches.add(span[1])
        if isinstance(declared, str) and declared in known:
            matches.add(declared)
        return matches.pop() if len(matches) == 1 and matches <= known else None
    for key in (meta.get('pooh_pose_track'), meta.get('asset_id'), root.removesuffix('__carrier')):
        if key in known:
            return key
    return None


def follow_indices(meta):
    """Legacy exports kept only the most recent follow call, so other frames have unknown coverage."""
    history = meta.get('pooh_follow_source_indices')
    try:
        if history is not None:
            indices = json.loads(history)
            if isinstance(indices, list) and all(type(i) is int and i >= 0 for i in indices):
                return set(indices), 'partial_history' if meta.get('pooh_follow_history_partial') else 'actor_history'
        times = json.loads(meta.get('pooh_pose_times', 'null'))
        if isinstance(times, dict) and len(times) == meta.get('pooh_follow_frames', len(times)):
            return {int(i) for i in times}, 'last_call'
    except (ValueError, TypeError):
        pass
    return set(), 'unavailable'


def draw_sheet(ws, rows, path):
    # The audit pairs include their own header. Replace it with a legible label at the final size.
    with Image.open(ws.path(rows[0]['pair'])) as first:
        width = min(960, first.width)
        height = round((first.height - 22) * width / first.width)
    columns = min(2, len(rows))
    cell_height = height + 34
    sheet = Image.new('RGB', (columns * width, math.ceil(len(rows) / columns) * cell_height), '#222831')
    draw = ImageDraw.Draw(sheet)
    for i, row in enumerate(rows):
        x, y = i % columns * width, i // columns * cell_height
        for side, label in enumerate(('Original', 'Source camera / white model')):
            draw.text((x + side * width // 2 + 8, y + 7),
                      f"{label}   |   f{row['source_index']}   PTS {row['pts']:.3f} s", fill='white')
        with Image.open(ws.path(row['pair'])) as pair:
            pictures = pair.crop((0, 22, pair.width, pair.height))
            sheet.paste(pictures.resize((width, height), Image.Resampling.LANCZOS), (x, y + 34))
    sheet.save(path)


def generate(branch, output, interval=.5, frame_at_origin=0, follow_records=None):
    if not (branch / 'work/scene.blend').is_file():
        raise ValueError('Expected a candidate branch containing work/scene.blend')
    ws = Workspace(branch)
    manifest = json.loads(ws.path('evidence/reconstruction/manifest.json').read_bytes())
    with ws.path('work/scene.glb').open('rb') as stream:
        actors = actor_metadata(glb_document(stream))
        stream.seek(0)
        glb_digest = hashlib.file_digest(stream, 'sha256').hexdigest()
    indices = sample_indices(manifest['frames'], interval)
    known = {item['id'] for item in manifest['objects']}
    keys = {root: follow_indices(meta) for root, meta in actors.items()}
    part_evidence = {root: json.loads(meta.get('pooh_follow_part_evidence', '{}')) for root, meta in actors.items()}
    verified = None
    if follow_records:
        raw = follow_records.read_bytes()
        verified = json.loads(raw)
        if verified['glb_sha256'] != glb_digest:
            raise ValueError('Follow records belong to another candidate')
        for root, recorded in verified['actors'].items():
            if (root not in keys or not isinstance(recorded, list)
                    or not all(type(i) is int and i >= 0 for i in recorded)
                    or not keys[root][0].issubset(recorded)
                    or (keys[root][1] == 'actor_history' and keys[root][0] != set(recorded))):
                raise ValueError(f'Invalid verified follow history for {root}')
            keys[root] = set(recorded), 'verified_record'
    rows = []
    candidate_digest = None
    for index in indices:
        tracks = {root: source_track(root, meta, index, known) for root, meta in actors.items()}
        uses = Counter(tracks.values())
        confirmed = {root: tid for root, tid in tracks.items() if tid and uses[tid] == 1}
        people = []
        reports = []
        roots = list(actors)
        for start in range(0, len(roots), 32):
            group = roots[start:start + 32]
            report = check_previs_timeline(ws, group, {r: confirmed[r] for r in group if r in confirmed},
                                          index, index + 1, [index], frame_at_origin)
            if candidate_digest is not None and report['candidate_sha256'] != candidate_digest:
                raise ValueError('The saved candidate changed during the contact-sheet audit')
            candidate_digest = report['candidate_sha256']
            frame, = json.loads(ws.path(report['report']).read_bytes())['frames']
            beat, = json.loads(ws.path(report['beat_review']['report']).read_bytes())['beats']
            if report['camera_role'] != 'source_video' or not beat.get('pair'):
                raise ValueError(f"Original-camera pair unavailable at f{index}: {beat['status']}")
            reports.append(report['report'])
            for root in group:
                measurement = frame['source_matches'].get(root, {})
                recorded, basis = keys[root]
                followed = index in recorded
                if not followed and basis not in ('actor_history', 'verified_record'):
                    followed = None
                people.append({'actor': root, 'track': confirmed.get(root),
                               'visible_iou': measurement.get('visible_iou'),
                               'iou_status': ('track_unresolved' if root not in confirmed else
                                              frame['registration']['status'] if frame['registration']['status'] != 'matched'
                                              else 'no_source_mask' if not measurement else
                                              'empty_union' if measurement['visible_iou'] is None else 'measured'),
                               'followed': followed,
                               'follow_part_evidence': part_evidence[root].get(str(index)) if followed else None})
        rows.append({'source_index': index, 'pts': frame['pts'], 'pair': beat['pair'],
                     'audit_reports': reports, 'people': people})
    output.mkdir(parents=True, exist_ok=True)
    draw_sheet(ws, rows, output / 'contact-sheet.png')
    data = {'branch': str(ws.root), 'candidate_sha256': candidate_digest, 'glb_sha256': glb_digest,
            'source_sha256': report['source_sha256'], 'original_frames': report['original_frames'],
            'interval_seconds': interval, 'frame_at_origin': frame_at_origin,
            'follow_note': 'True = keyed by follow() at this original index. False = confirmed unkeyed. '
                           'Null = unavailable or incomplete historical records.',
            'follow_basis': {root: basis for root, (_, basis) in keys.items()},
            'part_evidence_note': 'mask_supported_2d means the driving joint projections lie in the person mask. '
                                  'Inferred parts use model or rig completion. existing_pose_prior identifies parts '
                                  'using an existing fitted pose. Null means no part receipt.',
            'follow_records': str(follow_records.resolve()) if verified is not None else None,
            'recorded_follow_counts': {root: len(k) if basis != 'unavailable' else None
                                       for root, (k, basis) in keys.items()},
            'frames': rows}
    (output / 'contact-sheet.json').write_text(json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False))
    return data


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('branch', type=Path)
    parser.add_argument('output', type=Path)
    parser.add_argument('--interval', type=float, default=.5)
    parser.add_argument('--frame-at-origin', type=float, default=0)
    parser.add_argument('--follow-records', type=Path,
                        help='Verified legacy history JSON with glb_sha256 and actors {root: [original indices]}')
    args = parser.parse_args()
    generate(args.branch, args.output, args.interval, args.frame_at_origin, args.follow_records)
