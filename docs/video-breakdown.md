# Video import and breakdown

When the import dialog uploads a video, the server inspects it locally with
FFprobe and FFmpeg. The defaults suggest a breakdown when the video exceeds
90 seconds or 12 detected shots, or when the local estimate finds multiple
locations. Change these thresholds and the FFmpeg cut threshold (default 0.20) under
**Long video inspection settings** in the import dialog.

The inspection keeps the existing hard cuts and adds two types of gradual
transition. A fade through black records the dark interval and starts the
next shot when its image first becomes visible. A cross dissolve records the
overlap interval and uses the point where the incoming frame contributes
roughly half. These are strong hints for a possible location or time change.
The shot list shows the type and interval. An older, already-opened breakdown
keeps its existing shot numbering and edits.


The shot list is saved with its source video. Reopen it from **Video breakdown**
under **Input video**. New breakdowns first use the edited timeline to find
continuous scenes, then group recurring scenes into physical locations. The
local detector combines transitions and visual context. It keeps alternating
camera angles in one scene when the same view returns. The scene headers show
their time and supporting evidence. Drag location headers to combine them.
Within a scene, split at a later shot or merge the scene into the preceding one.
On GPU installations the shot selection can span multiple periods. The import
prompt also offers extraction of a continuous range.

Each shot uses up to three local thumbnails. The optional SqueezeNet CPU
features described in [INSTALL.md](INSTALL.md) supplement the colour and
layout cues. Without the model or its runtime, the inspector uses the colour
and layout cues by themselves. Establishing-view and lighting labels are
heuristic hints.

Codex review is enabled by default in the breakdown choice on installations
that support execution. The checkbox and estimate are shown before any upload
to the model. The breakdown uses `gpt-6.2-astra` with `medium` effort by default.
Edit either in **Organizer settings**. Changes apply to upcoming batches. Every
attempt records its model, effort, timeout and model time. Medium currently
uses a 420-second timeout for the model call, after local preparation and queuing.

For new breakdowns, each batch covers at most eight scenes. Most scenes supply
three to six labelled representatives assembled into one contact sheet. Up to
four earlier scenes provide reference locations. The reply can name or move a
scene, merge it with its preceding scene, or split before a representative shot.
Results update as batches finish. Pause finishes the current batch and blocks the
next one. Failed batches can be retried, and an accepted batch reply can be
undone. Manual edits are retained. Older saved breakdowns can still use their
original shot-level organizer and retain their original numbering.

**Use selection for modeling** creates a project from selected video ranges.
The import prompt also offers extraction of a continuous range.

## Experimental 3D location verification / 实验性场地 3D 核验

This experiment is off by default. To enable it, start the workbench with
`POOH_EXPERIMENTAL_LOCATION_3D=1`. Use a workbench with a configured geometry model
and OpenCV installed in the GPU worker's Python environment. On that workbench,
**Use selection for modeling** opens a 3D verification run in a new project.

The experiment samples actual decoder frames within a shared geometry batch
budget. It tests background correspondences and bidirectional reprojection
across shots. Only located shots become cameras in the director's timeline.
Repetitive sets, little shared background, motion and tight close-ups can
leave many cameras unresolved. The estimated point cloud has no surveyed scale
or gravity calibration. Merge suggestions wait for confirmation. The evidence
records the frame sampling decisions, measurements and unlocated shots.

默认关闭。启动工作台时设置 `POOH_EXPERIMENTAL_LOCATION_3D=1` 即可启用。需要已配置的
几何模型，并在 GPU 工作进程的 Python 环境安装 OpenCV。启用后，「用这些建模」会在
新项目中启动核验。功能按联合批次上限抽取原片帧，用背景共视和双向重投影定位机位。
特写、重复布景、运动或共享背景太少时，部分机位可能无法定位。点云比例、重力方向
未经实测。合并建议须人工确认，可以查看抽帧、测量和未定位记录。

Run the offline tests with `scripts/check.py`. The browser acceptance driver
takes a synthetic input under `scripts/platform_run.py --video-breakdown`.
Use `--breakdown-native` to exercise the connected account on a synthetic sample.
Use a separate output directory for each run.

关闭实验功能时，选中的镜头按原来的流程提取为视频片段。长视频拆解可在「输入视频」中重开，
显示硬切、淡出淡入和叠化。中英文界面都支持按场地、场次和镜头查看与编辑。
