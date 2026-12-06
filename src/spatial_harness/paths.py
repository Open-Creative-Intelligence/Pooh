"""Stable paths for the source checkout and packaged frontend."""
import os
import shutil
from pathlib import Path

PACKAGE_ROOT = Path(__file__).resolve().parent
PROJECT_ROOT = PACKAGE_ROOT.parent.parent
WEB_ROOT = PACKAGE_ROOT / "app" / "web"
CODEX_NODE_ROOT = PACKAGE_ROOT / "integrations" / "codex"


def _skill_locations():
    if override := os.getenv('POOH_SKILL_DIR'):
        yield Path(override)
        return
    yield PACKAGE_ROOT.parent / 'pooh-world'  # installed wheel
    yield PROJECT_ROOT / 'skills/pooh-world'
    yield PROJECT_ROOT / '.agents/skills/pooh-world'
    yield Path.home() / '.codex/skills/pooh-world'


def skill_root():
    for root in _skill_locations():
        # references/repair/editing.md since the topic folders; older installed copies keep references/editing.md
        if (root / 'SKILL.md').is_file() and any((root / p).is_file() for p in ('references/repair/editing.md', 'references/editing.md')):
            return root.resolve()
    raise ValueError('未找到 pooh-world Skill，请安装该 Skill 或设置 POOH_SKILL_DIR。')


def stage_skill(ws):
    source = skill_root()
    dest = ws.path('evidence/pooh-skill')
    if dest.exists():
        shutil.rmtree(dest)
    shutil.copytree(source, dest, ignore=shutil.ignore_patterns('__pycache__', '.git', '*.pyc'))
    return dest
