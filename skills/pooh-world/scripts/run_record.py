"""Freeze a skill/run recipe and append verifiable outcomes; never execute tools."""
import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import shutil
import uuid
import importlib.util

def validate_repair(payload):
    spec = importlib.util.spec_from_file_location("pooh_repair_evidence", Path(__file__).with_name("repair_evidence.py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.validate_repair(payload)



def digest(path):
    sha = hashlib.sha256()
    with Path(path).open('rb') as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b''):
            sha.update(chunk)
    return sha.hexdigest()


def now():
    return datetime.now(timezone.utc).isoformat()


def file_record(path):
    p = Path(path).resolve(strict=True)
    if not p.is_file():
        raise ValueError('Expected an explicit file: ' + str(p))
    return {'path': str(p), 'sha256': digest(p), 'bytes': p.stat().st_size}


def snapshot_file(source, target, root):
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(source, target)
    return {'snapshot': str(target.relative_to(root)), 'sha256': digest(target)}


def initialize(output, mode, inputs, implementations=(), config=None, skill=None):
    root = Path(output).resolve()
    skill = Path(skill or Path(__file__).resolve().parents[1]).resolve()
    if root == skill or skill in root.parents:
        raise ValueError('Run output must be outside the Skill directory')
    sources = [file_record(p) for p in inputs]
    implementation_rows = [file_record(p) for p in implementations]
    configuration = file_record(config) if config else None
    if config:
        json.loads(Path(config).read_text())
    root.mkdir(parents=True, exist_ok=False)
    frozen = []
    # Explicit file types only; do not copy caches, environments or user artifacts.
    for source in sorted(skill.rglob('*')):
        relative = source.relative_to(skill)
        if '__pycache__' in relative.parts or source.suffix not in {'.md', '.py', '.yaml', '.json'}:
            continue
        if source.is_file():
            frozen.append(snapshot_file(source, root/'skill-snapshot'/relative, root))
    for index, row in enumerate(implementation_rows):
        frozen_row = snapshot_file(row['path'], root/'implementation-snapshot'/str(index)/Path(row['path']).name, root)
        if frozen_row['sha256'] != row['sha256']:
            raise ValueError('Implementation changed during snapshot')
        row.update(snapshot=frozen_row['snapshot'])
        frozen.append(frozen_row)
    if configuration:
        row = snapshot_file(configuration['path'], root/'public-config.json', root)
        if row['sha256'] != configuration['sha256']:
            raise ValueError('Configuration changed during snapshot')
        frozen.append(row)
    record = {'schema': 'pooh-skill-run-v1', 'id': uuid.uuid4().hex,
              'created_at': now(), 'mode': mode, 'status': 'planned',
              'inputs': sources, 'implementations': implementation_rows,
              'configuration': configuration, 'snapshots': frozen,
              'execution_started': False, 'quality_accepted': False,
              'scope': 'Recorded files only; package/model/driver versions belong in public config. Missing dependencies are not automatically captured.'}
    (root/'run.json').write_text(json.dumps(record, ensure_ascii=False, indent=2))
    (root/'events').mkdir()
    return record


def record_event(root, event_path):
    root = Path(root)
    json.loads((root/'run.json').read_text())
    event = json.loads(Path(event_path).read_text())
    if not isinstance(event.get('stage'), str) or not event['stage'].strip():
        raise ValueError('Event needs a stage')
    if event.get('status') not in {'planned', 'running', 'generated', 'checked', 'failed', 'blocked'}:
        raise ValueError('Invalid event status')
    extra_paths = []
    repair_check = None
    if event['stage'] == 'geometry_repair' or 'repair' in event:
        repair_check, extra_paths = validate_repair(event.get('repair'))
        expected = {'proposed': 'planned', 'executed': 'generated',
                    'reviewed_improved': 'checked', 'reviewed_rejected': 'checked'}[repair_check['phase']]
        if event['status'] != expected:
            raise ValueError('Event status disagrees with repair phase')
    artifact_records = [file_record(p) for p in dict.fromkeys([*event.get('artifacts', []), *extra_paths])]
    entry = {**event, 'recorded_at': now(), 'artifact_records': artifact_records}
    if repair_check is not None:
        entry['repair_check'] = repair_check
    path = root/'events'/(datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%f')+'-'+uuid.uuid4().hex+'.json')
    with path.open('x') as stream:
        json.dump(entry, stream, ensure_ascii=False, indent=2)
    return {'event': str(path)}


def verify(root):
    root = Path(root).resolve()
    record = json.loads((root/'run.json').read_text())
    failures = []
    checked = 0
    pairs = [(Path(row['path']), row['sha256']) for row in record['inputs']]
    for row in record['snapshots']:
        p = (root/row['snapshot']).resolve()
        if root not in p.parents:
            raise ValueError('Snapshot path escapes run directory')
        pairs.append((p, row['sha256']))
    for path in sorted((root/'events').glob('*.json')):
        event = json.loads(path.read_text())
        pairs.extend((Path(row['path']), row['sha256']) for row in event.get('artifact_records', []))
    for path, expected in pairs:
        checked += 1
        if not path.is_file():
            failures.append({'path': str(path), 'reason': 'missing'})
        elif digest(path) != expected:
            failures.append({'path': str(path), 'reason': 'hash_mismatch'})
    return {'pass': not failures, 'checked_files': checked, 'failures': failures,
            'scope': 'File integrity only; no claim of visual quality or reproducible model output'}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest='command', required=True)
    init = commands.add_parser('init')
    init.add_argument('--output', required=True)
    init.add_argument('--mode', choices=['generate', 'edit', 'refine', 'compare', 'video'], required=True)
    init.add_argument('--input', action='append', required=True)
    init.add_argument('--implementation', action='append', default=[])
    init.add_argument('--config')
    event = commands.add_parser('record')
    event.add_argument('--run', required=True)
    event.add_argument('--event', required=True)
    check = commands.add_parser('verify')
    check.add_argument('--run', required=True)
    args = parser.parse_args()
    if args.command == 'init':
        result = initialize(args.output, args.mode, args.input, args.implementation, args.config)
        print(json.dumps({'id': result['id'], 'status': result['status'], 'run': args.output}))
    elif args.command == 'record':
        print(json.dumps(record_event(args.run, args.event)))
    else:
        result = verify(args.run)
        print(json.dumps(result, ensure_ascii=False, indent=2))
        if not result['pass']:
            raise SystemExit(1)


if __name__ == '__main__':
    main()
