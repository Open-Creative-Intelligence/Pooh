import hashlib
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from spatial_harness import blender_provision as bp

LISTING = ('<a href="blender-4.5.9-macos-arm64.dmg">x</a><a href="blender-4.5.16-macos-arm64.dmg">x</a>'
           '<a href="blender-4.5.16-linux-x64.tar.xz">x</a><a href="blender-4.5.16.sha256">x</a>')


class ReleaseParsingTests(unittest.TestCase):
    def test_picks_newest_patch_for_platform(self):
        self.assertEqual(bp.latest_release(LISTING, 'macos-arm64'), ('4.5.16', 'blender-4.5.16-macos-arm64.dmg'))
        self.assertEqual(bp.latest_release(LISTING, 'linux-x64')[1], 'blender-4.5.16-linux-x64.tar.xz')
        with self.assertRaises(RuntimeError):
            bp.latest_release(LISTING, 'windows-x64')

    def test_checksum_lookup(self):
        digest = 'a' * 64
        self.assertEqual(bp.expected_sha256(f'{digest}  blender-4.5.16-macos-arm64.dmg\n', 'blender-4.5.16-macos-arm64.dmg'), digest)
        with self.assertRaises(RuntimeError):
            bp.expected_sha256(f'{digest}  other.dmg\n', 'blender-4.5.16-macos-arm64.dmg')


class ProvisionerTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(); self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name) / 'blender45'
        env = patch.dict(os.environ, {'BLENDER_BIN': ''}); env.start(); self.addCleanup(env.stop)
        which = patch('shutil.which', return_value=None); which.start(); self.addCleanup(which.stop)
        tag = patch.object(bp, 'platform_tag', return_value='macos-arm64'); tag.start(); self.addCleanup(tag.stop)
        plat = patch.object(sys, 'platform', 'darwin'); plat.start(); self.addCleanup(plat.stop)
        self.payload = b'fake-dmg'

    def fetch(self, digest):
        def fetch(url, progress):
            if url.endswith('/'):
                return LISTING.encode()
            if url.endswith('.sha256'):
                return f'{digest}  blender-4.5.16-macos-arm64.dmg\n'.encode()
            if progress:
                progress(len(self.payload), len(self.payload))
            return self.payload
        return fetch

    @staticmethod
    def extract(archive, target):
        exe = target / 'Blender.app/Contents/MacOS/Blender'
        exe.parent.mkdir(parents=True); exe.write_text('#!/bin/sh\n')

    def test_downloads_verifies_and_installs(self):
        p = bp.Provisioner(self.root, fetch=self.fetch(hashlib.sha256(self.payload).hexdigest()), extract=self.extract)
        self.assertEqual(p.snapshot()['state'], 'missing')
        with patch.dict(os.environ, {}):
            p.start(); p.thread.join(5)
            status = p.snapshot()
            self.assertEqual(status['state'], 'ready', status)
            self.assertTrue(status['path'].endswith('Blender.app/Contents/MacOS/Blender'))
            self.assertEqual(os.environ['BLENDER_BIN'], status['path'])
        self.assertFalse(self.root.with_name('blender45.partial').exists())

    def test_bad_checksum_fails_without_installing(self):
        p = bp.Provisioner(self.root, fetch=self.fetch('0' * 64), extract=self.extract)
        p.start(); p.thread.join(5)
        self.assertEqual(p.snapshot()['state'], 'failed')
        self.assertIn('校验', p.snapshot()['message'])
        self.assertFalse(self.root.exists())

    def test_existing_bundle_is_ready_without_download(self):
        self.extract(None, self.root)
        p = bp.Provisioner(self.root, fetch=lambda *a: self.fail('must not download'))
        self.assertEqual(p.snapshot()['state'], 'ready')
        self.assertEqual(p.start()['state'], 'ready')


if __name__ == '__main__':
    unittest.main()


class LegacyFallbackTests(unittest.TestCase):
    def test_existing_36_install_is_used_until_45_is_there(self):
        with tempfile.TemporaryDirectory() as temp:
            new, old = Path(temp) / 'blender45', Path(temp) / 'blender36'
            exe = old / 'Blender.app/Contents/MacOS/Blender'; exe.parent.mkdir(parents=True); exe.write_text('')
            with patch.object(bp, 'INSTALL_DIR', new), patch.object(bp, 'LEGACY_DIR', old), \
                 patch.dict(os.environ, {'BLENDER_BIN': ''}), patch('shutil.which', return_value=None), \
                 patch.object(sys, 'platform', 'darwin'):
                self.assertEqual(bp.find_blender(new), str(exe))
                exe45 = new / 'Blender.app/Contents/MacOS/Blender'; exe45.parent.mkdir(parents=True); exe45.write_text('')
                self.assertEqual(bp.find_blender(new), str(exe45))

    def test_only_36_gets_the_opengl_flag(self):
        from spatial_harness.blender.blender_runtime import blender_command
        with patch.object(sys, 'platform', 'darwin'):
            self.assertIn('opengl', blender_command('/x/runtime/blender36/Blender.app/Contents/MacOS/Blender'))
            self.assertEqual(blender_command('/x/runtime/blender45/Blender.app/Contents/MacOS/Blender')[1:], ['--background'])
