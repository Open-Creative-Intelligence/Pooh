#!/usr/bin/env bash
# Submit from the repo root. Pass --partition to sbatch if your cluster needs it.
#SBATCH --job-name=pooh-site
#SBATCH --cpus-per-task=4
#SBATCH --mem=16G
#SBATCH --gres=gpu:1
#SBATCH --time=04:00:00
#SBATCH --output=pooh-site-%j.log
set -euo pipefail

repo_dir="${POOH_REPO_DIR:-${SLURM_SUBMIT_DIR:-$PWD}}"
python_bin="${POOH_PYTHON:-$repo_dir/.venv/bin/python}"
data_dir="${POOH_DATA_DIR:-$repo_dir/runs/workbench}"

# Optional model checkouts on PYTHONPATH and POOH_GPU_CONFIG are inherited.
export PYTHONPATH="$repo_dir/src${PYTHONPATH:+:$PYTHONPATH}"
export SPATIAL_SOFT_BUDGET="${SPATIAL_SOFT_BUDGET:-600}"
export SPATIAL_ROUND_SAVES="${SPATIAL_ROUND_SAVES:-2}"

unset OPENAI_API_KEY OPENROUTER_API_KEY ANTHROPIC_API_KEY
cd "$repo_dir"
exec "$python_bin" -m spatial_harness.workbench --root "$data_dir" --port 8766
