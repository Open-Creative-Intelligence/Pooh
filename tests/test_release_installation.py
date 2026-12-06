"""Release boundaries: legacy launchers and the Skill copied into independent jobs."""
import re
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.parse import unquote, urlsplit

from starlette.testclient import TestClient
from spatial_harness.app.workbench import create_app, main
from spatial_harness.core import Workspace
from spatial_harness.paths import stage_skill


class ReleaseInstallationTests(unittest.TestCase):
    def legacy_source(self, root):
        source = root / 'old-demo'
        outputs = source / 'outputs'
        outputs.mkdir(parents=True)
        for ext in ('glb', 'blend', 'png'):
            (outputs / ('living-room-refined.' + ext)).write_bytes(b'legacy fixture, not a scene')
        return source

    def test_legacy_source_argument_does_not_seed_projects(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            source = self.legacy_source(root)
            before = {p.name: p.read_bytes() for p in source.rglob('*') if p.is_file()}
            for candidate in (source, root / 'absent-demo'):
                with self.subTest(source=candidate), TestClient(create_app(root / 'workbench', source=candidate)) as client:
                    self.assertEqual(client.get('/api/bootstrap').json()['projects'], [])
            self.assertEqual(before, {p.name: p.read_bytes() for p in source.rglob('*') if p.is_file()})

    def test_legacy_cli_flag_accepts_a_path_without_importing_it(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            source = self.legacy_source(root)
            args = ['spatial-workbench', '--root', str(root / 'workbench'),
                    '--demo-source', str(source), '--no-agent-execution']
            with patch('sys.argv', args), patch('uvicorn.run') as serve, \
                 patch('dotenv.load_dotenv'), \
                 patch('spatial_harness.blender.blender_provision.Provisioner') as provisioner, \
                 patch('spatial_harness.reconstruction.gpu_perception.GpuPerception'), \
                 patch('spatial_harness.reconstruction.gpu_setup.GpuSetup'):
                provisioner.return_value.snapshot.return_value = {'path': None}
                main()
                provisioner.return_value.start.assert_not_called()
                serve.assert_called_once()
                with TestClient(serve.call_args.args[0]) as client:
                    bootstrap = client.get('/api/bootstrap').json()
                    self.assertEqual(bootstrap['projects'], [])
                    self.assertFalse(bootstrap['execution_enabled'])

    def test_staged_skill_local_markdown_links_are_self_contained(self):
        with tempfile.TemporaryDirectory() as temp:
            staged = stage_skill(Workspace(Path(temp))).resolve()
            failures = []
            for document in staged.rglob('*.md'):
                for link in re.findall(r'\[[^\]\n]*\]\(([^)\n]+)\)', document.read_text()):
                    path = urlsplit(link.split()[0].strip('<>'))
                    if path.scheme or path.netloc or not path.path:
                        continue
                    target = (document.parent / unquote(path.path)).resolve()
                    if not target.is_relative_to(staged) or not target.exists():
                        failures.append(f'{document.relative_to(staged)}: {link}')
            self.assertEqual(failures, [], '\n'.join(failures))
