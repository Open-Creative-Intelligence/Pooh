"""Run offline developer checks without paid model requests."""
import os
from pathlib import Path
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]


def main():
    node = os.getenv('NODE_BIN') or shutil.which('node')
    if not node:
        node = next(iter(sorted((ROOT / 'runtime').glob('node-*/bin/node'))), None)
    failed = subprocess.run(
        [sys.executable, '-m', 'unittest', 'discover', '-s', 'tests', '-p', 'test_*.py', '-q'],
        cwd=ROOT,
    ).returncode != 0
    if not node:
        print('Node.js is required for frontend checks; install it or set NODE_BIN.', file=sys.stderr)
        return 1
    for test in sorted((ROOT / 'tests').glob('*.test.cjs')):
        result = subprocess.run([str(node), str(test)], cwd=ROOT)
        failed = failed or result.returncode != 0
    return int(failed)


if __name__ == '__main__':
    raise SystemExit(main())
