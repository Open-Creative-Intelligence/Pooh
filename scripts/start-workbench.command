#!/bin/zsh
cd -- "$(dirname -- "$0")/.." || exit 1
if [[ ! -x .venv/bin/python ]]; then
  echo "请先按 docs/INSTALL.md 安装 Python 环境。"
  exit 1
fi
echo "打开 http://127.0.0.1:8765"
exec .venv/bin/python -m spatial_harness.workbench --allow-agent-execution "$@"
