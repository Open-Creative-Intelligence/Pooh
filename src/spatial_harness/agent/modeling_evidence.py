"""Branch-local modeling conclusions and their cited views, inherited with work/."""
import fcntl
import hashlib
import json
from pathlib import Path
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from .edit_context import read, write


PACKET_PATH = 'work/modeling-evidence.json'
Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]


class RecordedCheck(BaseModel):
    model_config = ConfigDict(extra='forbid')
    outcome: Literal['consistent', 'discrepancy', 'inconclusive']
    detail: Text
    evidence_path: Text


class Claim(BaseModel):
    model_config = ConfigDict(extra='forbid')
    objects: Annotated[list[Text], Field(min_length=1)]
    kind: Literal['observation', 'measurement', 'inference', 'hypothesis', 'unknown']
    finding: Text
    use: Text
    check: Text
    check_result: RecordedCheck | None = None
    missing_view: Text | None = None


def file_hash(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def sources(ws, paths):
    if not isinstance(paths, list) or not 1 <= len(paths) <= 20:
        raise ValueError('Cite 1–20 source or result files')
    result = []
    for name in paths:
        path = Path(name) if isinstance(name, str) else Path()
        if not path.parts or path.parts[0] not in {'work', 'evidence', 'logs'} or '..' in path.parts:
            raise ValueError('Cite workspace evidence, work or logs paths')
        resolved = ws.path(str(path))
        relative = resolved.relative_to(ws.root)
        if (not relative.parts or relative.parts[0] not in {'work', 'evidence', 'logs'}
                or any(term in n.lower() for n in (name, str(relative))
                       for term in ('runtime', 'credential', 'secret', 'token'))):
            raise ValueError('Runtime and credential files cannot be cited')
        if not resolved.is_file():
            raise ValueError(f'Citation file missing: {path}')
        result.append({'path': str(path), 'sha256': file_hash(resolved)})
    return result


def frame_view(manifest, frame):
    kind = manifest.get('source_kind') or 'unknown'
    view = {'kind': kind, 'bundle_index': frame['index'], 'image_path': 'evidence/reconstruction/' + frame['image']}
    has_video_time = manifest.get('time_basis') == 'video_seconds' or 'source_pts_seconds' in frame
    if kind == 'video' or (kind == 'unknown' and has_video_time):
        view.update({k: frame[k] for k in ('source_frame_index', 'source_pts_seconds', 'time_seconds') if k in frame})
        if manifest.get('source_video_sha256'):
            view['source_video_sha256'] = manifest['source_video_sha256']
    return view


def attach_views(ws, refs):
    """Identify original views, including the workbench's byte-for-byte reference copies."""
    manifest = read(ws, 'evidence/reconstruction/manifest.json', {})
    frames = [f for f in manifest.get('frames', []) if f.get('image') and 'index' in f]
    by_path = {'evidence/reconstruction/' + f['image']: f for f in frames}
    by_index = {f['index']: f for f in frames}
    image_hashes = manifest.get('artifacts', {})
    by_hash = {}
    for frame in frames:
        digest = image_hashes.get(frame['image'])
        if digest:
            by_hash.setdefault(digest, []).append(frame)
    registered = read(ws, 'evidence/feedback.json', {}).get('references', [])
    extracted = read(ws, 'logs/video-frames.json', [])
    records = {record['path']: record for record in [*registered, *extracted] if record.get('path')}
    source = read(ws, 'evidence/brief.json', {}).get('source')
    declared = Path(source) if isinstance(source, str) else None
    if declared and declared.parts[:1] != ('evidence',):
        declared = Path('evidence') / declared
    for ref in refs:
        path = Path(ref['path'])
        record = records.get(ref['path'], {})
        frame = by_path.get(ref['path'])
        is_reference = (path.parts[0] == 'evidence' and path.suffix.lower() in {'.png', '.jpg', '.jpeg', '.webp'}
                        and (bool(record) or path == declared or path.parent == Path('evidence/references')))
        if frame is None and is_reference:
            frame = by_index.get(record.get('reconstruction_frame'))
            matches = by_hash.get(ref['sha256'], [])
            if frame is None and not record.get('source_video') and len(matches) == 1:
                frame = matches[0]
        if frame is not None:
            digest = image_hashes.get(frame['image'])
            if digest and digest != ref['sha256']:
                raise ValueError(f'Cited image differs from the recorded reconstruction frame at {path}')
            view = frame_view(manifest, frame)
        elif is_reference:
            view = {'kind': 'reference_image'}
        else:
            continue
        if record.get('id'):
            view['reference_id'] = record['id']
        if record.get('source_video'):
            view['source_video'] = record['source_video']
        ref['view'] = view


def document(ws):
    return read(ws, PACKET_PATH, {'schema': 'modeling-evidence-v1', 'model_authored': True,
                                  'verified': False, 'packet': {}, 'sources': []})


def read_packet(ws, claim_id=None, include_history=False):
    data = document(ws)
    claims = data.get('claims', {})
    if claim_id is not None:
        if claim_id not in claims:
            raise ValueError('Unknown claim ID. Read the current claim list.')
        versions = claims[claim_id]
        result = {'claim_id': claim_id, 'verified': False, **versions[-1]}
        issues = []
        for source in result['sources']:
            path = ws.path(source['path'])
            if not path.is_file():
                issues.append({'path': source['path'], 'status': 'missing'})
            elif file_hash(path) != source['sha256']:
                issues.append({'path': source['path'], 'status': 'changed'})
        result['source_issues'] = issues
        if include_history:
            result['history'] = versions[:-1]
        return result
    result = {key: data[key] for key in ('packet', 'sources', 'verified')}
    fields = ('revision', 'objects', 'kind', 'finding', 'use', 'check')
    result['claims'] = []
    for key, versions in claims.items():
        latest = versions[-1]
        result['claims'].append({'claim_id': key, **{k: latest[k] for k in fields},
                                 'check_outcome': latest.get('check_result', {}).get('outcome', 'pending')})
    if include_history:
        result['previous_packets'] = data.get('previous_packets', [])
    return result


def save_packet(ws, packet, source_paths, claim_id=None, base_revision=None, reason=None):
    if not isinstance(packet, dict) or len(json.dumps(packet)) > 24000:
        raise ValueError('Use a compact evidence packet')
    refs = sources(ws, source_paths)
    result = {'path': PACKET_PATH, 'verified': False}
    if claim_id is None:
        if base_revision is not None or reason is not None:
            raise ValueError('Supply the claim ID for a correction')
    else:
        if not isinstance(claim_id, str) or not claim_id.strip() or claim_id != claim_id.strip():
            raise ValueError('Use a stable, nonempty claim ID')
        base_revision = 0 if base_revision is None else base_revision
        if type(base_revision) is not int or base_revision < 0:
            raise ValueError('Invalid base revision')
        if 'view' in packet:
            raise ValueError('Put the frame or photo path in source_paths and omit packet.view. Its frame index '
                             'and PTS are derived from the citation. For an unavailable view, use missing_view.')
        claim = Claim.model_validate(packet).model_dump(exclude_none=True)
        if claim.get('check_result') and claim['check_result']['evidence_path'] not in {ref['path'] for ref in refs}:
            raise ValueError('Include the check result evidence_path in source_paths')
        attach_views(ws, refs)
        if not any('view' in ref for ref in refs) and not claim.get('missing_view'):
            raise ValueError('Cite the source frame or photo, or explain the unavailable view in missing_view')
        entry = {**claim, 'sources': refs, 'reason': reason}

    # Different tool sessions can write separate conclusions in the same branch.
    with ws.path('logs/modeling-evidence.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        data = document(ws)
        if claim_id is None:
            if data['packet'] == packet and data['sources'] == refs:
                return result
            if data['packet'] or data['sources']:
                data.setdefault('previous_packets', []).append({'packet': data['packet'], 'sources': data['sources']})
            data.update(packet=packet, sources=refs)
        else:
            versions = data.setdefault('claims', {}).setdefault(claim_id, [])
            revision = len(versions)
            result.update(claim_id=claim_id, revision=revision)
            if versions and base_revision in (revision - 1, revision) and versions[-1] == {**entry, 'revision': revision}:
                return result
            if base_revision != revision:
                raise ValueError(f'Claim {claim_id} is at revision {revision}. Read it before correcting.')
            if revision and (not isinstance(reason, str) or not reason.strip()):
                raise ValueError('Give the reason for revising this conclusion')
            result['revision'] = revision + 1
            versions.append({**entry, 'revision': revision + 1})
        write(ws, PACKET_PATH, data)
    return result
