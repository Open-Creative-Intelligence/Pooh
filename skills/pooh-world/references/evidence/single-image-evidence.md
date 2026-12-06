# Single-image spatial evidence

Native single-image and multi-image GPU imports use the selected geometry model (VGGT-Ω or configured Depth Anything 3) and SAM 3. Check the project's model list, pixel grids and cameras, then inspect the original, visible SAM outline and high-confidence points covering the region. Camera-axis depth is in reconstruction units and the scale is unknown. Record separate evidence or inferences for the hidden back and real-world pose.

## Provenance of existing MoGe single-image bundles

This section describes reading existing evidence, not creating a new MoGe run. The native importer uses the selected geometry model and SAM 3; MoGe is not a default dependency. Do not install MoGe, fetch weights or regenerate evidence merely to open an old project.

1. Inventory the existing bundle or imported project. Preserve source-image, model and output hashes, camera metadata, pixel dimensions and scale status. Do not claim missing provenance was verified.
2. For an existing `perception.zip`, import into a separate project with no scene geometry. For an already imported project, inspect its evidence in place without replacing the original inputs.
3. Use `prepare_scene_evidence` when a valid reconstruction manifest is available. Inspect the original image, object masks, object PLY, camera and evidence-map metadata. A missing manifest is missing evidence; it is not a reason to start a new MoGe extraction automatically.
4. Measure suitable existing evidence before reconstruction. Use floating-point arrays for precise numeric queries; depth/normal preview PNGs require their encoding and valid-domain metadata. Compare image contours and point support before deciding dimensions or layout.
5. Build continuous editable geometry, then compare a render at the reference camera. Label hidden geometry and uncalibrated scale as inferred. A valid bundle does not accept a scene or establish reconstruction accuracy.

The separately invoked exporter remains available for advanced users with an explicitly configured model environment. New extraction is outside this compatibility workflow; its setup, upstream sources and commands are documented in the source repository's `docs/single-image-evidence.md`. Do not treat that optional path as a prerequisite for director tasks.

## Coordinates and evidence boundary

- MoGe estimates intrinsic parameters and monocular metric depth; **does not recover the true-world extrinsic parameters of a single image**.
  Place the input camera at the origin and let glTF look along -Z. Multiply OpenCV point components by `[1,-1,-1]`.
  Use world-to-camera = diag(1,-1,-1,1). Y-up is the display convention. Gravity is unknown.
- Each view has its own camera origin. Register frames before combining them. When changing scene orientation or scale, apply the same mapping to points, cameras and models.
- Model-predicted metres remain uncalibrated without measurement. A model validity mask supplies validity only.
- Normals are camera-space vectors and receive rotation only. Depth is camera Z. Compute ray distance separately.
- Use time zero for compatibility with existing bundles and set time_basis=single_image_not_temporal. There are no temporal observations.
- SAM labels and overlapping candidates still need verification; non-detection does not mean the object does not exist, and masks with no valid depth should be retained.
  Treat residual as unclassified. Label any surface not seen in the image as an inferred completion, while leaving its category and motion unknown.
- Sparse/missing points in the point cloud are not allowed to directly become holes in the final room; visible floor and wall surfaces should continue to be built based on the original image.
