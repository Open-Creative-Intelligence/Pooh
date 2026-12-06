"""Model-authored project guidance; storage never invents evidence or judges fidelity."""
import os
import json
from pathlib import Path
from datetime import datetime, timezone

from .modeling_evidence import save_packet, sources

BASE = Path(__file__).parent / 'skills/scene-evidence/SKILL.md'

def folder(ws):
    root=ws.root.resolve()
    # A workbench job may retain learning even when its geometry is rolled back.
    if root.name=='branch' and root.parent.parent.name=='jobs':
        project=root.parent.parent.parent
        identity=project/'project.json'
        if identity.is_file() and json.loads(identity.read_text()).get('id')==project.name:
            root=project
    result=root/'evidence/skill-memory/scene-evidence'
    result.mkdir(parents=True,exist_ok=True)
    return result

def load(ws):
    files=sorted(folder(ws).glob('revision-*.json'))
    latest=json.loads(files[-1].read_text()) if files else {}
    return {'bootstrap_contract':BASE.read_text(), 'skill':latest.get('skill_markdown',''),
            'status':'learned_method_available' if latest.get('guidance','').strip() else 'needs_model_authored_method',
            'author_model':latest.get('author_model'), 'revision':latest.get('revision',0),
            'project_guidance':latest.get('guidance',''), 'last_review':latest.get('lesson'),
            'scope':'current project only; guidance is model-authored, not verified truth'}

def revise(ws,base_revision,guidance,lesson,result_paths):
    if not isinstance(guidance,str) or len(guidance)>12000 or not isinstance(lesson,str) or not 1<=len(lesson)<=3000:
        raise ValueError('Use bounded guidance and a concrete review')
    refs=sources(ws,result_paths);current=load(ws)
    if base_revision!=current['revision']:raise ValueError('Skill revision changed; reload before updating')
    revision=base_revision+1
    markdown=('---\nname: scene-evidence\ndescription: Project-scoped evidence curation learned from modeling outcomes.\n---\n\n'+guidance.strip()+'\n') if guidance.strip() else ''
    record={'skill_markdown':markdown,'author_model':os.getenv('SPATIAL_ACTIVE_MODEL') or 'unknown',
            'revision':revision,'parent_revision':base_revision,'guidance':guidance,'lesson':lesson,
            'results':refs,'workspace':str(ws.root),'created_at':datetime.now(timezone.utc).isoformat(),
            'model_authored':True,'verified':False,'changed':guidance!=current['project_guidance']}
    p=folder(ws)/('revision-%06d.json'%revision)
    with p.open('x') as f:json.dump(record,f,ensure_ascii=False,indent=2)
    if markdown:
        with p.with_suffix('.md').open('x') as f:f.write(markdown)
    return {'revision':revision,'changed':record['changed'],'verified':False,'scope':'project'}
