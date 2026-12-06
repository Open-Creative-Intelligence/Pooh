"""Display-only blocks validation on newly imported copies of existing projects."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
from urllib.parse import quote


def run(out, url, Platform, sources):
    if not url:
        raise ValueError('--blocks-project requires POOH_PLATFORM_URL')
    root = Path(os.environ['SPATIAL_NEW_PROJECT_STORAGE']).resolve()
    out.mkdir(parents=True, exist_ok=True)
    record_path = out / 'run-record.json'
    record_path.touch(exist_ok=False)
    record = dict(status='running', stage='copies', cases=[])
    def save():
        record_path.write_text(json.dumps(record, ensure_ascii=False, indent=2))
    save()
    try:
        api = Platform(url)
        api.bootstrap()
        if api.call('/api/codex/connection')['busy']:
            raise RuntimeError('Site busy; no validation project created')
        for source in sources:
            source = Path(source).resolve()
            project = json.loads((source/'project.json').read_text())
            model = (source/project['model']).resolve()
            raw = model.read_bytes()
            digest = hashlib.sha256(raw).hexdigest()
            fresh = api.call('/api/projects', raw, headers={'Content-Type':'application/octet-stream', 'x-title':quote('体块验收副本 · '+project['title']), 'x-filename':'scene.glb'})
            dest = root/fresh['id']
            if not (dest/'project.json').is_file() or dest.resolve()==source:
                raise RuntimeError('Fresh destination not found')
            for rel in ['work/appearance-observations.json','work/scene-index.json','work/scene-understanding.json','work/camera-timeline.json','evidence/studio/previs-stage.json']:
                if (source/rel).is_file():
                    (dest/rel).parent.mkdir(parents=True,exist_ok=True)
                    shutil.copy2(source/rel,dest/rel)
            case=dict(source=str(source),source_model_sha256=digest,project_id=fresh['id'])
            record['cases'].append(case);save()
            case_dir=out/fresh['id'];case_dir.mkdir()
            subprocess.run([os.environ.get('NODE_BIN','node'),str(Path(__file__).resolve().parents[1]/'tests/browser_blocks.cjs'),url,fresh['id'],str(case_dir)],check=True)
            case.update(json.loads((case_dir/'browser-result.json').read_text()))
            if hashlib.sha256(model.read_bytes()).hexdigest()!=digest:
                raise RuntimeError('Source changed during validation; inspect before proceeding')
            save()
        record.update(status='done',stage='complete')
    except BaseException as exc:
        record.update(status='interrupted' if isinstance(exc,KeyboardInterrupt) else 'failed',error=str(exc));save();raise
    save();print(record_path)
    return 0
