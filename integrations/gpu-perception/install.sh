#!/usr/bin/env bash
set -euo pipefail
# Run on your GPU machine inside a dedicated Python 3.12 environment.
# Explicit commit IDs prevent silent changes to upstream tensor/API contracts.
: "${SAM3_REV:?Set SAM3_REV to the reviewed 40-character upstream commit}"
: "${OMEGA_REV:?Set OMEGA_REV to the reviewed 40-character upstream commit}"
[[ "$SAM3_REV" =~ ^[a-f0-9]{40}$ && "$OMEGA_REV" =~ ^[a-f0-9]{40}$ ]] || exit 2
TASK_GPU_DEPS="${TASK_GPU_DEPS:-$PWD/gpu-dependencies}"
mkdir -p "$TASK_GPU_DEPS"
python -c 'import sys; assert sys.version_info[:2] == (3,12), "Use Python 3.12"'
python -m pip install torch==2.10.0 torchvision --index-url https://download.pytorch.org/whl/cu128
python -m pip install 'setuptools<81' numpy pillow 'psutil==7.2.2'   # psutil: imported by SAM 3's video predictor
git clone https://github.com/facebookresearch/sam3.git "$TASK_GPU_DEPS/sam3"
git -C "$TASK_GPU_DEPS/sam3" checkout --detach "$SAM3_REV"
git clone https://github.com/facebookresearch/vggt-omega.git "$TASK_GPU_DEPS/vggt-omega"
git -C "$TASK_GPU_DEPS/vggt-omega" checkout --detach "$OMEGA_REV"
python -m pip install -e "$TASK_GPU_DEPS/sam3"
python -m pip install -r "$TASK_GPU_DEPS/vggt-omega/requirements.txt"
python -m pip install -e "$TASK_GPU_DEPS/vggt-omega"
python -m pip freeze > "$TASK_GPU_DEPS/resolved-requirements.txt"
python -c 'import torch; assert torch.cuda.is_available(); print(torch.cuda.get_device_name(0))'
command -v ffmpeg
command -v ffprobe
