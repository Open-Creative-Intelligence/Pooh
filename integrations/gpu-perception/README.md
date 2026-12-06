# GPU perception · GPU 分析

**English** · [中文](#中文)

## Turn it on in the workbench

On a machine with an NVIDIA GPU, **更多工具 → 3D 先验** shows a checklist (hidden without a GPU). SAM 3 and VGGT-Omega weights must be requested by you on Hugging Face; paste an access token in the checklist to download them. The token is passed only to the download process and never written to disk. VGGT-Omega also needs you to confirm its non-commercial research licence. A hand-written `runtime/gpu-perception.json` (or the file named by `POOH_GPU_CONFIG`) takes precedence over the installed environment.

## Analysis during import

Follow the [GPU installation guide](../../docs/INSTALL.md#2-gpu-analysis-optional-experimental) for model environments, checkpoints and configuration. Select the geometry model in the import window. GPU analysis becomes available when it can run alongside SAM 3. Video also requires FFmpeg and ffprobe.

| Import | Available GPU analysis | Without GPU analysis |
|---|---|---|
| One image | Depth and camera from the selected geometry model, plus SAM 3 masks | Modeling from the photo |
| Several images | Cameras and point cloud from the geometry model, plus SAM 3 segmentation | Modeling from the photos |
| Video | Cameras and point cloud, SAM 3 tracking and optional body analysis | Modeling from sampled source frames |

Video sampling uses original decoded frames and timestamps. Dense sampling retains the first and last frames and covers the clip within the configured frame budget. The worker joins overlapping geometry batches at shared frames. GPU jobs run one at a time and keep intermediate files under the project's `work/perception/`.

For a standalone worker run, import its ZIP from the workbench's import window. Existing MoGe measurement evidence can still be read after import. See [single-image spatial evidence](../../docs/single-image-evidence.md) for the separate exporter and packaging workflow.

## Geometry model: VGGT-Omega (default) or Depth Anything 3

| Model | Licence | Commercial use |
|---|---|---|
| VGGT-Omega | FAIR Noncommercial Research License | no |
| DA3-SMALL, DA3-BASE | Apache-2.0 | yes |
| DA3-LARGE(-1.1), DA3-GIANT(-1.1), DA3NESTED | CC BY-NC 4.0 | no |

The licence is inferred from the DA3 weight folder name; unrecognised names are treated as non-commercial. Non-commercial models appear only after research use is confirmed in the config (`vggt_research_use`, `da3_research_use`). When both run on the server, the import window shows a dropdown with the chosen model's licence.

Both models give the same output on their own preprocessed grid: per-frame RGB, camera-Z depth, confidence, OpenCV world-to-camera and intrinsics. `frames/*.jpg` stores that grid and SAM 3 and hand-drawn boxes are aligned to it. Longer videos use the same overlapping batches, stitched on shared frames. `geometry_model` in the manifest records the model and licence, and `research_only` follows the licence. DA3 code does not need to be installed into the GPU environment: give its paths in `geometry_paths.da3`, and put the weights folder (`config.json`, `model.safetensors`) in `checkpoints.da3`. The exact clone, revision and overlay commands are in [INSTALL.md](../../docs/INSTALL.md), section 2.5. Manual run: `python -m spatial_harness.reconstruction.worker VIDEO OUT --geometry da3 --geometry-checkpoint ... --geometry-path ... --sam-checkpoint ... --prompts person`.

## Optional: SAM 3D Body

For people in video, SAM 3D Body estimates per-frame body facing and limb pose from SAM 3's person masks and boxes and each frame's camera intrinsics. Results go into the bundle's `body/` folder.

- `measure_video_actor_routes` adds `torso_facing` per frame. `view_yaw_deg` and `previs_facing` share one convention: 0 faces the camera, positive turns to screen right.
- Facing is lightly smoothed in VGGT-Omega's world frame, so camera pans are not read as turns; smoothing never crosses a cut. A frame differing from its neighbours by more than 120° is marked `suspected_flip` and needs checking against the original.
- `measure_video_actor_poses` turns the body records into per-part directions that `previs_person.follow()` applies to the figure.
- Licence: code and weights under the SAM License (commercial use and redistribution allowed). The weights are gated: request `facebook/sam-3d-body-dinov3` on Hugging Face.

Use the [SAM 3D Body installation steps](../../docs/INSTALL.md#23-sam-3d-body-environment-body-facing-and-limb-pose) and add a `sam3d_body` block to `gpu-perception.json`. If this step fails, the bundle still imports without facing. To add it to an existing bundle: `python -m spatial_harness.reconstruction.body_pass BUNDLE_DIR --code ... --checkpoint ... --mhr ... --zip`.

## Licences before production

- SAM 3 code and weights are public; weights need Hugging Face access and use the SAM License, not MIT or Apache.
- VGGT-Omega's FAIR Noncommercial Research License restricts commercial use, including outputs and results. Commercial product development or a free beta is not automatically non-commercial research. `--research-use` only states intent; it grants no rights.
- For a commercial release, obtain a suitable licence or switch the geometry model (DA3-BASE). The inference adapter is separate from the bundle format.

## Data format and coordinates

- `frames/*.jpg` are the pixels after VGGT-Omega preprocessing; SAM runs on the same grid.
- Depth is camera-Z depth; back-project with the frame's K and world-to-camera, then apply diag(1,-1,-1) once for the whole scene. The world frame has no gravity estimate and unknown scale.
- `objects/<id>/<frame>.ply` is the visible surface of one track per frame. `residual/<frame>.ply` is everything outside the masks; it is not guaranteed to be static background.
- `scene.ply` previews only the first moment. `manifest.json` stores times, cameras, object paths, hashes, unknowns and the research flag.
- The agent reads a compact summary through `inspect_reconstructed_objects`, then the PLYs and photos it needs. The editable mesh is still built by the coding agent; the scan is not the white model.
- Import limits: 256 MB ZIP upload (256,000,000 bytes), 4 GB unpacked (4,000,000,000 bytes), 20,000 archive entries. No code, path traversal or symbolic links.

## Dynamic white-model workflow

1. `inspect_reconstructed_objects` chooses tracks and representative frames.
2. `analyze_object_motion` runs a bounded local ICP: rigid transforms, two-way point support, residuals, missing frames. No model image tokens are used.
3. The agent builds the white model in code at the representative frames; all objects share coordinates, scale and time origin.
4. `begin_scene_animation` re-validates and archives the passed static constraints. `animate_scene_object` then binds an existing mesh as `rigid` keyframes, `deform` shape keys or `skeleton` animation.
5. `validate_scene_motion` measures, frame by frame, the distance from visible points to sampled mesh vertices, and renders first, middle and last frames that the agent must look at. A failed result is not an accepted scene.
6. The exported `.blend` keeps editable keyframes, shape keys and bones; the `.glb` plays, pauses and scrubs on the web timeline.

`deform` passes bounded local displacements to the coded mesh and keeps its topology; it is not a general non-rigid reconstruction model. Failed rigid registration, missing frames, existing animation or abnormal bone lengths refuse the binding; motion is never invented. Symmetric objects, occlusion, identity switches and camera drift still need a person to check.

## Optional MediaPipe pose

Install `mediapipe` in a separate environment, download and review the official Pose Landmarker `.task` weights, and set the `pose` block in `gpu-perception.json`. MediaPipe is the fallback when SAM 3D Body has no estimate. Detection runs on crops of SAM's person masks; 2D keypoints are lifted with the same grid's mask and depth. MediaPipe's hip-centred world landmarks are never used as scene coordinates. Low-confidence keypoints are null; unstable bone lengths or missing joints refuse the binding.


## 中文

## 在工作台里开启

在有 NVIDIA 显卡的机器上，可从「更多工具 → 3D 先验」安装运行环境，并在 Hugging Face 申请访问后下载 SAM 3 和 VGGT-Ω 权重。令牌只传给对应的下载进程。使用 VGGT-Ω 前需确认其非商业研究许可适用于你的用途。

按照[安装指南](../../docs/INSTALL.md#2-gpu-分析可选实验性)也可以手动准备模型环境并填写配置。手写的 `runtime/gpu-perception.json`（或 `POOH_GPU_CONFIG` 指定的文件）优先于工作台管理的环境。

## 导入时分析

几何模型和 SAM 3 就绪后，可在导入窗口选择 GPU 分析。视频还需要 FFmpeg 和 ffprobe。

| 导入 | 启用 GPU 分析 | 无 GPU 分析 |
|---|---|---|
| 一张图片 | 选定几何模型的深度和相机、SAM 3 分割 | 按原图建模 |
| 多张图片 | 选定几何模型的相机和点云、SAM 3 分割 | 按照片建模 |
| 视频 | 相机、点云、SAM 3 跟踪和可选人体分析 | 按采样的源帧建模 |

视频分析使用原始解码帧和时间戳。密集采样在配置的帧数上限内覆盖全片并保留首尾帧。几何结果按重叠批次的共享帧拼接。同一时间运行一个 GPU 任务，中间文件保存在项目的 `work/perception/`。

独立运行 worker 后，可在导入窗口选择它生成的 ZIP。已导入的 MoGe 量测资料仍可读取。独立导出与打包流程见[单图空间证据](../../docs/single-image-evidence.md)。

## 几何模型：VGGT-Ω（默认）或 Depth Anything 3

深度、相机和点云这一步可以用 VGGT-Ω，也可以用 Depth Anything 3（DA3）。默认用 VGGT-Ω。服务器上两个都能跑时，导入窗口里「相机与点云」这一行会出现下拉框，并显示所选模型的许可。上次的选择记在浏览器里。

| 模型 | 许可 | 可商用 |
|---|---|---|
| VGGT-Ω | FAIR Noncommercial Research License | 否 |
| DA3-SMALL、DA3-BASE | Apache-2.0 | 是 |
| DA3-LARGE(-1.1)、DA3-GIANT(-1.1)、DA3NESTED | CC BY-NC 4.0 | 否 |

许可按 DA3 权重文件夹的名字判断，名字认不出来的一律按非商业处理。非商业模型要在配置里确认研究用途才会出现：VGGT-Ω 用 `vggt_research_use`，DA3 用 `da3_research_use`。

两个模型的输出相同：都在各自预处理后的网格上，给出逐帧 RGB、相机 Z 深度、置信度、OpenCV world-to-camera 和内参。`frames/*.jpg` 就保存这个网格，SAM 3 和手画框都对齐到它上面。DA3 以第一帧作为参考视角，与 VGGT-Ω 一致。超过一批的视频用同样的重叠分批，按共享帧拼接。manifest 的 `geometry_model` 写明所用模型和许可，`research_only` 随许可变化：只有可商用模型的结果会被标成非研究用途。

DA3 的代码不用装进 GPU 环境。在配置里给出它的路径即可，worker 运行时会把这些路径加入导入路径：

```json
"checkpoints": {"da3": "/weights/DA3-BASE"},
"geometry_paths": {"da3": ["/code/Depth-Anything-3/src", "/path/da3-overlay"]},
"geometry_model": "vggt_omega"
```

`checkpoints.da3` 指向的文件夹要有 `config.json` 和 `model.safetensors`（`hf download depth-anything/DA3-BASE --local-dir ...`）。overlay 目录里装 DA3 运行时缺的轻量依赖；完整、固定版本的安装命令见 [INSTALL.md](../../docs/INSTALL.md) 第 2.5 节。装进单独的 overlay 目录，不会改动现有的 SAM 3 / VGGT-Ω 环境。

手动运行：`python -m spatial_harness.reconstruction.worker VIDEO OUT --geometry da3 --geometry-checkpoint /weights/DA3-BASE --geometry-path ... --sam-checkpoint ... --prompts person`。

## 可选：SAM 3D Body 躯干朝向和四肢姿势

SAM 3D Body 根据 SAM 3 的人物掩码、框和每帧的相机内参，估计视频里人物的躯干朝向和四肢姿势。结果写入证据包的 `body/` 目录。

- 用法：`measure_video_actor_routes` 的每帧结果会多一项 `torso_facing`。`view_yaw_deg` 和 `previs_facing` 用同一套约定：0 表示正对镜头，正值表示转向画面右侧。
- 平滑：在 VGGT-Ω 的世界坐标里做轻度平滑，所以镜头摇动不会被当成人物转身；平滑不会跨过剪辑点。
- 前后翻转：单帧和前后邻帧方向相差超过 120° 时，标为 `suspected_flip`，这一帧不参与平滑，需要回原片核对。
- `measure_video_actor_poses` 从人体记录中读取四肢方向，人物位置继续用路线测量。
- 许可：代码和权重都在 SAM License 下，允许商用和再分发。权重是 gated 的，要先在 Hugging Face 申请 `facebook/sam-3d-body-dinov3` 的访问权限。

按[安装指南](../../docs/INSTALL.md#2-gpu-分析可选实验性)准备独立的 SAM 3D Body 环境和权重。

在 `gpu-perception.json` 里加上下面这段，导入时就会自动运行。这一步失败时，工作台仍会导入已有的空间证据：

```json
"sam3d_body": {"python": "/path/sam3db-venv/bin/python", "code": "/path/sam-3d-body",
               "checkpoint": "/path/sam-3d-body-dinov3/model.ckpt", "mhr": "/path/sam-3d-body-dinov3/assets/mhr_model.pt"}
```

给已有的包补跑：

```sh
PYTHONPATH=src sam3db-venv/bin/python -m spatial_harness.reconstruction.body_pass BUNDLE_DIR \
  --code /path/sam-3d-body --checkpoint .../model.ckpt --mhr .../assets/mhr_model.pt --zip
```

## 许可先于生产部署

- [SAM 3 官方代码](https://github.com/facebookresearch/sam3) 和权重公开提供，权重需要 Hugging Face 授权访问，适用 [SAM License](https://github.com/facebookresearch/sam3/blob/main/LICENSE)，不是 MIT/Apache 的通用许可。
- [VGGT-Ω 官方代码](https://github.com/facebookresearch/vggt-omega) 和权重同样需要核对访问条件；当前 [FAIR Noncommercial Research License](https://github.com/facebookresearch/vggt-omega/blob/main/LICENSE) 限制商业使用，包含输出和结果。商业产品开发/免费内测并不自动属于许可允许的非商业研究。`--research-use` 只是显式用途标识，不会授予额外权利。
- 要做商业发布，需要取得适当许可或替换几何模型。推理 adapter 与结果包协议分离，后续可替换 predict_geometry，不影响产品读取结构。

## 独立运行空间证据 worker

按[安装指南](../../docs/INSTALL.md#2-gpu-分析可选实验性)准备独立的 GPU 环境、模型依赖和官方权重。

源代码复制到 GPU 后，在 spatial-harness 根目录运行，不需要安装工作台的完整依赖：

```sh
PYTHONPATH=src python -m spatial_harness.reconstruction.worker \
  /data/input.mp4 /data/result-run-001 \
  --omega-checkpoint /weights/vggt_omega_1b_512.pt \
  --sam-checkpoint /weights/sam3.pt \
  --prompts person chair table \
  --frames 16 --resolution 512 --research-use
```

输出 `/data/result-run-001.zip`。把 ZIP 放进工作台的导入窗口，即可导入点云和配准参考图。跨机器时可用自己的文件传输方式取回 ZIP。

上面的命令使用 16 个采样帧。先用短片段和较少帧做显存/速度测试；两个模型分阶段加载，仍不能保证某个 GPU 显存一定足够。快速运动、长遮挡、稀疏抽帧可能导致 ID 切换。SAM 分割依赖提示词，这不是视频所有物体的完备枚举。

## 数据协议与坐标

- `frames/*.jpg` 是 VGGT-Ω 实际预处理后的像素，SAM 在同一图像网格上推理，避免裁剪/缩放错位。
- 深度是相机 Z 深度；使用该帧 K 和 world-to-camera 反投影。统一再乘 diag(1,-1,-1)，同时更新相机变换；不能对每个对象独立 fit 或缩放。这个世界坐标没有估计重力，尺度也未知。
- `objects/<id>/<frame>.ply` 是同一 track 的逐帧可见表面。ID 在单一提示会话中保持，跨提示有命名空间但不做实体去重。`motion=unknown`：尚未做刚体运动估计、人体骨骼、非刚性配准或稠密跨帧点对应。
- `residual/<frame>.ply` 是未被这些掩码覆盖的点，不能宣称是静态背景。动态对象没有跨帧融合。
- `scene.ply` 只预览第一时刻，不是把所有动态姿态叠起来。对象摘要选择可用点最多的一帧作为建模候选，需视觉复核。
- `manifest.json` 保存时间、相机、对象路径、包内哈希、未知项和研究许可标记。depth_conf 的分位数过滤不是校准概率。

产品中 Agent 通过 `inspect_reconstructed_objects` 获取紧凑摘要，再读取需要的 PLY 与照片；不把整份点云坐标塞进 prompt。最终仍应由 coding agent 建立可编辑网格，不能把输入扫描当作白模。

导入上限为 256 MB ZIP 上传体积（256,000,000 字节）、4 GB 解压体积（4,000,000,000 字节）和 20,000 个归档条目。包不允许代码、路径穿越或符号链接。输入更大时缩短片段/减少抽样帧。导入只提供结构约束，不是几何真值或质量验收。

## 动态白模流程

工作台导入视频时可以选择「动态白模 · 4D」。工具流程：

1. `inspect_reconstructed_objects` 选择轨迹与代表帧。
2. `analyze_object_motion` 本地做有界 ICP：返回刚体变换、双向点支持率、残差、缺帧；不消耗模型图像 token。
3. Agent 在代表帧位置用代码搭建连续白模；所有物体共享坐标、尺度和时间原点。
4. `begin_scene_animation` 重新验证并归档已通过的静态约束，再用 `animate_scene_object` 把现有网格绑定为 `rigid` 关键帧、`deform` 形态键或 `skeleton` 骨骼动画。
5. `validate_scene_motion` 逐帧计算可见点到采样网格顶点的距离并输出首、中、末三幅渲染，Agent 必须查看。失败结果不是已验收场景。
6. 导出的 `.blend` 可以编辑关键帧/形态键/骨骼；`.glb` 在网页时间轴播放、暂停和拖动。

`deform` 把局部有界位移传给代码创建的网格，保留拓扑；它不是通用非刚性重建模型。不可见区域保持原形。刚体配准失败、缺帧、已有动画、骨长异常会拒绝绑定，需要更好证据或新的候选版本，不会自动编造动作。对称物体、遮挡、身份切换、相机漂移仍需要人工检查。

### 可选人物姿态

按[安装指南](../../docs/INSTALL.md#2-gpu-分析可选实验性)配置 `pose` 后，工作台可在 SAM 3D Body 缺少估计的帧使用 MediaPipe。人物检测使用 SAM 对象区域裁切图。同一图像网格上的深度与掩码用于将 2D 关键点换算到共享坐标。低置信度或缺失的关节保留为空，异常骨长需要复核。
