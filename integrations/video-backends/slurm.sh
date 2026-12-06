#!/usr/bin/env bash
# Run a backend as a Slurm job and wait for it. Usage: slurm.sh BACKEND.py JOB_FOLDER   (a shared file system is needed)
# POOH_SLURM_ARGS: extra sbatch arguments, e.g. "--partition=gpu --gres=gpu:1 --mem=256G --time=02:00:00"
# POOH_VIDEO_PYTHON: the Python with the model's packages. Stopping this script cancels the job.
set -euo pipefail
script=$1; folder=$2; done_file="$folder/slurm-exit"; rm -f "$done_file"
read -ra extra <<< "${POOH_SLURM_ARGS:-}"
job=$(sbatch --parsable "${extra[@]}" --job-name=pooh-video --output="$folder/slurm.log" --export=ALL \
  --wrap="$(printf '%q %q %q; echo $? > %q' "${POOH_VIDEO_PYTHON:-python3}" "$script" "$folder" "$done_file")")
job=${job%%;*}
trap 'scancel "$job"; exit 143' TERM INT
while [ -n "$(squeue -h -j "$job" -o %T 2>/dev/null)" ]; do sleep 10 & wait $!; done
[ -f "$done_file" ] && exit "$(cat "$done_file")"
exit 1
