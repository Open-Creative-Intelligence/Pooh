# Single-image spatial evidence

GPU analysis in the import window runs the selected geometry model and SAM 3 on single photos and image sets through `spatial_harness.reconstruction.worker`. Camera depth is expressed in reconstruction units. Read the source grid, masks and frame-local high-confidence support in the reconstruction manifest.

## Existing metric bundles: compatibility only

Existing MoGe-derived `spatial-perception-v1` bundles can still be imported and inspected. Reading their arrays, masks, cameras and provenance does not require rerunning MoGe or downloading its weights. Preserve the original image/model hashes and coordinate/scale metadata. Use [the evidence reference](../skills/pooh-world/references/evidence/single-image-evidence.md) to check a historical bundle before measurement and reconstruction.

The native GPU import workflow above does not use MoGe. Do not send a normal photo import or director edit through the exporter below automatically.

## Advanced opt-in: produce a new metric bundle

The standalone `spatial_harness.reconstruction.moge_export` and `single_image` modules remain available for an explicitly requested external extraction. This is separate from the workbench's managed GPU setup. No MoGe installer, model environment or checkpoint is supplied by Pooh.

### Prerequisites and sources

- Use the official [Microsoft MoGe repository](https://github.com/microsoft/MoGe) and its [installation instructions](https://github.com/microsoft/MoGe#-installation) in a separate environment. The Pooh exporter requires CUDA-enabled PyTorch and a working CUDA GPU. Upstream requires Python 3.10 or newer; its MoGe-3 dependencies do not support macOS. Choose dependencies for the upstream revision and your driver, not the main workbench environment.
- Select code and weights of the same model version. `--model-version 2` imports `moge.model.v2`; `--model-version 3` imports `moge.model.v3`. The CLI accepts only versions 2 and 3. Obtain a local checkpoint from an official model entry such as [MoGe-2 ViT-L with normals](https://huggingface.co/Ruicheng/moge-2-vitl-normal) or [MoGe-3 ViT-L](https://huggingface.co/Ruicheng/moge-3-vitl). Pass its local file path as `MOGE_CHECKPOINT`; the example uses version 3.
- Record the upstream revision, model repository/revision and checkpoint hash. MoGe code is MIT with separately licensed dependencies; check the selected checkpoint's model card and terms as well. See [model sources](MODELS.md). Source documentation does not certify a particular dependency/checkpoint combination in Pooh.
- `MOGE_PYTHON` selects that environment. Expose Pooh's `src` directory through `PYTHONPATH` (or install the product modules into a compatible environment) so it can import `spatial_harness.reconstruction.moge_export`. Confirm `--help` and the matching `moge.model.v2`/`v3` import before inference.
- `SAM_PYTHON` selects a separately configured [SAM 3](https://github.com/facebookresearch/sam3) environment with its image predictor, CUDA dependencies and locally obtained checkpoint. Follow its access and licence requirements; `SAM_CHECKPOINT` must name that checkpoint. `PRODUCT_PYTHON` selects the configured Pooh environment for preparation and packaging. Keep product modules importable in the SAM environment too.

### Extraction and import

1. Inspect the source photo and choose segmentation labels for its visible objects.
2. Run `prepare` once to apply EXIF orientation and save a canonical RGB image. Every model must consume that exact pixel grid.
3. Export depth, camera points, validity, intrinsics and model normals when available. Segment the same image; retain overlapping or depth-free masks for review.
4. Pack the bundle. Hash, grid and reprojection mismatches must fail, rather than being hidden by moving points or resizing masks.
5. Import into a separate workbench project and inspect the original, masks and geometry before modeling. Completion of an evidence bundle does not create or accept a 3D scene.

Set the variables below to explicit local paths. `INPUT_IMAGE` is the original image and `RUN_DIR` is a new output directory outside the source checkout. Use the three environments described above; the workbench does not create them for you.

```bash
"$PRODUCT_PYTHON" -m spatial_harness.reconstruction.single_image prepare \
  --image "$INPUT_IMAGE" --output "$RUN_DIR/input"
"$MOGE_PYTHON" -m spatial_harness.reconstruction.moge_export \
  --images "$RUN_DIR/input/image.png" --model-version 3 \
  --checkpoint "$MOGE_CHECKPOINT" --resolution-level 5 --output "$RUN_DIR/metric"
"$SAM_PYTHON" -m spatial_harness.reconstruction.single_image sam \
  --image "$RUN_DIR/input/image.png" --checkpoint "$SAM_CHECKPOINT" \
  --prompts "table" "chair" "floor" "wall" --output "$RUN_DIR/sam"
"$PRODUCT_PYTHON" -m spatial_harness.reconstruction.single_image pack \
  --input-dir "$RUN_DIR/input" --metric-manifest "$RUN_DIR/metric/metric-depth.json" \
  --segmentation-manifest "$RUN_DIR/sam/segmentation.json" --output "$RUN_DIR/bundle"
```

Replace the example labels with observations of the current image. Run the models sequentially to release GPU memory between steps. Check the installed modules with `--help` before execution.

## Coordinates and validation

A single-image bundle uses the input camera as the origin; it does not recover a measured world pose or gravity. OpenCV camera points map to the glTF display convention with `[1,-1,-1]`, and camera-space normals receive rotation only. If the scene orientation or scale changes, transform all evidence and cameras together. Independent images need registration before fusion.

Metric values are model predictions. Without a measured length, absolute scale remains unverified. `time_basis=single_image_not_temporal` means there are no temporal observations.

`bundle/perception.zip` retains source images, masks, point clouds, encoded depth and metadata. Use raw floating-point arrays for measurement. Read depth scale and validity from metadata; decode normal previews only within their valid mask. Check source, model and output hashes.

A successful reprojection check establishes coordinate consistency, not scene accuracy. Keep unsupported hidden geometry explicit; missing depth must not become an unexplained hole in a visible floor or wall.

## Validation scope

`tests/test_single_image_evidence.py` covers preparation, packaging and import with synthetic data. `tests/test_gpu_perception.py` covers the MoGe exporter-to-packager contract with injected model results. Run `python scripts/check.py` for the offline suite. These checks do not download weights, run real MoGe/SAM inference or establish metric accuracy. For a new extraction, record actual model/environment versions, outputs and checks with that run.
