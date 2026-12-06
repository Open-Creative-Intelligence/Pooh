"""Candidate-card checks for the saved articulated scene, independent of the modelling turn."""
import json
import os
from pathlib import Path
import subprocess
import tempfile

from spatial_harness.blender.blender_runtime import blender_command
from spatial_harness.paths import skill_root


def actor_core_issues(ws):
    blend = ws.path('work/scene.blend')
    checker = skill_root() / 'scripts/check_actor_cores.py'
    try:
        with tempfile.TemporaryDirectory(prefix='pooh-actor-cores-') as folder:
            report = Path(folder) / 'report.json'
            command = [*blender_command(os.getenv('BLENDER_BIN', 'blender')), '--disable-autoexec',
                       str(blend), '-t', '2', '--python-exit-code', '1', '--python', str(checker),
                       '--', str(report)]
            subprocess.run(command, timeout=120, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            data = json.loads(report.read_text())
    except (OSError, subprocess.SubprocessError, ValueError) as exc:
        return [{'type': 'actor_core_unverified', 'objects': [],
                 'text': f'人物间穿模尚未核实（{type(exc).__name__}）。请运行逐帧网格检查。'}]
    issues = data['issues']
    if names := data['unverified']:
        issues.append({'type': 'actor_core_unverified', 'objects': names,
                       'text': '以下人物缺少可辨认的头部或躯干网格，无法核实人物间穿模：' + '、'.join(names)})
    return issues
