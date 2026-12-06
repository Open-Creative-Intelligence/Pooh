"""In-app 3D prior setup: GPU detection, one-click install, gated downloads. Commands are simulated."""
import json
from pathlib import Path
import tempfile
import time
import unittest
from unittest import mock
from urllib.parse import quote

from starlette.testclient import TestClient

from spatial_harness import gpu_setup
from spatial_harness.reconstruction.gpu_perception import GpuPerception, detect
from spatial_harness.reconstruction.gpu_setup import GpuSetup, Layout, hardware
from spatial_harness.app.workbench import create_app
import test_workbench


class FakeRun:
    """Plays pip/git/venv/hf downloads by creating the files they would."""
    def __init__(self, layout, fail_on=None):
        self.layout, self.fail_on, self.calls = layout, fail_on, []

    def __call__(self, cmd, env=None):
        cmd = [str(c) for c in cmd]
        self.calls.append((cmd, dict(env or {})))
        joined = ' '.join(cmd)
        if self.fail_on and self.fail_on in joined:
            raise RuntimeError('没有访问权限：请先在 Hugging Face 申请该模型的访问，并确认令牌正确')
        if '-m venv' in joined:
            self.layout.python.parent.mkdir(parents=True, exist_ok=True); self.layout.python.write_text('')
        if 'hf_hub_download' in joined:
            repo, file, target = cmd[-3:]
            Path(target, file).write_text('weights')


def wait(setup):
    for _ in range(200):
        if not setup.busy:
            return setup.status()
        time.sleep(.01)
    raise AssertionError('install did not finish')


class HardwareTests(unittest.TestCase):
    def test_parses_nvidia_smi(self):
        out = mock.Mock(returncode=0, stdout='NVIDIA GeForce RTX 4090, 24564\nNVIDIA A100-SXM4-80GB, 81920\n')
        with mock.patch.object(gpu_setup.shutil, 'which', return_value='/usr/bin/nvidia-smi'):
            self.assertEqual(hardware(run=lambda *a, **k: out),
                             [{'name': 'NVIDIA GeForce RTX 4090', 'memory_gb': 24}, {'name': 'NVIDIA A100-SXM4-80GB', 'memory_gb': 80}])
            self.assertEqual(hardware(run=lambda *a, **k: mock.Mock(returncode=9, stdout='')), [])
        with mock.patch.object(gpu_setup.shutil, 'which', return_value=None):
            self.assertEqual(hardware(), [])

    def test_gpu_without_models_is_setup_not_unavailable(self):
        self.assertEqual(detect(None, gpus=[{'name': 'RTX', 'memory_gb': 24}])['state'], 'setup')
        self.assertEqual(detect(None, gpus=[])['state'], 'unavailable')


class SetupTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(); self.addCleanup(self.temp.cleanup)
        self.layout = Layout(Path(self.temp.name) / 'gpu')
        self.run = FakeRun(self.layout)
        self.changes = []
        self.setup = GpuSetup(self.layout, runner=self.run, on_change=lambda: self.changes.append(1))

    def test_env_installs_sam_code_without_downloads(self):
        self.assertIsNone(self.layout.config())
        self.setup.start('env')
        status = wait(self.setup)
        self.assertEqual(status, {'env': {'state': 'ready'}, 'sam3': {'state': 'missing'},
                                  'vggt': {'state': 'missing'}})
        config = self.layout.config()
        self.assertEqual(set(config['checkpoints']), set()); self.assertFalse(config['vggt_research_use'])
        caps = detect(config, cuda_ok=lambda p: True)['capabilities']
        self.assertFalse(any(caps.values()))   # photos and video need VGGT-Ω and SAM 3
        self.assertTrue(self.changes)
        clones = [c for c, _ in self.run.calls if c[:2] == ['git', '-C'] and 'checkout' in c]
        pins = json.loads(gpu_setup.SOURCES.read_text())
        self.assertEqual({c[-1] for c in clones}, {pins['sam3']['rev']})
        self.assertFalse(any('hf_hub_download' in ' '.join(c) for c, _ in self.run.calls))

    def test_gated_models_need_env_token_and_consent(self):
        with self.assertRaises(ValueError):
            self.setup.start('sam3', token='hf_x')  # env first
        self.setup.start('env'); wait(self.setup)
        with self.assertRaises(ValueError):
            self.setup.start('sam3')
        with self.assertRaises(ValueError):
            self.setup.start('vggt', token='hf_x', confirm=False)
        self.setup.start('vggt', token='hf_secret_123', confirm=True); wait(self.setup)
        self.assertTrue(self.layout.config()['vggt_research_use'])
        consent = json.loads((self.layout.root / 'vggt-consent.json').read_text())
        self.assertIn('Noncommercial', consent['license'])

    def test_token_reaches_download_only_and_is_never_written(self):
        self.setup.start('env'); wait(self.setup)
        self.setup.start('sam3', token='hf_secret_123'); wait(self.setup)
        downloads = [(c, e) for c, e in self.run.calls if 'hf_hub_download' in ' '.join(c)]
        self.assertEqual(downloads[-1][1], {'HF_TOKEN': 'hf_secret_123'})
        self.assertTrue(all('hf_secret_123' not in ' '.join(c) for c, _ in self.run.calls))  # not on the command line
        for f in self.layout.root.rglob('*'):
            if f.is_file():
                self.assertNotIn('hf_secret_123', f.read_text(errors='ignore'))

    def test_failed_download_reports_and_can_retry(self):
        self.setup.start('env'); wait(self.setup)
        self.setup.run = FakeRun(self.layout, fail_on='facebook/sam3')
        self.setup.start('sam3', token='hf_wrong'); status = wait(self.setup)
        self.assertEqual(status['sam3']['state'], 'failed'); self.assertIn('Hugging Face', status['sam3']['message'])
        self.setup.run = FakeRun(self.layout)
        self.setup.start('sam3', token='hf_right'); self.assertEqual(wait(self.setup)['sam3']['state'], 'ready')


class SetupRouteTests(unittest.TestCase):
    def test_status_and_install_routes(self):
        temp = tempfile.TemporaryDirectory(); self.addCleanup(temp.cleanup)
        layout = Layout(Path(temp.name) / 'gpu')
        perception = GpuPerception({}, cuda_ok=lambda p: True, gpus=[{'name': 'NVIDIA RTX 4090', 'memory_gb': 24}])
        setup = GpuSetup(layout, runner=FakeRun(layout))
        app = create_app(Path(temp.name) / 'projects', allow_execution=True, runner=test_workbench.fake_runner,
                         gpu_perception=perception, gpu_setup=setup)
        with TestClient(app) as c:
            h = {'x-workbench-token': c.get('/api/bootstrap').json()['token']}
            for _ in range(50):
                s = c.get('/api/gpu', headers=h).json()
                if s['state'] != 'checking': break
                time.sleep(.02)
            self.assertEqual(s['state'], 'setup'); self.assertEqual(s['hardware'][0]['name'], 'NVIDIA RTX 4090')
            self.assertEqual(s['setup']['env']['state'], 'missing'); self.assertIn('huggingface.co', s['links']['sam3'])
            self.assertEqual(c.post('/api/gpu/setup', json={'component': 'env'}).status_code, 403)
            self.assertEqual(c.post('/api/gpu/setup', json={'component': 'sam3', 'token': 'x'}, headers=h).status_code, 400)
            self.assertEqual(c.post('/api/gpu/setup', json={'component': 'env'}, headers=h).status_code, 202)
            wait(setup)
            self.assertEqual(c.get('/api/gpu', headers=h).json()['setup']['env']['state'], 'ready')
            self.assertNotIn('moge', c.get('/api/gpu', headers=h).json()['setup'])
            self.assertEqual(c.post('/api/gpu/setup', json={'component': 'moge'}, headers=h).status_code, 400)
            self.assertFalse(any('hf_hub_download' in ' '.join(cmd) for cmd, _ in setup.run.calls))


if __name__ == '__main__':
    unittest.main()
