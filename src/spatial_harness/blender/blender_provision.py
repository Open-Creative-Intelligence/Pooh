"""Find Blender, or download the official build into runtime/ so users never install it by hand.

The download comes from download.blender.org, is checked against the release's published
SHA-256 list, and is unpacked under runtime/blender45/ (git-ignored). Nothing is installed
system-wide. Blender 4.5 LTS matches the pooh-world skill (native sculpt uses the 4.3+ brush
asset API). An older runtime/blender36/ install is still used if 4.5 is not there yet.
Set POOH_BLENDER_AUTO_INSTALL=0 to turn this off.
"""
from __future__ import annotations

import hashlib
import os
import platform
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import threading
import urllib.request
import zipfile
from pathlib import Path

from spatial_harness.paths import PROJECT_ROOT

SERIES = '4.5'
RELEASE_ROOT = f'https://download.blender.org/release/Blender{SERIES}/'
INSTALL_DIR = PROJECT_ROOT / 'runtime' / 'blender45'
LEGACY_DIR = PROJECT_ROOT / 'runtime' / 'blender36'


def platform_tag():
    machine = platform.machine().lower()
    if sys.platform == 'darwin':
        return 'macos-arm64' if machine in ('arm64', 'aarch64') else 'macos-x64'
    if sys.platform.startswith('linux'):
        return 'linux-x64'
    if sys.platform == 'win32':
        return 'windows-x64'
    raise RuntimeError('不支持的系统：' + sys.platform)


def archive_suffix(tag):
    return {'macos': '.dmg', 'linux': '.tar.xz', 'windows': '.zip'}[tag.split('-')[0]]


def bundled_executable(root):
    candidates = {
        'darwin': root / 'Blender.app/Contents/MacOS/Blender',
        'win32': root / 'blender.exe',
    }
    path = candidates.get(sys.platform, root / 'blender')
    return path if path.is_file() else None


def find_blender(root=None):
    """An explicit BLENDER_BIN wins, then our bundled copy, then an existing installation."""
    root = INSTALL_DIR if root is None else root
    configured = os.getenv('BLENDER_BIN')
    if configured and (Path(configured).is_file() or shutil.which(configured)):
        return configured
    bundled = bundled_executable(root)
    if bundled:
        return str(bundled)
    legacy = bundled_executable(LEGACY_DIR) if Path(root) == Path(INSTALL_DIR) else None
    if legacy:
        return str(legacy)
    found = shutil.which('blender')
    if found:
        return found
    app = Path('/Applications/Blender.app/Contents/MacOS/Blender')
    return str(app) if sys.platform == 'darwin' and app.is_file() else None


def latest_release(listing: str, tag: str):
    """Pick the newest patch of the series for this platform from the release directory page."""
    suffix = re.escape(archive_suffix(tag))
    pattern = re.compile(rf'blender-({re.escape(SERIES)}\.(\d+))-{re.escape(tag)}{suffix}')
    found = {int(m.group(2)): m.group(0) for m in pattern.finditer(listing)}
    if not found:
        raise RuntimeError('没有找到适合这台电脑的 Blender 安装包')
    patch = max(found)
    return f'{SERIES}.{patch}', found[patch]


def expected_sha256(checksums: str, filename: str):
    for line in checksums.splitlines():
        parts = line.split()
        if len(parts) == 2 and parts[1].lstrip('*') == filename and re.fullmatch('[0-9a-f]{64}', parts[0]):
            return parts[0]
    raise RuntimeError('官方校验文件里没有这个安装包，已停止安装')


class Provisioner:
    """One background install at a time; status is polled by the page."""

    def __init__(self, root=None, fetch=None, extract=None):
        self.root = Path(INSTALL_DIR if root is None else root)
        self.fetch = fetch or self._fetch
        self.extract = extract or self._extract
        self.lock = threading.Lock()
        self.thread = None
        path = find_blender(self.root)
        self.status = {'state': 'ready' if path else 'missing', 'progress': 1.0 if path else 0.0,
                       'path': path, 'message': '' if path else '首次使用需要准备 Blender（约 310 MB，只需一次）'}

    def snapshot(self):
        with self.lock:
            return dict(self.status)

    def _set(self, **values):
        with self.lock:
            self.status.update(values)

    def start(self):
        with self.lock:
            if self.status['state'] in ('ready', 'downloading', 'installing'):
                return dict(self.status)
            self.status.update(state='downloading', progress=0.0, message='正在下载 Blender…')
        self.thread = threading.Thread(target=self._run, name='blender-provision', daemon=True)
        self.thread.start()
        return self.snapshot()

    def _run(self):
        try:
            tag = platform_tag()
            listing = self.fetch(RELEASE_ROOT, None).decode('utf-8', 'replace')
            version, filename = latest_release(listing, tag)
            checksum_name = f'blender-{version}.sha256'
            digest = expected_sha256(self.fetch(RELEASE_ROOT + checksum_name, None).decode(), filename)
            with tempfile.TemporaryDirectory() as temp:
                archive = Path(temp) / filename
                archive.write_bytes(self.fetch(RELEASE_ROOT + filename,
                                               lambda done, total: self._set(progress=round(done / total, 3) if total else 0.0)))
                if hashlib.sha256(archive.read_bytes()).hexdigest() != digest:
                    raise RuntimeError('下载的文件校验失败，已删除，请稍后重试')
                self._set(state='installing', progress=1.0, message='正在安装 Blender…')
                staging = self.root.with_name(self.root.name + '.partial')
                shutil.rmtree(staging, ignore_errors=True)
                staging.mkdir(parents=True)
                self.extract(archive, staging)
                shutil.rmtree(self.root, ignore_errors=True)
                staging.rename(self.root)
            path = bundled_executable(self.root)
            if not path:
                raise RuntimeError('安装包里没有找到 Blender 程序')
            os.environ['BLENDER_BIN'] = str(path)
            self._set(state='ready', path=str(path), message=f'Blender {version} 已就绪')
        except Exception as exc:  # reported to the page; never leaves a half-installed copy in place
            shutil.rmtree(self.root.with_name(self.root.name + '.partial'), ignore_errors=True)
            self._set(state='failed', message='Blender 准备失败：' + str(exc)[:200])

    @staticmethod
    def _fetch(url, progress):
        request = urllib.request.Request(url, headers={'User-Agent': 'pooh-workbench'})
        with urllib.request.urlopen(request, timeout=60) as response:
            total = int(response.headers.get('Content-Length') or 0)
            chunks, done = [], 0
            while chunk := response.read(1 << 20):
                chunks.append(chunk)
                done += len(chunk)
                if progress:
                    progress(done, total)
            return b''.join(chunks)

    @staticmethod
    def _extract(archive: Path, target: Path):
        name = archive.name
        if name.endswith('.dmg'):
            mount = Path(tempfile.mkdtemp(prefix='blender-dmg-'))
            subprocess.run(['hdiutil', 'attach', '-nobrowse', '-readonly', '-mountpoint', str(mount), str(archive)],
                           check=True, capture_output=True)
            try:
                subprocess.run(['ditto', str(mount / 'Blender.app'), str(target / 'Blender.app')], check=True, capture_output=True)
            finally:
                subprocess.run(['hdiutil', 'detach', '-quiet', str(mount)], capture_output=True)
        elif name.endswith('.tar.xz'):
            with tarfile.open(archive) as tar:
                try:
                    tar.extractall(target, filter='data')
                except TypeError:  # Python without extraction filters
                    tar.extractall(target)
            _flatten(target)
        elif name.endswith('.zip'):
            with zipfile.ZipFile(archive) as z:
                z.extractall(target)
            _flatten(target)
        else:
            raise RuntimeError('未知的安装包格式')


def _flatten(target: Path):
    """Linux/Windows archives wrap everything in one versioned folder; move its contents up."""
    entries = list(target.iterdir())
    if len(entries) == 1 and entries[0].is_dir():
        inner = entries[0]
        for item in inner.iterdir():
            item.rename(target / item.name)
        inner.rmdir()
