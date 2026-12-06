"""Run the browser import acceptance against the selected deployed site."""
import getpass
import json
import os
from pathlib import Path
import subprocess
import shutil
import sys


def run(source, out, url=None, native=False, mock=False, transitions=None):
    from platform_run import LOCAL_URL, SITE_JOB
    if not url and not all(shutil.which(name) for name in ('squeue', 'srun')):
        raise ValueError('Set POOH_PLATFORM_URL for a directly reachable workbench, or install Slurm client tools.')
    out.mkdir(parents=True, exist_ok=True)
    path = out/'run-record.json'
    path.touch(exist_ok=False)
    record = dict(status='running', fixture=str(source), native=native, simulated=mock)
    path.write_text(json.dumps(record, indent=2))
    rc = 1
    try:
        test = Path(__file__).resolve().parents[1]/'tests/browser_video_breakdown.py'
        command = [sys.executable,str(test),url or LOCAL_URL,str(source),str(out),str(int(native)),str(int(mock))]
        if transitions:
            command.append(str(transitions))
        if not url:
            ids = subprocess.check_output(['squeue','-h','-u',getpass.getuser(),'-n',SITE_JOB,
                                           '-t','RUNNING','-o','%i'],text=True).split()
            if len(ids)!=1:
                raise ValueError('Exactly one running site allocation is required')
            command = ['srun','--jobid='+ids[0],'--overlap','-N1','-n1',*command]
        rc = subprocess.run(command).returncode
    finally:
        record=json.loads(path.read_text())
        if record['status']=='running':
            record['status']='failed' if rc else 'done'
        path.write_text(json.dumps(record,ensure_ascii=False,indent=2))
        print(path,flush=True)
    return rc
