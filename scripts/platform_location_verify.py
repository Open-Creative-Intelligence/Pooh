"""Run the location GPU acceptance from an existing source breakdown, retaining its grouping."""
from collections import Counter
import json
import time

from platform_run import Platform


def run(pid, vid, out, url):
    if not url:
        raise ValueError('Set POOH_PLATFORM_URL to a directly reachable workbench with the experiment enabled.')
    out.mkdir(parents=True,exist_ok=False)
    journal=out/'run-record.json'
    record=dict(status='running',source_project=pid,video_id=vid,started_at=time.time())
    def save(**changes):
        record.update(changes)
        temp=journal.with_suffix('.tmp')
        temp.write_text(json.dumps(record,indent=2,ensure_ascii=False))
        temp.replace(journal)
    save()
    try:
        p=Platform(url)
        p.bootstrap()
        base=f'/api/projects/{pid}/videos/{vid}'
        doc=p.call(base+'/inspection')
        group,n=Counter(s['group'] for s in doc['scenes']).most_common(1)[0]
        ids=[s['id'] for s in doc['shots'] if s['group']==group]
        for _ in range(60):
            gpu=p.call('/api/gpu')
            if gpu.get('state')!='checking':
                break
            time.sleep(2)
        if gpu.get('state')!='ready':
            raise ValueError('GPU unavailable: '+str(gpu.get('reason')))
        job=p.call(base+'/location-verification',dict(ids=ids,compare=True))
        child=job['project_id']
        save(project_id=child,group=group,scenes=n,shots=len(ids))
        target=f'/api/projects/{child}'
        for _ in range(1200):
            job=p.call(target+'/files/evidence/location-verification/status.json')
            if job['state'] not in ('queued','running'):
                break
            time.sleep(3)
        if job['state']!='done':
            raise ValueError(job)
        result=p.call(target+'/files/evidence/location-verification/result.json')
        stage=p.call(target+'/previs-stage')['document']
        located=[s['id'] for s in result['shots'] if s['status']=='located']
        if [c['id'] for c in stage['cameras']] != [f'location-shot-{i}' for i in located]:
            raise ValueError('Director shot inventory disagrees with verified geometry')
        parent=p.call(base+'/inspection')
        if [s['group'] for s in doc['shots']] != [s['group'] for s in parent['shots']]:
            raise ValueError('Source grouping changed during verification')
        for name,data in [('result',result),('stage',stage),('sampling',p.call(target+'/files/evidence/location-verification/sampling.json'))]:
            (out/(name+'.json')).write_text(json.dumps(data,ensure_ascii=False,indent=2))
        save(status='done',gpu_seconds=result['gpu_seconds'],elapsed_seconds=result['elapsed_seconds'],
             located=len(located),frames=len(result['frames']),candidate=result['candidate'])
        return 0
    except Exception as exc:
        save(status='failed',error=str(exc))
        raise
