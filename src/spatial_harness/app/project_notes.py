"""Project-owned notes and the immutable copy used by one generation round."""
import hashlib
import json
import threading
from uuid import uuid4

from .studio import atomic

LIMIT = 8000
SNAPSHOT = 'evidence/project-notes.md'
TITLE = '项目常驻说明（用户写的，适用于本项目所有轮次）'
_lock = threading.Lock()


def _current(root):
    path = root / 'notes.md'
    raw = path.read_bytes() if path.exists() else b''
    sha = hashlib.sha256(raw).hexdigest()
    log = root / 'logs/notes-history.json'
    history = json.loads(log.read_bytes()) if log.exists() else []
    # The text is authoritative. Finish the history entry if a save was interrupted after replacement.
    if path.exists() and (raw or history) and (not history or history[-1]['sha256'] != sha):
        history.append({'updated_at': path.stat().st_mtime, 'sha256': sha})
        atomic(log, history)
    return {'content': raw.decode('utf-8'), 'sha256': sha,
            'updated_at': history[-1]['updated_at'] if history else None}


def read(root):
    with _lock:
        return _current(root)


def save(root, content):
    if not isinstance(content, str) or len(content) > LIMIT:
        raise ValueError('项目说明须为不超过 8000 字的文本')
    with _lock:
        current = _current(root)
        if current['content'] != content:
            tmp = root / ('notes.' + uuid4().hex + '.tmp')
            try:
                tmp.write_bytes(content.encode('utf-8'))
                tmp.replace(root / 'notes.md')
            finally:
                tmp.unlink(missing_ok=True)
            current = _current(root)
        return current


def snapshot(root, round_root):
    notes = read(root)
    path = round_root / SNAPSHOT
    if not notes['content'].strip():
        path.unlink(missing_ok=True)  # a continuation may have copied the previous round's evidence
        return notes['sha256'], ''
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(notes['content'].encode('utf-8'))
    section = (f'{TITLE}\n本轮副本见 {SNAPSHOT}。与本轮请求冲突时以本轮请求为准。'
               '在报告中简述采用的项目说明和任何冲突。\n' + notes['content'])
    return notes['sha256'], '\n\n' + section
