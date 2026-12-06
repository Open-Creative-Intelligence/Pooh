"""Deployed canvas UI smoke; model review/generation are explicit browser test doubles."""
import getpass,json,os,re,shutil,subprocess,sys
from pathlib import Path
from urllib.parse import quote

def run(project,out,url,consistency=False,quick_edit=False,native=False,resume=None,timeline=False,frame_list=False,object_binding=False,animation_keyframes=False):
    from platform_run import Platform,Slurm,exchange,LOCAL_URL,SITE_JOB,PROJECTS,read_json,empty_scene
    if not url and not all(shutil.which(name) for name in ('squeue', 'srun')):
        raise ValueError('Set POOH_PLATFORM_URL for a directly reachable workbench, or install Slurm client tools.')
    if not re.fullmatch('[a-f0-9]{32}',project):raise ValueError('Invalid project ID')
    if (consistency or quick_edit) and not os.environ.get('POOH_TEST_OBJECT_LABEL','').strip():
        raise ValueError('Set POOH_TEST_OBJECT_LABEL to a unique visible object in the fixture')
    if quick_edit and native and not os.environ.get('POOH_TEST_PERSON_LABEL','').strip():
        raise ValueError('Set POOH_TEST_PERSON_LABEL for the native expression-edit case')
    root=Path(os.environ.get('SPATIAL_NEW_PROJECT_STORAGE',PROJECTS))
    out.mkdir(parents=True,exist_ok=True);path=out/'run-record.json';path.touch(exist_ok=False)
    record=dict(quick_edit_native=native,status='running',source_project=project,stage='bootstrap',generation='three native image calls, adoption only on fresh copy' if consistency else 'browser test double; no paid model calls',cases=[])
    def save():path.write_text(json.dumps(record,ensure_ascii=False,indent=2))
    save()
    try:
        api=Platform(url or LOCAL_URL,exchange if url else Slurm());api.bootstrap()
        if resume:
            prior=read_json(resume)
            if not quick_edit or not native or any(c.get('status')!='candidate_available' for c in prior.get('cases',[])):raise ValueError('Resume only after successful retained edits; never retry a submitted failure')
            fresh=prior['project_id'];record.update(cases=prior['cases'],resumed_from=str(resume),resume=True)
        else:
            fresh=api.call('/api/projects',empty_scene(),headers={'Content-Type':'application/octet-stream','x-title':quote('AI 画布验收 · '+read_json(root/project/'project.json')['title']),'x-filename':'copy.glb'})['id']
        record.update(project_id=fresh,stage='browser');save()
        runner=[sys.executable,str(Path(__file__).resolve().parents[1]/('tests/browser_animation_keyframes.py' if animation_keyframes else 'tests/browser_object_binding.py' if object_binding else 'tests/browser_frame_list.py' if frame_list else 'tests/browser_timeline_view.py' if timeline else 'tests/browser_view_image_quick_edit.py' if quick_edit else 'tests/browser_view_image_consistency.py' if consistency else 'tests/browser_view_image_canvas.py')),url or LOCAL_URL,str(root/project),str(root/fresh),str(out)]
        if not url:
            ids=subprocess.check_output(['squeue','-h','-u',getpass.getuser(),'-n',SITE_JOB,'-t','RUNNING','-o','%i'],text=True).split()
            if len(ids)!=1:raise RuntimeError('Site allocation changed')
            runner=['srun','--jobid='+ids[0],'--overlap','-N1','-n1',*runner]
        if quick_edit and native:runner.append('--native')
        result=subprocess.run(runner);record=read_json(path)
        if result.returncode:raise RuntimeError(record.get('error','Canvas browser failed'))
        record.update(status='done',stage='complete')
    except BaseException as exc:
        record.update(status='failed',error=str(exc));save();raise
    save();print(path);return 0
