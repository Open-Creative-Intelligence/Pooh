"""Replay an accepted job's scripts on its starting scene in a fresh workbench Blender session.

    PYTHONPATH=src python scripts/replay_job.py <base scene.blend> <job branch folder> <blender> <out folder> <script.py>...

Scripts run in the given order from <job>/work; evidence (painted faces, feedback, skill copy) is copied from the job.
"""
import json, shutil, sys
from pathlib import Path
from spatial_harness.core import Workspace
from spatial_harness.blender.blender_session import request, stop
base, job, blender, out = Path(sys.argv[1]), Path(sys.argv[2]), sys.argv[3], Path(sys.argv[4])
scripts = sys.argv[5:]
if out.exists(): shutil.rmtree(out)
ws = Workspace(out)
shutil.copy2(base, ws.path('work/scene.blend'))
for name in ('evidence/painted-faces.json', 'evidence/feedback.json'):
    shutil.copy2(job / name, ws.path(name))
shutil.copytree(job / 'evidence/pooh-skill', ws.path('evidence/pooh-skill'))
try:
    assert request(ws, blender)['ok']
    for s in scripts:
        shutil.copy2(job / 'work' / s, ws.path('work/' + s))
        r = request(ws, blender, 'execute', script='work/' + s, render=False)
        print(s, 'ok' if r['ok'] else r.get('error', '')[-800:], 'changed:', len(sum((r.get('changes') or {}).values(), [])))
finally:
    stop(ws)
