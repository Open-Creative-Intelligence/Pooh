# Models and third-party components

Pooh ships **no model weights**. Each optional model is downloaded by you from its official source, under its own licence, and configured through the relevant adapter. Native GPU and video-backend examples are `deploy/example/gpu-perception.example.json` and `integrations/video-backends/backends.example.json`; the standalone MoGe exporter instead takes explicit CLI paths as described below. Several of these licences do not allow commercial use. You are responsible for following them, both for the models and, where a licence says so, for their outputs.

> Licence names were checked on the official repositories on 2026-11-30. The full SAM License and VGGT-Omega licence texts, and the MHR model-asset terms, still need to be read before any commercial use. This file is not legal advice.

| Component | Used for | Licence | Commercial use | Where |
|---|---|---|---|---|
| SAM 3 | object masks and tracks in video | SAM License | allowed under its terms | Meta, official repository |
| SAM 3D Body | body facing and limb pose | SAM License; weights gated on Hugging Face | allowed under its terms | Meta, official repository |
| MHR | body model used by SAM 3D Body | Apache-2.0 for the code ([LICENSE](https://github.com/facebookresearch/MHR/blob/main/LICENSE)); the downloaded model assets have no separate terms on the repository page, *to verify* | code: yes | official repository |
| DINOv3 | SAM 3D Body backbone | DINOv3 License ([LICENSE.md](https://github.com/facebookresearch/dinov3/blob/main/LICENSE.md)): redistribution under the same terms, acknowledgement in publications, no military, weapons or espionage use, weights gated | not banned, but restricted; read it before commercial use | Meta, official repository |
| VGGT-Omega | cameras, depth, point clouds | FAIR non-commercial research licence | **no** | official repository |
| Depth Anything 3 BASE / SMALL | cameras and depth (alternative) | Apache-2.0 | yes | Hugging Face |
| Depth Anything 3 LARGE / GIANT | cameras and depth (alternative) | CC BY-NC 4.0 | **no** | Hugging Face |
| MoGe 2 / 3 (standalone, opt-in) | read existing metric evidence; optionally create new depth/normal bundles outside native GPU import | MIT for MoGe code, with separately licensed dependencies; check the chosen checkpoint's model card and terms | depends on the selected code, dependencies and checkpoint terms | [official code and installation](https://github.com/microsoft/MoGe), [official model list](https://github.com/microsoft/MoGe#-pretrained-models), [Pooh workflow boundary](https://github.com/Open-Creative-Intelligence/Pooh/blob/main/docs/single-image-evidence.md) |
| SqueezeNet 1.1 (optional ONNX Model Zoo export) | CPU scene and location grouping / 长视频场次与场地的 CPU 分组特征 | Apache-2.0 | yes | [ONNX Model Zoo](https://github.com/onnx/models/tree/main/validated/vision/classification/squeezenet) |
| OpenCV and opencv-python-headless (optional) | ONNX inference and feature matching / ONNX 推理与特征匹配 | Apache-2.0 for OpenCV, MIT for the Python packaging, plus bundled third-party notices | under its terms | [OpenCV](https://opencv.org/license/), [Python packaging](https://github.com/opencv/opencv-python#licensing) |
| MediaPipe Pose | pose fallback without SAM 3D Body | Apache-2.0 | yes | Google |
| MiniMax H3 (optional film backend) | white film to finished film | MiniMax H3 licence; excludes several regions (at the time of writing the EU, UK, South Korea and USA) for the model and its outputs | restricted; read its LICENSE | MiniMax |
| Codex / ChatGPT | the agent that builds scenes; image generation | your own account and its terms | per your plan | OpenAI |
| Blender | modelling and rendering, run as a separate program | GPL | — | blender.org |
| three.js | 3D viewer (bundled) | MIT (`src/spatial_harness/app/web/vendor/THREE-LICENSE`) | yes | bundled |
| qrcode-generator (Kazuhiko Arase) | phone pairing QR code (bundled) | MIT (`src/spatial_harness/app/web/vendor/qrcode-LICENSE.txt`) | yes | bundled |
| skill helper scripts | Blender helpers (bundled) | MIT (`skills/pooh-world/scripts/vendor/*/LICENSE`) | yes | bundled |

The workbench marks results from non-commercial models as research-only (`research_only` in the evidence manifest). Choose Depth Anything 3 BASE as the geometry model if you need a commercially usable path.
