# Deployment example · 部署示例

**English** · [中文](#中文)

- Run `sbatch deploy/example/site.sbatch` from the installed checkout. Pass `--partition` to `sbatch` if your cluster requires a partition.
- The script uses `.venv/bin/python` and `runs/workbench` under the submitted checkout. Export `POOH_REPO_DIR`, `POOH_PYTHON` or `POOH_DATA_DIR` to override those paths. It inherits `PYTHONPATH`, `POOH_GPU_CONFIG` and executable settings such as `BLENDER_BIN`.
- `gpu-perception.example.json`: model paths for the optional GPU analysis (SAM 3, VGGT-Omega or Depth Anything 3, SAM 3D Body, MediaPipe Pose). Weights are not included; download them from their official sources and accept their licences (see [MODELS.md](../../docs/MODELS.md)). `vggt_research_use` and `da3_research_use` are `false`: set one to `true` only after you have confirmed that the model's non-commercial research licence applies to you. Until then the non-commercial model is not offered.
- `gpu-perception.da3-base.example.json`: the same with Depth Anything 3 BASE or SMALL (Apache-2.0) as the geometry model, for uses where VGGT-Omega's licence does not apply. The other models keep their own licences (see [MODELS.md](../../docs/MODELS.md)).
- Film generation backends: `integrations/video-backends/backends.example.json`.

Without a GPU config the workbench still runs: Codex builds white models from the uploaded pictures and sampled video frames.

## 中文

- 从完成安装的仓库根目录执行 `sbatch deploy/example/site.sbatch`。集群要求指定分区时，在 `sbatch` 命令中加上 `--partition`。
- 脚本默认使用提交目录下的 `.venv/bin/python` 和 `runs/workbench`。可通过 `POOH_REPO_DIR`、`POOH_PYTHON` 和 `POOH_DATA_DIR` 覆盖路径。脚本继承 `PYTHONPATH`、`POOH_GPU_CONFIG` 和 `BLENDER_BIN` 等程序设置。
- `gpu-perception.example.json`：可选 GPU 分析的模型路径（SAM 3、VGGT-Ω 或 Depth Anything 3、SAM 3D Body、MediaPipe Pose）。仓库不含权重，请从官方渠道下载，并接受各自的许可（见 [MODELS.md](../../docs/MODELS.md)）。`vggt_research_use` 和 `da3_research_use` 默认是 `false`：只有确认对应模型的非商业研究许可适用于你，才把它改成 `true`，在那之前不会提供这个模型。
- `gpu-perception.da3-base.example.json`：同样的配置，但几何模型换成 Depth Anything 3 BASE 或 SMALL（Apache-2.0），适合 VGGT-Ω 许可不适用的场合。其他模型仍按各自的许可证（见 [MODELS.md](../../docs/MODELS.md)）。
- 成片生成后端：`integrations/video-backends/backends.example.json`。

没有 GPU 配置时，工作台照样可以运行：Codex 根据上传的图片和视频抽帧建白模。
