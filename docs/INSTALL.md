# Installing Pooh · 安装指南

**English** · [中文](#中文)

Start with [the local installation](#1-run-pooh-locally) to run Pooh on your own Linux or macOS computer. The workbench runs locally without an NVIDIA GPU or a Slurm account. Pooh sets up Blender on first launch if it cannot find a copy.

| Installation | What you get | Needs |
|---|---|---|
| 1. Local workbench | Import photos or video, Codex builds the white model, director stage, previs film export | Linux or macOS, Python 3.11+, Node.js 18+, FFmpeg, the Codex CLI, a ChatGPT account |
| 2. GPU analysis (optional) | Cameras and point clouds, object tracking, body facing and limb pose from video | Linux, NVIDIA GPU with CUDA 12.8 drivers, Hugging Face account |
| 3. Finished film (optional) | White film to finished video with your own video model (MiniMax H3) | A large GPU (80 GB class) and the model's licence for your region |

## 1. Run Pooh locally

### 1.1 System tools

```bash
# Ubuntu / Debian
sudo apt install -y python3.12 python3.12-venv git ffmpeg nodejs npm
# macOS (Homebrew)
brew install python@3.12 git ffmpeg node
```

Check: `python3.12 --version` (3.11 or newer), `node --version` (18 or newer), `ffmpeg -version`.

### 1.2 Codex CLI

For scene modeling and directing, you can instead use a MiniMax Code or DeepSeek
Harness account without Codex. Follow [account-backed agents](agent-accounts.md)
for installation, official login, connection checks and the supported feature scope.

```bash
npm install -g @openai/codex
codex --version
```

You sign in later, from the page (**账号与 ChatGPT**). If `codex` is not on `PATH`, set `CODEX_BIN=/path/to/codex`.

### 1.3 Pooh itself

These instructions install `main` from the public Pooh repository.
If already in a checkout, confirm it is the intended release before skipping the clone and directory commands.
Record `git rev-parse HEAD` with your environment and model versions when comparing results;
the branch can receive updates.

```bash
git clone --branch main --single-branch https://github.com/Open-Creative-Intelligence/Pooh.git pooh
cd pooh
python3.12 -m venv .venv
source .venv/bin/activate
pip install -e . -c constraints-py312.txt
npm install
```

### 1.4 Blender

Pooh uses Blender for 3D modelling. If it finds an existing Blender installation, it uses that copy. Otherwise, the first launch downloads the official Blender 4.5 LTS build in the background, verifies its SHA-256, and unpacks it into `runtime/blender45/`. The automatic installer targets macOS and x86-64 Linux. To select your own Blender, set `BLENDER_BIN=/path/to/blender`. Set `POOH_BLENDER_AUTO_INSTALL=0` to disable the automatic download.

On a Linux server without a display, Blender needs `libSM` and `libGL`/`libEGL` (Ubuntu: `sudo apt install -y libsm6 libgl1 libegl1`).

### 1.5 Start and sign in

```bash
source .venv/bin/activate
python -m spatial_harness.workbench --root runs/workbench --port 8766
```

1. Open <http://127.0.0.1:8766>.
2. **账号与 ChatGPT** → sign in to Codex.
3. **Import** or drop a photo to start a project.

On macOS, you can also double-click [start-workbench.command](../scripts/start-workbench.command) in Finder and open <http://127.0.0.1:8765>.

On a remote machine, forward the port: `ssh -N -L 8766:127.0.0.1:8766 <host>`.

### 1.6 Check the install

```bash
python scripts/check.py
```

All tests should pass. Tests that need FFmpeg or Blender report it if they are missing.

## 2. GPU analysis (optional, experimental)

> **Experimental.** These steps match the environment the authors use, but they have not yet been tested end to end on a clean machine. If a step fails, please open an issue with the command and its output.

You can set up GPU analysis on a Linux computer with a compatible NVIDIA GPU.

Use separate Python environments for the models, not the workbench `.venv`. Every model below has its own licence (see [MODELS.md](MODELS.md)); several are non-commercial or gated.

### 2.1 Accounts and weights

1. Create a Hugging Face account and an access token (<https://huggingface.co/settings/tokens>).
2. Request access on each gated model page: `facebook/sam3`, `facebook/VGGT-Omega`, `facebook/sam-3d-body-dinov3`; request DINOv3 access as its README says.
3. `pip install -U huggingface_hub` and `hf auth login`.

```bash
mkdir -p ~/pooh-models && cd ~/pooh-models
hf download facebook/sam3 sam3.pt --local-dir sam3
hf download facebook/VGGT-Omega vggt_omega_1b_512.pt --local-dir vggt-omega
hf download facebook/sam-3d-body-dinov3 --local-dir sam-3d-body-dinov3
# optional, commercial-friendly geometry model
hf download depth-anything/DA3-BASE --local-dir DA3-BASE
```

### 2.2 SAM 3 + VGGT-Omega environment

```bash
python3.12 -m venv ~/pooh-models/gpu-venv && source ~/pooh-models/gpu-venv/bin/activate
cd /path/to/pooh
export SAM3_REV=31cb7e624e4fe95301b1be1d4e809111593d2e45
export OMEGA_REV=48b23c8ce72c9a8fcf987f0d7f43d8e4870759f6
TASK_GPU_DEPS=~/pooh-models/code bash integrations/gpu-perception/install.sh
```

The revisions come from `src/spatial_harness/reconstruction/gpu_sources.json`. The script installs PyTorch for CUDA 12.8, clones both repositories at those commits and checks that CUDA works. It also installs `psutil`, which SAM 3's video predictor imports.

### 2.3 SAM 3D Body environment (body facing and limb pose)

```bash
git clone https://github.com/facebookresearch/sam-3d-body.git ~/pooh-models/code/sam-3d-body
git clone https://github.com/facebookresearch/dinov3.git ~/pooh-models/code/dinov3
pip install uv
uv venv -p 3.12 ~/pooh-models/body-venv
uv pip install -p ~/pooh-models/body-venv/bin/python torch==2.10.0 torchvision --index-url https://download.pytorch.org/whl/cu128
uv pip install -p ~/pooh-models/body-venv/bin/python pytorch-lightning opencv-python-headless yacs scikit-image einops timm dill roma omegaconf trimesh braceexpand huggingface_hub pyrender loguru hydra-core
```

### 2.4 MediaPipe pose (fallback when SAM 3D Body has no estimate)

```bash
python3.12 -m venv ~/pooh-models/pose-venv
~/pooh-models/pose-venv/bin/pip install mediapipe numpy pillow
curl -L -o ~/pooh-models/pose_landmarker_heavy.task https://storage.googleapis.com/mediapipe-models/pose_landmarker/pose_landmarker_heavy/float16/latest/pose_landmarker_heavy.task
```

### 2.5 Depth Anything 3 (optional)

Only BASE and SMALL are Apache-2.0; LARGE and GIANT are non-commercial. The DA3 code runs inside the SAM 3 / VGGT environment (`gpu-venv`) from its own folder plus a small overlay of extra packages, so nothing in that environment changes:

```bash
git clone https://github.com/bytedance-seed/depth-anything-3.git ~/pooh-models/code/depth-anything-3
git -C ~/pooh-models/code/depth-anything-3 checkout --detach 3d835ec1a5802d64a8b8b15f817a1ab54809bfe4
~/pooh-models/gpu-venv/bin/python -m pip install --no-deps --target ~/pooh-models/da3-overlay \
  addict==2.4.0 certifi==2026.11.20 contourpy==1.4.0 cycler==0.12.1 decorator==5.3.2 evo==1.38.2 fonttools==4.69.1 imageio==2.38.2 imageio-ffmpeg==0.8.2 kiwisolver==1.5.1 matplotlib==3.11.2 moviepy==1.0.3 omegaconf==2.4.0 plyfile==1.1.5 proglog==0.1.12 pycolmap==4.2.1 pyparsing==3.3.3 python-dateutil==4.0.0 requests==2.34.2 tqdm==4.70.1 trimesh==5.2.2 urllib3==2.8.0
```

In the config set `checkpoints.da3` to the downloaded `DA3-BASE` folder and `geometry_paths.da3` to `["<home>/pooh-models/code/depth-anything-3/src", "<home>/pooh-models/da3-overlay"]`.

### 2.6 Tell Pooh where everything is

Copy [deploy/example/gpu-perception.example.json](../deploy/example/gpu-perception.example.json) (or `gpu-perception.da3-base.example.json` for the Apache-2.0 geometry model) to `runtime/gpu-perception.json` (or anywhere, then set `POOH_GPU_CONFIG`) and fill in the paths. Paths may use `~` and `$VARIABLES`:

| Key | Value |
|---|---|
| `python` | `~/pooh-models/gpu-venv/bin/python` |
| `checkpoints.sam3` / `checkpoints.vggt_omega` / `checkpoints.da3` | the downloaded files and folder |
| `vggt_research_use` | `true` only if VGGT-Omega's non-commercial research licence applies to you |
| `sam3d_body` | `python` = body-venv, `code` = sam-3d-body checkout, `checkpoint` = `.../model.ckpt`, `mhr` = `.../assets/mhr_model.pt`, `dinov3` = dinov3 checkout |
| `pose` | `python` = pose-venv, `model` = `pose_landmarker_heavy.task` |

Start the workbench with the model code on `PYTHONPATH`:

```bash
deactivate 2>/dev/null; cd /path/to/pooh && source .venv/bin/activate   # the workbench environment, not gpu-venv
export PYTHONPATH="$PWD/src:$HOME/pooh-models/code/sam3:$HOME/pooh-models/code/vggt-omega"
export POOH_GPU_CONFIG=$PWD/runtime/gpu-perception.json
python -m spatial_harness.workbench --root runs/workbench --port 8766
```

The import window now shows **相机与点云**, **物体跟踪** and **人体朝向** with their licences, and a **采样** choice for video.

## 3. Finished film (optional)

See [video-generation.md](video-generation.md) and `integrations/video-backends/`. Copy `backends.example.json`, set the model paths, and start the workbench with `POOH_VIDEO_BACKENDS=/path/to/backends.json`. Read the video model's licence first: MiniMax H3 excludes several regions for the model and its outputs.

## Optional Slurm deployment

From an installed checkout on an existing Slurm cluster, run `sbatch deploy/example/site.sbatch` and forward port 8766 from your computer. See the [deployment example](../deploy/example/README.md) for environment overrides and partition selection.

## Troubleshooting

| Symptom | Fix |
|---|---|
| `Blender 还在准备中` | First start is downloading Blender; wait, or set `BLENDER_BIN` |
| Blender fails with `libSM` or `libGL` errors | Install the libraries in 1.4, or run on a node that has them |
| `请先在“账号与 ChatGPT”中连接` | Sign in from the page; check that `codex` runs in a terminal |
| GPU steps missing in the import window | `POOH_GPU_CONFIG` not set, a path is wrong, or `nvidia-smi` shows no GPU; `/api/gpu` reports which |
| `Codex 正在执行另一项任务` | One Codex task runs at a time per site; wait for it to finish |

---

## 中文

在自己的 Linux 或 macOS 电脑上，按[本地安装](#1-本地安装)即可运行 Pooh。基础工作台无需 NVIDIA 显卡或 Slurm 账号。首次启动时，如果找不到 Blender，Pooh 会自动准备。

| 安装方式 | 能做什么 | 需要 |
|---|---|---|
| 1. 本地工作台 | 导入照片或视频，Codex 搭白模，导演台，导出预演片 | Linux 或 macOS，Python 3.11 以上，Node.js 18 以上，FFmpeg，Codex CLI，ChatGPT 账号 |
| 2. GPU 分析（可选） | 从视频得到相机和点云、物体跟踪、人体朝向和四肢姿态 | Linux，NVIDIA 显卡（CUDA 12.8 驱动），Hugging Face 账号 |
| 3. 成片（可选） | 用你自己的视频模型（MiniMax H3）把白模片变成成片 | 大显存 GPU（80 GB 级），以及该模型在你所在地区的许可 |

### 1. 本地安装

1. **系统工具**：按上方英文部分的 `apt` 或 `brew` 命令安装 Python 3.12、git、FFmpeg、Node.js。
2. **Codex CLI**：`npm install -g @openai/codex`，用 `codex --version` 确认。登录在网页里做（「账号与 ChatGPT」）。不在 PATH 里时，设置 `CODEX_BIN`。
3. **Pooh 本体**：
   - 按上方命令克隆 `Open-Creative-Intelligence/Pooh` 的 `main` 分支；
   - 建 `.venv` 虚拟环境；
   - `pip install -e . -c constraints-py312.txt`；
   - `npm install`。
4. **Blender**：Pooh 用它做 3D 建模。已安装的 Blender 可以直接复用。找不到时，Pooh 首次启动会在后台下载官方 Blender 4.5 LTS，校验 SHA-256 后解压到 `runtime/blender45/`。自动安装适用于 macOS 和 x86-64 Linux。可用 `BLENDER_BIN` 指定本机的 Blender，用 `POOH_BLENDER_AUTO_INSTALL=0` 关闭自动下载。无显示器的 Linux 服务器需要 `libsm6`、`libgl1`、`libegl1`。
5. **启动和登录**：
   - 运行 `python -m spatial_harness.workbench --root runs/workbench --port 8766`；
   - 打开 <http://127.0.0.1:8766>，在「账号与 ChatGPT」里登录 Codex；
   - 用「视频生成」，或者拖入一张照片，开始一个项目。
   - 在 macOS 上也可以在 Finder 中双击 [start-workbench.command](../scripts/start-workbench.command)，然后打开 <http://127.0.0.1:8765>；
   - 远程机器上用 `ssh -N -L 8766:127.0.0.1:8766 <主机>` 转发端口。
6. **检查**：`python scripts/check.py` 应该全部通过。缺 FFmpeg 或 Blender 的测试会单独提示。

### 2. GPU 分析（可选，实验性）

> **实验性。** 这些步骤和作者自己用的环境一致，但还没有在全新的机器上从头到尾测过。哪一步失败了，请提一个 issue，附上命令和输出。

有兼容 NVIDIA 显卡的 Linux 电脑可以直接在本地配置 GPU 分析。

这些模型要用单独的 Python 环境安装，不要装进工作台的 `.venv`。每个模型都有自己的许可证（见 [MODELS.md](MODELS.md)），有几个只能非商用，或者要先申请访问。

1. **账号和权重**：
   - 注册 Hugging Face 并创建访问令牌；
   - 在 `facebook/sam3`、`facebook/VGGT-Omega`、`facebook/sam-3d-body-dinov3` 页面申请访问，DINOv3 按它 README 里的说明申请；
   - 用 `hf auth login` 登录，再按英文部分的 `hf download` 命令下载权重。
2. **SAM 3 + VGGT-Ω 环境**：设置 `SAM3_REV` 和 `OMEGA_REV`（取自 `src/spatial_harness/reconstruction/gpu_sources.json`），然后运行 `integrations/gpu-perception/install.sh`。脚本也会装上 SAM 3 视频推理需要的 `psutil`。
3. **SAM 3D Body 环境**：克隆 sam-3d-body 和 dinov3，用 uv 建 `body-venv`，安装英文部分列出的包。
4. **MediaPipe 姿态**（没有 SAM 3D Body 结果时的后备）：建 `pose-venv`，安装 mediapipe，再下载 `pose_landmarker_heavy.task`。
5. **Depth Anything 3**（可选）：只有 BASE 和 SMALL 是 Apache-2.0，可以商用；LARGE 和 GIANT 只能非商用。按英文部分的命令克隆官方仓库到固定版本，并把依赖装进单独的 overlay 目录；配置里 `geometry_paths.da3` 填仓库的 `src` 和 overlay 两个目录。
6. **配置**：
   - 复制 [deploy/example/gpu-perception.example.json](../deploy/example/gpu-perception.example.json)（想用可商用的几何模型就复制 `gpu-perception.da3-base.example.json`），按英文部分的表格填写路径，路径里可以用 `~` 和 `$变量`；
   - 只有确认 VGGT-Ω 的非商业研究许可适用于你时，才把 `vggt_research_use` 设为 `true`；
   - 启动前先回到仓库目录并激活工作台的 `.venv`（不是 gpu-venv），再设置 `PYTHONPATH`（加上 sam3 和 vggt-omega 的代码目录）和 `POOH_GPU_CONFIG`。

   之后导入窗口会出现「相机与点云」「物体跟踪」「人体朝向」三步和各自的许可说明；导入视频时还会出现「采样」选项。

### 3. 成片（可选）

见 [video-generation.md](video-generation.md) 和 `integrations/video-backends/`：
- 复制 `backends.example.json`，填好模型路径；
- 启动时设置 `POOH_VIDEO_BACKENDS`。

用之前先读视频模型的许可证。MiniMax H3 对多个地区限制使用模型和它的输出。

### 可选的 Slurm 部署

要在已有的 Slurm 集群上运行工作台，可在完成安装的仓库根目录执行 `sbatch deploy/example/site.sbatch`，再从电脑转发 8766 端口。环境变量和分区选项见[部署示例](../deploy/example/README.md)。

### 常见问题

| 现象 | 处理 |
|---|---|
| 「Blender 还在准备中」 | 第一次启动正在下载 Blender，等一下；或者设置 `BLENDER_BIN` |
| Blender 报 `libSM` 或 `libGL` 错误 | 安装第 1.4 节里的库，或者换一个有这些库的节点运行 |
| 「请先在“账号与 ChatGPT”中连接」 | 在网页里登录；确认终端里能运行 `codex` |
| 导入窗口里没有 GPU 步骤 | 没设置 `POOH_GPU_CONFIG`、路径写错，或者 `nvidia-smi` 看不到 GPU；`/api/gpu` 会显示具体原因 |
| 「Codex 正在执行另一项任务」 | 一个网站同一时间只能跑一个 Codex 任务，等它结束 |

## 用手机当虚拟摄影机 / Use your phone as a virtual camera

### 中文

默认使用局域网中转：电脑和手机连接同一个 Wi-Fi，在电脑上启动手机中转并让手机信任一次本机 CA（见下面「局域网中转」），
然后电脑打开项目 → 点击“连接手机” → 填写中转地址并生成二维码 → 手机扫码并点击“允许使用动作与方向”。
电脑保持工作台和已有 SSH 连接开启。
二维码有效十分钟、只能使用一次；两端显示的六位数字用于核对。

#### 可选：自动连接（默认关闭）

**默认关闭。** 自动连接会把配对信息、手机动作和取景画面经过第三方服务 localhost.run，HTTPS 在对方一端解密，对方可以看到这些内容。
在学校或公司的集群上运行时，向外部服务开反向通道可能违反使用规定，请先确认。确需使用时，由运行工作台的人设置环境变量
`POOH_PHONE_PUBLIC_RELAY=1` 后重启工作台；之后“连接手机”里会出现“自动连接”，用户勾选知情确认后才会启用。

自动连接使用 [localhost.run](https://localhost.run/docs)
提供受信任的临时 HTTPS 地址。服务器使用已有 OpenSSH 建立匿名通道，并校验服务端公钥；不下载程序、
不读取用户 SSH 私钥，也不需要注册账号。
手机和服务器需要联网，不必在同一个 Wi-Fi。控制消息经过 localhost.run，延迟取决于
网络，不能保证局域网的 100 毫秒目标。通道仅连接独立的手机接口服务，项目文件、
工作台入口和操作接口均不公开。没有待配对或在线的电脑会话后，通道闲置一分钟自动关闭。
这是临时开发通道，没有可用性保证；连接失败可重试或使用下面的局域网方式。

#### 局域网中转（默认）

电脑和手机连接同一 Wi-Fi。工作台仍只监听集群的 `127.0.0.1`；先保持已有
SSH 隧道连接（例如电脑 `127.0.0.1:18767` → 集群网站 `127.0.0.1:8767`）。
在**自己的电脑**下载本仓库后运行：

```sh
python3 scripts/phone_bridge.py --upstream 18767 --port 8443
```

请在 Mac 使用本次更新的仓库副本运行脚本；它会从仓库加载同版本的协议校验器。脚本只使用 Python 标准库；生成证书需要系统已有的 `mkcert` 或 `openssl`
命令，优先用 mkcert，不下载软件、不自动修改电脑信任设置。终端打印电脑局域网
HTTPS 地址和 CA 证书位置。若自动选择了 VPN 地址，增加 `--ip 192.168.1.20`。
不要把私钥传给手机；只传 `phone-ca.crt`（可用 AirDrop/USB，或脚本打印的下载地址）。

- **iPhone Safari**：打开 CA 证书，在“设置 → 已下载描述文件”安装；然后到
  “设置 → 通用 → 关于本机 → 证书信任设置”开启该 CA 的完全信任。仅忽略网页
  的证书警告并不等同于信任。确认 HTTPS 页面无警告后再继续。
- **Android Chrome**：在系统“安全 → 加密与凭据 → 安装证书 → CA 证书”安装
  （厂商菜单名称可能不同），重新打开 Chrome。受管理设备可能禁止安装。

电脑在 3D 视图或导演台取景器点击“连接手机”，展开“高级：局域网连接”，
填写终端打印的 HTTPS 地址，点击“生成局域网配对码”（若已有自动配对，先断开）。手机扫码，核对两端 6 位配对码，并点击“允许使用动作与方向”。
OpenSSL 自建根证书限制到 RFC 1918、IPv4 回环地址和 localhost。升级后如果脚本重签了旧根证书，
请从手机移除旧证书并安装新证书。mkcert 分支使用这台电脑通用的 mkcert 根证书。

二维码有效期 10 分钟、只能兑换一次；6 位数字用于核对，不是可猜测的登录密码。
每个项目只能连接一部手机，其他打开同一项目的电脑页也会收到姿态。

手机锁定竖屏时，点右上角的横向手机图标，再横持手机即可取景；再点一次可恢复竖屏。

手机以横屏取景为主（竖屏也可用）：左摇杆移动，右摇杆升降和水平摇移；
关闭陀螺仪／锁定方向后，右摇杆改为俯仰和摇移。右边缘焦距转盘连续调整
14–85 mm，在 14/24/35/50/85 mm 吸附；支持的设备会轻微震动。捏合固定为推拉，
双指上下拖动仍可升降。底部录制键两侧是“存机位”和“回看”，后者播放刚录的草稿。
顶部显示连接状态、RTT 往返延迟、镜头和机位名；设置抽屉保存灵敏度、平滑、摇杆速度及开关。
“重新对准”以当前姿态重新设零点；“锁定方向”只保留手势。灵敏度和平滑强度可调。
“设为当前机位”创建静止草稿；“开始录制”从导演台当前时间开始，以 30 fps 记录
位置、朝向（含侧倾）和焦距；停止后产生“手持”机位草稿，使用既有“接受／放弃”
按钮。已有草稿时先完成审核。时间沿用导演台的 0–60 秒范围，到末尾自动停止。
录制时不要切项目或关闭电脑页；意外断线会将电脑已收到的部分保留为草稿。
草稿仍需用户接受并保存。停止后暂停手机控制，方便播放检查；接受／放弃草稿后，重新对准可恢复控制。

同步使用 WebSocket（手机姿态 30 Hz，录制采样为 30 fps），便于双向命令确认和自动
重连。局域网中转和服务端都只放行手机页及配对／同步接口，手机不能读取项目文件、
项目列表或操作模型。预览长边默认 480，可在手机设置中选 360、480、720 像素。电脑有新渲染画面时异步编码 JPEG，每秒上限 24 帧，每帧上限 60 KiB，同时最多两帧等待显示确认。
关闭预览会停止发送画面；自动 HTTPS 下画面经过 localhost.run。
摇杆在手机端积分为累计量：gesture 前四项保留平移/升降/推拉，新增两项为累计摇移/俯仰，
可选 focal 字段指定焦距。支持旧四项消息；既有插值与逐帧录制不变。
新增 frame/telemetry 仅允许主电脑发给已配对手机，preview 为开关与逐帧确认。

#### 本机连接诊断

1. 在 Mac 上打开 `http://127.0.0.1:18767`（或同端口的 localhost 地址）。保持 SSH 隧道和上面的中转脚本运行。手机连同一 Wi-Fi，按上文安装、信任 CA。只打开一个项目标签页，选择「连接手机 → 高级：局域网连接」，填入脚本打印的 HTTPS 地址并扫码。
2. 打开电脑配对框和手机设置抽屉里的「连接诊断」。等到两边显示「本机直连」、RTT 出现数字。手机用受信任的 HTTPS/WSS，电脑经仅监听回环的 8444 端口连接同一中转。实时姿态、命令、确认和图像在 Mac 内转发。集群仍负责配对、控制连接及令牌复核。中转在加入、每十秒及对端离开时复核，任一端收到集群撤销便关闭本地连接。电脑中转不可达或打开第二个同项目电脑页时自动显示「经集群中转」。
3. 默认 480 像素，先静置 5 秒，再连续左右转动 15 秒、推左摇杆 5 秒、拨动焦距转盘。点「复制诊断结果」。在相同机位以 360 像素再做一遍。要对照集群链路，可在第二个电脑标签页打开同一副本，确认面板显示「经集群中转」后重复。记录两组结果的手机型号、分辨率和 Wi-Fi。
4. 渲染 fps 是电脑实际完成绘制的次数。姿态 P50/P95 从传感器事件到电脑应用相机并完成绘制；画面 P50/P95 从截图开始到手机解码后进入下一次显示刷新。用两端互发的四个时间戳，从最近 24 次采样中选择 RTT 最低的 3 次校时。单向耗时是估计值，空值表示尚未采到数据。渲染 fps 低而 RTT 稳定时，先简化场景；尝试降低预览分辨率以减少编码开销。渲染快而 RTT 与两项 P95 同时升高时，检查 Wi-Fi 和链路；若只有「截取到显示」高，比较 360 和 480 的结果。

二进制帧使用 2 字节大端无符号头长（1–2048），接 UTF-8 JSON 和 JPEG 原始字节。JSON 包含 v、type=frame、project、接收方对应的 token、seq、captured（电脑单调时钟对应的 epoch 毫秒）、width、height、aspect 和取景器元数据（t、duration、focal、camera、shot、recording）。每跳用接收方令牌重封装；项目、方向、元数据、JPEG 标识、尺寸和长度均受校验。

常见问题：

- 自动连接失败：确认手机和服务器可以访问 localhost.run，点“重新生成二维码”；
  旧链接失效时重新扫码。
- 局域网扫码打不开：检查是否同一 Wi-Fi、是否启用了访客网络／客户端隔离、电脑防火墙
  是否允许 8443、SSH 隧道是否仍连接；集群端口不应直接向局域网开放。
- 证书不信任：安装并完全信任 CA，确保 URL 的 IP 与证书一致。电脑 IP 改变时用
  新的 `--ip` 重启中转，再生成二维码。OpenSSL 叶证书有效 90 天，到期后删除本地
  `phone.pem` 再运行即可重签；CA 有效一年。使用结束后可删除手机上的 CA 信任。
- iOS 没有弹出权限：必须点页面按钮；检查 Safari 网站的“动作与方向”权限，
  重新允许后刷新。没有传感器或拒绝授权时仍可锁定方向并使用手势。
- 显示已断开：保持两端页面在前台；系统后台可能暂停传感器／网络。短暂网络中断
  自动重连；配对过期、服务重启或主动断开后，需要电脑重新生成二维码。
- 机位没有保存：录制只生成草稿，先在导演台接受。没有接受之前不要关闭电脑页。

### English

Default: LAN bridge. Put the computer and phone on the same Wi-Fi, start the phone
bridge on the computer and trust its local CA on the phone once (see **LAN bridge** below).
Then open a project, click **Connect phone**, enter the bridge address, create the QR code,
scan it and tap **Allow motion and orientation**. Keep the desktop and its existing SSH connection open.

#### Optional: automatic connection (off by default)

**Off by default.** Automatic connection sends pairing data, phone motion and viewfinder
images through the third-party service localhost.run; HTTPS ends at their side, so they can
see this content. Opening a reverse tunnel from a university or company cluster to an outside
service may break its acceptable-use rules, so check first. To enable it, whoever runs the
workbench sets `POOH_PHONE_PUBLIC_RELAY=1` and restarts it; **Connect phone** then shows an
automatic option that each user must acknowledge before it is used.

Automatic pairing uses a temporary trusted HTTPS address from
[localhost.run](https://localhost.run/docs).
The server uses its existing OpenSSH client with a pinned server host key. It does
not download software, read user SSH keys, or require an account.
The phone and server need internet access, but need not share Wi-Fi. Control messages
pass through localhost.run, so latency depends on the network and may exceed 100 ms.
Only a separate phone API listener is exposed; project files, the workbench and its
operations remain private. The tunnel closes after a minute without pending pairing
or an online desktop session. Free tunnels are temporary development services with
no availability guarantee. Retry a failed connection or use the LAN option below.

#### LAN bridge (default)

Connect the computer and phone to the same Wi-Fi. Keep your existing SSH tunnel
open (for example, computer `127.0.0.1:18767` to cluster `127.0.0.1:8767`). On your
**own computer**, in a copy of this repository, run:

```sh
python3 scripts/phone_bridge.py --upstream 18767 --port 8443
```

Run the updated checkout on the Mac so the bridge can import the matching shared protocol validator. No Python dependencies are needed. Certificate generation uses an installed
`mkcert`, or the system `openssl` command. It does not download tools or change
trust stores automatically. Under **Connect phone → Advanced: LAN connection**,
paste the printed HTTPS address and click **Create LAN pairing code**. Disconnect
an existing automatic pairing first. If a VPN address was detected, add
`--ip YOUR_LAN_IP`. Send only the CA certificate (`phone-ca.crt`), never private keys,
to the phone using AirDrop/USB or the printed certificate download URL.

On iPhone, install the certificate in **Settings → Profile Downloaded**, then enable
full trust in **General → About → Certificate Trust Settings**. On Android, install
it under **Security → Encryption & credentials → Install a certificate → CA
certificate** (names vary by manufacturer). Confirm HTTPS opens without warnings.
Scan the desktop QR code, compare the six-digit verification code, and tap **Allow
motion and orientation**. QR tokens expire after ten minutes and work once; the
six-digit code is for visual verification, not authentication.

Landscape live view uses the left stick for movement and the right stick for lift/pan.
With the gyroscope locked, the right stick controls tilt/pan. A vertical focal dial
snaps at 14/24/35/50/85 mm, with vibration where supported. Pinch always dollies;
two-finger vertical dragging raises/lowers the camera. Review plays the latest draft.
The settings drawer stores sensitivity, smoothing, speed and display preferences. Recenter establishes a new zero;
lock orientation to use gestures alone. Sensitivity and smoothing are adjustable.
Record from the current playhead at 30 fps, up to the director timeline's 60-second
limit. Stop creates a new handheld camera draft using the existing Accept/Discard
workflow. A snapshot creates a stationary draft. Finish an existing draft first.
The recorded keys keep absolute timeline times, position, roll, and focal length.
Phone control pauses after creating a draft so you can review playback; Recenter
resumes it after accepting/discarding the draft. A dropped phone connection preserves the received take as a draft on
the computer. Keep the desktop open and accept/save before closing or switching projects.

WebSocket supplies bidirectional acknowledgements and reconnects; the bridge and
server allow only phone controls, not project data or model operations. There is
a binary JPEG preview with a selectable 360/480/720-pixel long edge (default 480).
A new render triggers asynchronous capture up to 24 fps, with a 60 KiB JPEG limit and at most two outstanding frames.
The binary envelope starts with a two-byte unsigned big-endian JSON header length (1–2048), UTF-8 JSON, then raw JPEG. The header contains v, type=frame, project, recipient token, seq, captured (desktop epoch milliseconds from its monotonic clock), width, height, aspect, t, duration, focal, camera, shot and recording. The relay validates the sender, role, project, sequence, metadata, JPEG dimensions and payload length before rewriting the recipient token.

**Mac and phone measurement.** Open the workbench at HTTP 127.0.0.1 or localhost on your tunnel port. Run the bridge on the Mac, trust its CA on the phone, and scan the LAN QR using a single desktop tab with a disposable test project. Phone WSS and the desktop loopback-only WebSocket (8444) meet at this bridge. The cluster handles pairing and revocation. Grants are checked on join, every ten seconds and on peer departure. Commands, poses, acknowledgements and images travel locally while both peers are eligible. An unavailable local listener or an additional desktop tab switches the data path to the cluster.

Open **Connection diagnostics** on the desktop and in phone settings. Wait for **Local bridge** and an RTT reading. Hold still for 5 s, turn steadily for 15 s, move the left stick for 5 s, then turn the focal dial. Copy the report at 480 and 360 pixels. For a cluster comparison, open the same project copy in a second desktop tab, verify the route label and repeat. Send both reports, phone model, resolution and Wi-Fi details.

Render fps counts completed desktop draws. Pose P50/P95 measures sensor sample to applied camera draw. Frame P50/P95 measures capture to the display refresh following image decode. Each endpoint estimates clock offset from the three lowest-delay four-timestamp exchanges among the latest 24. An empty reading needs more samples. Low render fps with stable RTT suggests simplifying the scene; try a lower preview resolution to reduce encoding work. High RTT and high P95 with stable rendering suggest the network path. If only capture-to-display is slow, compare resolutions to isolate encoding and display costs.

Turning preview off stops frame transmission. Automatic HTTPS relays these images
through localhost.run. The displayed latency is heartbeat round-trip time (RTT).
Pose messages run at 30 Hz, matching the unchanged 30 fps recording rate.
Joystick velocities are integrated on the phone into cumulative gesture counters:
two extra counters encode pan/tilt, and optional focal sets lens length. Old four-counter
messages remain compatible. Frame/telemetry messages flow only from the primary desktop
to the paired phone; preview messages carry enable/receipt information.

With portrait rotation locked, tap the horizontal phone icon at the top right and hold the phone sideways. Tap it again to return to portrait.

For automatic pairing, check internet access to localhost.run and retry.
For the LAN bridge, check the same Wi-Fi, guest-network client isolation, firewall
port 8443, and the existing SSH tunnel. Trust the CA fully rather than bypassing a
certificate warning. Re-run with the correct `--ip` if the computer address changes.
OpenSSL leaf certificates last 90 days; remove local `phone.pem` to regenerate one;
the CA lasts a year. Remove the phone's CA trust when finished. On iOS, grant Motion
and Orientation in Safari settings and tap the permission button again. Without a
sensor, lock orientation and use gestures. Keep both pages foregrounded; a restart,
expired pairing, or explicit disconnect needs a new QR code. Recording only creates
a draft: accept it in the director before closing the page.


When OpenSSL creates the bridge CA, its name constraints cover RFC 1918 and
IPv4 loopback networks and localhost. If the bridge replaces an older root,
remove the old root from the phone and install the new one. The mkcert path
uses the computer's general-purpose mkcert root.

### Optional CPU features for long-video grouping

The video inspector works with the standard installation. Install the optional
runtime and put the Model Zoo SqueezeNet 1.1 weights in Pooh's local cache to add
pretrained ImageNet features to the scene and location estimates.

```sh
python -m pip install -c constraints-py312.txt '.[scene-grouping]'
mkdir -p ~/.cache/pooh/scene-features
curl -fL https://media.githubusercontent.com/media/onnx/models/main/validated/vision/classification/squeezenet/model/squeezenet1.1-7.onnx \
  -o ~/.cache/pooh/scene-features/squeezenet1.1-7.onnx
```

The SHA-256 of the tested weights is
`1eeff551a67ae8d565ca33b572fc4b66e3ef357b0eb2863bb9ff47a918cc4088`.
Set `POOH_VIDEO_SCENE_MODEL` to use another location for this SqueezeNet
export. A missing or unavailable runtime or weights file falls back to local
colour and spatial features. Pooh does not download weights during inspection.

The [ONNX Model Zoo SqueezeNet export](https://github.com/onnx/models/tree/main/validated/vision/classification/squeezenet)
uses Apache-2.0. The [opencv-python package](https://github.com/opencv/opencv-python#licensing)
uses MIT for the packaging, with Apache-2.0 OpenCV and its bundled third-party
notices. Pooh does not distribute the optional weights.

### 长视频分组的可选 CPU 特征

可以按上面的命令安装 `scene-grouping` 依赖，并将 SqueezeNet 1.1 权重放在本地缓存。
缺少依赖或权重时，使用颜色和低分辨率结构特征。
