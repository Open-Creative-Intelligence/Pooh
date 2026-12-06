"""After a sculpt request, check that every selected object visibly changed.

The sculpt helper (skills/pooh-world/scripts/sculpt_strokes.py) appends each stroke to work/sculpt-log.jsonl
with the object's total change since its first stroke in the job and its size. A request to sculpt passes when every
selected object changed by at least MIN_RATIO of its size, or was explicitly skipped with a reason. A token stroke
(e.g. 0.35 mm on a 13 cm palm) does not pass.
"""
import json
import re

LOG = 'work/sculpt-log.jsonl'
BASELINE = 'work/sculpt-baseline'
FINAL = 'work/sculpt-final.json'
MIN_RATIO = 0.02
# Refining a camera, performance or model does not imply native brush work.
SCULPT_WORDS = re.compile(r'雕刻|\bsculpt(?:ing)?\b', re.I)
SCULPT_OPT_OUT = re.compile(
    r'(?:不要|不用|无需|不必|别|不需要)\s*(?:再|进行|做)?\s*雕刻'
    r"|(?:do not|don't|no|without|skip|avoid)\s+(?:any\s+)?sculpt(?:ing)?\b", re.I)


def norm(name):
    """glTF/three.js names drop the dot of Blender's numbered names (Finger.004 -> Finger004)."""
    return re.sub(r'[^0-9a-z]', '', str(name).lower())


def reset(ws):
    """Start each job with an empty log so an earlier job's strokes never count."""
    import shutil
    for name in (LOG, FINAL):
        if ws.path(name).is_file(): ws.path(name).unlink()
    base = ws.path(BASELINE)
    if base.is_dir(): shutil.rmtree(base)


def _feedback(ws):
    path = ws.path('evidence/feedback.json')
    try:
        return json.loads(path.read_text()) if path.is_file() else {}
    except (OSError, ValueError):
        return {}


def requested(feedback):
    text = str(feedback.get('request') or str(feedback.get('instruction') or '').split('\n', 1)[0])
    return bool(SCULPT_WORDS.search(SCULPT_OPT_OUT.sub("", text)))


def selected(feedback):
    mark = feedback.get('mark') or {}
    names = {}
    for obj in mark.get('objects') or []:
        name = obj.get('blender_name') or obj.get('name')
        if name and obj.get('type', 'mesh') == 'mesh': names.setdefault(norm(name), name)
    for obj in (mark.get('surface_selection') or {}).get('objects') or []:
        name = obj.get('mesh_name') or obj.get('name')
        if name: names.setdefault(norm(name), name)
    return names


def read_log(ws):
    path = ws.path(LOG)
    entries = []
    if path.is_file():
        for line in path.read_text().splitlines():
            try: entries.append(json.loads(line))
            except ValueError: continue
    return entries


def check(ws, min_ratio=MIN_RATIO):
    """None when the request is not a sculpt request on selected objects; otherwise a report with 'passed'."""
    feedback = _feedback(ws)
    if not requested(feedback): return None
    names = selected(feedback)
    if not names: return None
    by_object = {}
    for e in read_log(ws):
        key = norm(e.get('object', ''))
        row = by_object.setdefault(key, {'strokes': 0, 'total': 0.0, 'size': None, 'skip': None})
        if e.get('skipped'):
            row['skip'] = e.get('reason') or 'skipped'
            continue
        row['strokes'] += 1
        row['total'] = max(row['total'], float(e.get('total_max_displacement') or 0.0))
        if e.get('size'): row['size'] = float(e['size'])
    # The worker measures the real final mesh after every script (work/sculpt-final.json); it wins over what the
    # strokes reported, so blending a stroke back afterwards does not pass.
    final = ws.path(FINAL)
    if final.is_file():
        try: measured = json.loads(final.read_text())
        except ValueError: measured = {}
        for obj, m in measured.items():
            row = by_object.get(norm(obj))
            if row is None or not isinstance(m, dict): continue
            if m.get('topology_changed') or m.get('missing'):
                row['total'] = 0.0; row['note'] = 'mesh replaced or topology changed after sculpting'
            elif 'total_max_displacement' in m:
                row['total'] = float(m['total_max_displacement'])
                if m.get('size'): row['size'] = float(m['size'])
    rows = []
    for key, name in names.items():
        row = by_object.get(key) or {'strokes': 0, 'total': 0.0, 'size': None, 'skip': None}
        need = (row['size'] or 0.0) * min_ratio
        if row['skip']: status = 'skipped'
        elif not row['strokes']: status = 'not_sculpted'
        elif row['total'] < need: status = 'too_small'
        else: status = 'ok'
        rows.append({'object': name, 'status': status, 'strokes': row['strokes'],
                     'total_mm': round(row['total'] * 1000, 2), 'needed_mm': round(need * 1000, 2),
                     'skip_reason': row['skip'], **({'note': row['note']} if row.get('note') else {})})
    failing = [r for r in rows if r['status'] in ('not_sculpted', 'too_small')]
    return {'passed': not failing, 'min_ratio': min_ratio, 'objects': rows, 'failing': failing}


def retry_message(report):
    lines = []
    for r in report['failing']:
        if r['status'] == 'not_sculpted':
            lines.append(f"- {r['object']}: no stroke from scripts/sculpt_strokes.py")
        else:
            lines.append(f"- {r['object']}: total change {r['total_mm']} mm after {r['strokes']} strokes; "
                         f"needs at least {r['needed_mm']} mm ({int(report['min_ratio'] * 100)} % of its size)")
    return ('Workbench sculpt check failed. The user asked to sculpt these selected objects, but they barely changed:\n'
            + '\n'.join(lines) +
            '\nContinue on the existing meshes with stroke() from evidence/pooh-skill/scripts/sculpt_strokes.py, '
            'following the organic order (large form, volume, then lines), comparing with the linked photo boxes. '
            'If an object was painted by accident and should stay as it is, call skip(name, reason) instead. '
            'Then re-export and report per object what changed.')


def summary_zh(report):
    parts = []
    for r in report['failing']:
        if r['status'] == 'not_sculpted':
            parts.append(f"{r['object']} 没有雕刻")
        else:
            parts.append(f"{r['object']} 只改变了 {r['total_mm']} mm（至少需要 {r['needed_mm']} mm）")
    return '雕刻检查未通过：' + '；'.join(parts)
