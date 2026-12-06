"""Set up the 3D prior models on a machine that has an NVIDIA GPU, from the workbench.

Everything goes under runtime/gpu/ (git-ignored): a Python venv, the pinned model code and the weights.
Nothing is installed system-wide. Components:

  env        venv + PyTorch (CUDA) + SAM 3 code at a pinned commit
  sam3       SAM 3 weights (gated: the user requests access on Hugging Face and pastes a token)
  vggt       VGGT-Omega code + weights (gated, noncommercial research licence: the user confirms it applies)

Hugging Face tokens are passed to the download process through its environment only and never written
to disk. Pinned sources ship alongside this module in gpu_sources.json.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path

from spatial_harness.paths import PROJECT_ROOT

ROOT = PROJECT_ROOT / 'runtime' / 'gpu'
SOURCES = Path(__file__).with_name('gpu_sources.json')
COMPONENTS = ('env', 'sam3', 'vggt')


def hardware(run=subprocess.run):
    """NVIDIA GPUs with a working driver, e.g. [{'name': 'NVIDIA RTX 4090', 'memory_gb': 24}]; [] if none."""
    if not shutil.which('nvidia-smi'):
        return []
    try:
        out = run(['nvidia-smi', '--query-gpu=name,memory.total', '--format=csv,noheader,nounits'],
                  capture_output=True, text=True, timeout=15)
    except (OSError, subprocess.TimeoutExpired):
        return []
    if out.returncode != 0:
        return []
    gpus = []
    for line in out.stdout.strip().splitlines():
        name, _, mem = line.rpartition(',')
        try:
            gpus.append({'name': name.strip(), 'memory_gb': round(int(mem.strip()) / 1024)})
        except ValueError:
            continue
    return gpus


def sources():
    return json.loads(SOURCES.read_text())


class Layout:
    def __init__(self, root=ROOT):
        self.root = Path(root)
        self.venv = self.root / 'venv'
        self.code = self.root / 'src'
        self.weights = self.root / 'weights'

    @property
    def python(self):
        return self.venv / ('Scripts/python.exe' if sys.platform == 'win32' else 'bin/python')

    def marker(self, component):
        return self.root / f'.{component}-ready'

    def weight(self, component):
        src = sources()
        source = 'vggt_omega' if component == 'vggt' else component
        file = src[source]['weights']['file']
        return self.weights / component / file

    def ready(self, component):
        if component == 'env':
            return self.python.is_file() and self.marker('env').is_file()
        return self.weight(component).is_file() and self.marker(component).is_file()

    def config(self):
        """The GPU config for gpu_perception, built from what is installed; None until the env is ready."""
        if not self.ready('env'):
            return None
        consent = self.root / 'vggt-consent.json'
        return {'python': str(self.python), 'managed': True,
                'checkpoints': {name: str(self.weight(c)) for name, c in
                                (('sam3', 'sam3'), ('vggt_omega', 'vggt')) if self.ready(c)},
                'vggt_research_use': consent.is_file() and self.ready('vggt')}


class GpuSetup:
    """One install at a time in the background; the page polls status()."""

    def __init__(self, layout=None, runner=None, on_change=None):
        self.layout = layout or Layout()
        self.run = runner or self._run
        self.on_change = on_change
        self.lock = threading.Lock()
        self.busy = None
        self.messages = {}  # component -> {'state': 'installing'|'failed', 'message'}

    def status(self):
        with self.lock:
            out = {}
            for c in COMPONENTS:
                if self.layout.ready(c):
                    out[c] = {'state': 'ready'}
                else:
                    out[c] = dict(self.messages.get(c) or {'state': 'missing'})
            return out

    def start(self, component, token=None, confirm=False):
        if component not in COMPONENTS:
            raise ValueError('未知组件')
        if component != 'env' and not self.layout.ready('env'):
            raise ValueError('请先安装运行环境')
        if component in ('sam3', 'vggt') and not (token or '').strip():
            raise ValueError('需要 Hugging Face 访问令牌')
        if component == 'vggt' and confirm is not True:
            raise ValueError('需要确认 VGGT-Ω 的非商业研究许可适用于你的用途')
        with self.lock:
            if self.busy:
                raise ValueError('正在安装其他组件，请稍候')
            self.busy = component
            self.messages[component] = {'state': 'installing', 'message': '准备中…'}
        threading.Thread(target=self._install, args=(component, (token or '').strip(), confirm),
                         name='gpu-setup', daemon=True).start()
        return self.status()

    def _say(self, component, message, state='installing'):
        with self.lock:
            self.messages[component] = {'state': state, 'message': message}

    def _install(self, component, token, confirm):
        try:
            getattr(self, '_install_' + component)(token, confirm)
            self.layout.marker(component).write_text(time.strftime('%Y-%m-%dT%H:%M:%S'))
            with self.lock:
                self.messages.pop(component, None)
        except Exception as exc:
            self._say(component, '安装失败：' + str(exc)[:300], 'failed')
        finally:
            with self.lock:
                self.busy = None
            if self.on_change:
                self.on_change()

    # ---- components --------------------------------------------------------------------------
    def _pip(self, *args, message):
        self._say(self.busy, message)
        self.run([str(self.layout.python), '-m', 'pip', 'install', '--disable-pip-version-check', *args])

    def _clone(self, name, repo, rev):
        target = self.layout.code / name
        if not (target / '.git').is_dir():
            self.layout.code.mkdir(parents=True, exist_ok=True)
            self.run(['git', 'clone', '--filter=blob:none', repo, str(target)])
        self.run(['git', '-C', str(target), 'fetch', '--quiet', 'origin', rev])
        self.run(['git', '-C', str(target), 'checkout', '--quiet', '--detach', rev])
        return target

    def _install_env(self, token, confirm):
        src = sources()
        if sys.version_info < (3, 10):
            raise RuntimeError('需要 Python 3.10 或更新版本')
        self.layout.root.mkdir(parents=True, exist_ok=True)
        if not self.layout.python.is_file():
            self._say('env', '创建 Python 环境…')
            self.run([sys.executable, '-m', 'venv', str(self.layout.venv)])
        self._pip(*src['torch']['packages'], '--index-url', src['torch']['index_url'],
                  message='安装 PyTorch（CUDA，约 3 GB）…')
        self._pip('numpy', 'pillow', 'huggingface_hub', message='安装基础依赖…')
        self._say('env', '安装 SAM 3 代码…')
        sam3 = self._clone('sam3', src['sam3']['repo'], src['sam3']['rev'])
        self._pip('-e', str(sam3), message='安装 SAM 3 代码…')
        self._say('env', '检查 GPU…')
        self.run([str(self.layout.python), '-c', 'import torch,sys;sys.exit(0 if torch.cuda.is_available() else 3)'])

    def _download(self, component, spec, token=None):
        target = self.layout.weight(component).parent
        target.mkdir(parents=True, exist_ok=True)
        code = ('import sys;from huggingface_hub import hf_hub_download;'
                'print(hf_hub_download(sys.argv[1], sys.argv[2], local_dir=sys.argv[3]))')
        env = {'HF_TOKEN': token} if token else {}
        self.run([str(self.layout.python), '-c', code, spec['hf_repo'], spec['file'], str(target)], env=env)
        if not self.layout.weight(component).is_file():
            raise RuntimeError('下载完成但没有找到权重文件')

    def _install_sam3(self, token, confirm):
        self._say('sam3', '下载 SAM 3 权重（约 3.5 GB）…')
        self._download('sam3', sources()['sam3']['weights'], token)

    def _install_vggt(self, token, confirm):
        src = sources()['vggt_omega']
        self._say('vggt', '安装 VGGT-Ω 代码…')
        code = self._clone('vggt-omega', src['repo'], src['rev'])
        if (code / 'requirements.txt').is_file():
            self._pip('-r', str(code / 'requirements.txt'), message='安装 VGGT-Ω 依赖…')
        self._pip('-e', str(code), message='安装 VGGT-Ω 代码…')
        self._say('vggt', '下载 VGGT-Ω 权重（约 4.5 GB）…')
        self._download('vggt', src['weights'], token)
        (self.layout.root / 'vggt-consent.json').write_text(json.dumps({
            'confirmed_at': time.strftime('%Y-%m-%dT%H:%M:%S'), 'license': src['weights']['license'],
            'license_url': src['license_url'],
            'statement': 'The user confirmed in the workbench that the noncommercial research licence applies to their use.'}))

    @staticmethod
    def _run(cmd, env=None):
        full = dict(os.environ)
        full.update(env or {})
        result = subprocess.run(cmd, capture_output=True, text=True, env=full, timeout=3 * 3600)
        if result.returncode != 0:
            tail = [l for l in (result.stderr or result.stdout).strip().splitlines() if l.strip()][-2:]
            message = ' / '.join(tail) or f'退出码 {result.returncode}'
            if '401' in message or '403' in message or 'gated' in message.lower():
                message = '没有访问权限：请先在 Hugging Face 申请该模型的访问，并确认令牌正确'
            raise RuntimeError(message)
