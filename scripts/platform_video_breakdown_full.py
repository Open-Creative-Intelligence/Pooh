"""Organize a full private test video in a fresh project through the deployed workbench."""
import json
from pathlib import Path
import time
from urllib.request import Request, urlopen

from platform_run import Platform, empty_scene


def run(source, out, url, *, require_scenes=False):
    out.mkdir(parents=True, exist_ok=False)
    journal = out / 'run-record.json'
    record = dict(status='running', stage='bootstrap', source=source.name, model='gpt-6.2-astra',
                  effort='medium', started_at=time.time())

    def save(**extra):
        record.update(extra)
        temp = journal.with_suffix('.tmp')
        temp.write_text(json.dumps(record, ensure_ascii=False, indent=2))
        temp.replace(journal)

    def snapshot(doc, name):
        (out / name).write_text(json.dumps(doc, ensure_ascii=False, indent=2))

    save()
    platform = Platform(url)
    try:
        platform.bootstrap()
        boot = platform.call('/api/bootstrap')
        if not boot.get('execution_enabled') or not boot.get('video_breakdown_enabled'):
            raise RuntimeError('The deployed site does not advertise executable video breakdown')
        connection = platform.call('/api/codex/connection')
        if not connection.get('connected') or connection.get('busy'):
            raise RuntimeError('A connected, idle Codex slot is required')
        models = platform.call('/api/codex/models').get('models', [])
        model = next((m for m in models if m['model']==record['model']),None)
        if not model or not model['supports_images'] or record['effort'] not in model['reasoning_efforts']:
            raise RuntimeError('The connected account does not offer the configured vision model and effort')
        project = platform.call('/api/projects', empty_scene(), headers={
            'Content-Type':'application/octet-stream','x-filename':'import-start.glb',
            'x-title':'Private%20video%20breakdown%20acceptance'})
        pid = project['id']
        save(stage='upload', project_id=pid)
        with source.open('rb') as media:
            request = Request(f'{url}/api/projects/{pid}/videos', data=media, method='POST', headers={
                'x-workbench-token':platform.token, 'Content-Type':'application/octet-stream',
                'Content-Length':str(source.stat().st_size), 'x-filename':'test-episode.mp4'})
            with urlopen(request, timeout=300) as response:
                uploaded = json.load(response)
        root = f'/api/projects/{pid}/videos/{uploaded["id"]}'
        save(stage='local inspection', video_id=uploaded['id'])
        initial = platform.call(root+'/inspection', {})
        if (initial.get('detector_version',0)<2 or initial['settings']['threshold']!=.20
                or initial['agent']['model']!=record['model'] or initial['agent']['effort']!=record['effort']):
            raise RuntimeError('The live workbench did not apply the expected detector and organizer defaults')
        snapshot(initial,'local.json')
        batch_count = len(initial['batches'])
        scene_plan=initial.get('scene_plan')
        if require_scenes and (not scene_plan or initial.get('feature_backend')!='squeezenet1.1-cpu'):
            raise RuntimeError('The live workbench did not prepare scene-level units with CPU pretrained features')
        unit='scene' if scene_plan else 'shot'
        save(stage='ready for organizer', shots=len(initial['shots']), batch_count=batch_count,
             inspection_seconds=initial['elapsed_seconds'], location_estimate=initial['locations'],
             unit=unit, scene_count=len(scene_plan) if scene_plan else None)
        platform.call(root+'/breakdown', {'action':'open','agent':True,'language':'zh'})
        start = time.monotonic()
        save(stage='organizing')
        last = None
        while True:
            doc = platform.call(root+'/inspection')
            batches = [
                {k:b[k] for k in ('start','stop','state','unit','model','effort','model_seconds','seconds','error','attempts') if k in b}
                for b in doc['batches']]
            counts = {}
            for b in batches:
                counts[b['state']] = counts.get(b['state'], 0)+1
            complete=[b for b in batches if b['state']=='done']
            reviewed=sum(b['stop']-b['start'] for b in complete)
            total_done=(sum(s['last_shot']-s['first_shot']+1 for b in complete
                            for s in scene_plan[b['start']:b['stop']]) if scene_plan else reviewed)
            if batches!=last:
                save(done_shots=total_done, done_scenes=reviewed if scene_plan else None,
                     batches=batches, counts=counts, organizer_wall_seconds=round(time.monotonic()-start,2))
                if scene_plan:
                    print(f'{reviewed}/{len(scene_plan)} scenes ({total_done}/{len(doc["shots"])} shots): {counts}',flush=True)
                else:
                    print(f'{total_done}/{len(doc["shots"])} shots: {counts}',flush=True)
                last = batches
                snapshot(doc,'latest.json')
            if not (counts.get('pending') or counts.get('running')):
                status='done' if not counts.get('failed') else 'partial'
                save(status=status,stage='complete' if status=='done' else 'batch failures retained')
                return 0 if status=='done' else 1
            if doc['paused'] and not counts.get('running'):
                raise RuntimeError('The organizer paused or the site restarted')
            if any(b.get('model',record['model'])!=record['model'] or
                   b.get('effort',record['effort'])!=record['effort'] for b in batches):
                raise RuntimeError('Runtime model/effort drifted from the acceptance defaults')
            if time.monotonic()-start > batch_count*(initial['agent']['timeout_seconds']+180):
                raise TimeoutError('The whole-episode run reached its driver tracking limit')
            time.sleep(5)
    except Exception as exc:
        save(status='failed',error=str(exc))
        raise
    finally:
        print(journal,flush=True)
