"""Save an approved workbench edit as an example for pooh-world.

    python scripts/save_example.py <job folder> <name> "<one-line note>" [--part hand]

<job folder> is runs/.../jobs/<job id> (or its branch/ folder). Copies the sculpt script(s), the stroke log and
before/after images into skills/pooh-world/examples/<name>/, writes example.md and adds an index row.
Only save results the user approved.
"""
import argparse
import json
import re
import shutil
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EXAMPLES = ROOT / 'skills/pooh-world/examples'
STROKE_LINE = re.compile(r'SCULPT (\S+) (.+?) moved (\d+) max ([0-9.]+)')


def small_copy(src, dest, size=1024):
    """Copy an image, shrinking it to at most `size` px when macOS sips is available."""
    shutil.copy2(src, dest)
    if shutil.which('sips'):
        subprocess.run(['sips', '-Z', str(size), str(dest)], capture_output=True)


def strokes(branch, sizes):
    log = branch / 'work/sculpt-log.jsonl'
    if log.is_file():
        return [json.loads(line) for line in log.read_text().splitlines() if line.strip()]
    rows = []  # older jobs: only the printed SCULPT lines
    stdout = branch / 'logs/blender-session/stdout.log'
    if stdout.is_file():
        for line in stdout.read_text(errors='replace').splitlines():
            m = STROKE_LINE.match(line)
            if m:
                rows.append({'object': m[1], 'brush': m[2], 'moved': int(m[3]), 'max_displacement': float(m[4]),
                             'size': sizes.get(re.sub(r'[^0-9a-z]', '', m[1].lower()))})
    return rows


def main():
    p = argparse.ArgumentParser()
    p.add_argument('job', type=Path)
    p.add_argument('name')
    p.add_argument('note')
    p.add_argument('--part', default='')
    args = p.parse_args()
    branch = args.job / 'branch' if (args.job / 'branch').is_dir() else args.job
    slug = re.sub(r'[^0-9a-z-]+', '-', args.name.lower()).strip('-')
    dest = EXAMPLES / slug
    if dest.exists():
        raise SystemExit(f'{dest} already exists')
    feedback = json.loads((branch / 'evidence/feedback.json').read_text())
    sizes = {re.sub(r'[^0-9a-z]', '', str(o.get('blender_name') or o.get('name')).lower()):
             max(b - a for a, b in zip(o['bounds']['min'], o['bounds']['max']))
             for o in (feedback.get('mark') or {}).get('objects', []) if o.get('bounds')}
    scripts = [s for s in sorted((branch / 'work').glob('*.py')) if 'sculpt_strokes' in s.read_text(errors='replace')]
    if not scripts:
        raise SystemExit('No script in this job used scripts/sculpt_strokes.py; nothing to save as a sculpt example')
    dest.mkdir(parents=True)
    with open(dest / 'sculpt.py', 'w') as out:
        for s in scripts:
            out.write(f'# --- {s.name}\n' + s.read_text() + '\n')
    rows = strokes(branch, sizes)
    (dest / 'strokes.jsonl').write_text(''.join(json.dumps(r, ensure_ascii=False) + '\n' for r in rows))
    for src, name in ((branch / 'evidence/marked.png', 'before.png'), (branch / 'work/inspection.png', 'after.png'),
                      (branch / 'work/scene.png', 'after-scene.png')):
        if src.is_file(): small_copy(src, dest / name)
    lines = [f'# {args.name}', '', args.note, '', f"Request: {feedback.get('request', '')}", '',
             '| Object | Brush | Radius | Radius / size | Strength | Direction | Change |', '| --- | --- | --- | --- | --- | --- | --- |']
    for r in rows:
        if r.get('skipped'):
            lines.append(f"| {r['object']} | skipped | | | | | {r.get('reason', '')} |"); continue
        size = r.get('size') or 0
        radius = r.get('radius_world')
        ratio = f'{radius / size:.2f}' if radius and size else ''
        change = r.get('total_max_displacement', r.get('max_displacement', 0))
        lines.append(f"| {r['object']} | {r.get('brush', '')} | {radius or ''} | {ratio} | {r.get('strength', '')} | "
                     f"{r.get('direction') or ''} | {change * 1000:.1f} mm |")
    images = [n for n in ('before.png', 'after.png', 'after-scene.png') if (dest / n).exists()]
    lines += ['', 'Images: ' + ', '.join(f'[{n}]({n})' for n in images), '', 'Script: [sculpt.py](sculpt.py)']
    (dest / 'example.md').write_text('\n'.join(lines) + '\n')
    with open(EXAMPLES / 'README.md', 'a') as index:
        index.write(f'| [{slug}]({slug}/example.md) | {args.part} | {args.note} |\n')
    print(f'Saved {dest.relative_to(ROOT)} ({len(rows)} strokes, {len(images)} images)')


if __name__ == '__main__':
    main()
