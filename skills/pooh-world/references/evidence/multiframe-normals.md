# Multi-frame geometry and confidence

Use VGGT-Ω cameras, depth, raw point confidence and SAM 3 masks for native video. For a cited
frame, inspect `prepare_scene_evidence(frame_index=...)`, its `high_confidence.cloud` in the
shared world and each track's `high_confidence_support`. The PLY samples points at or above
that frame's 80th-percentile cutoff among finite scores with positive finite depth. Record its
raw cutoff, selected count, local coverage and fitted geometry. To fit a region from that
same tier, call `measure_scene_region(..., use_frame_high_confidence=True)`. A separate
`confidence_quantile` ranks inside the selected region. A weakly observed actor may have
zero frame-wide high points even with a complete 2D mask. Use the original image, decoded
presentation times, neighbouring frames and visible occlusion to resolve what can be seen.

- `source_kind`: `video` (times are seconds) or `multi_view_images` (`time_basis =
  view_order_not_time`; frame index is photo order, never motion).
- Video frames are real decoded frames chosen by exact PTS (`sampling.json`, `frames[].source_frame_index`,
  `source_pts_seconds`). Read the selection to find which original frames ran. Gaps between them are not
  observed; use `request_motion_window` for fast or ambiguous intervals.
- For an original video overlay, call `prepare_scene_evidence` with an explicit bundle frame index.
  A matched `source_frame_alignment` gives the crop rectangle in original pixels, source intrinsics
  and each observed mask's `original_video_bbox`. A plain `bbox` and the manifest intrinsics use the
  inference grid. When registration is unresolved, inspect another frame and label edge positions
  uncertain. Regions in the original margins have no matching depth or mask.
## Earlier or separately imported normal maps

Read this section only when the supplied manifest names the normal estimator and supplies the maps.
The native video pipeline has no normals model.

- `models.normals` identifies the supplied estimator. `normals_status` gives the number of frames.
- `metric_scale_hint.metres_per_unit`: median of MoGe metric depth / VGGT depth. A plausibility
  check for sizes (is the table ~0.75 m high?), never a reason to rescale the evidence or the scene.
  A large `frame_spread` (> 0.15) means the hint is unreliable.

## Reading one frame's normals

Each frame has `evidence_maps` → `maps/NNNNNN.json`:

- `depth` / `valid`: VGGT depth on the frame grid, in shared reconstruction units (not metres).
- `normal` / `normal_valid`: MoGe normals on the same pixels, RGB = (n + 1) × 127.5, in **OpenCV
  camera** coordinates of that frame (x right, y down, z forward). Decode, renormalise, mask with
  `normal_valid`.
- `normal_world_rotation`: 3×3 camera-to-world rotation from that frame's VGGT calibration.
  `n_world = R · n_camera`. Every frame converts into the same world, so normals of one surface seen
  from several frames should agree; disagreement means a bad frame, a reflective surface or a
  moving object — trust the majority and say so.

`measure_scene_region(frame_index, polygon)` already does this conversion and returns
`normal.mean_world_direction` and `direction_concentration` for the selected pixels. Prefer it to
decoding PNGs by hand.

## Using normals while modelling

- Floors and tabletops: normals should be near the world up of the scene. If the scene's up axis is
  unclear (VGGT does not estimate gravity), the dominant floor normal across frames is the best
  estimate of up; state that it was inferred.
- Walls: normals of one wall agree across frames; use them to set wall orientation instead of
  guessing from silhouettes. Two walls at ~90° confirm a room corner.
- Curved objects (sofa backs, chair seats): a smooth change in normal direction across a mask is a
  curve; a sharp jump is an edge. Model the edge where it jumps.
- Normals are predicted from appearance. Glass, mirrors, glossy and textureless surfaces are
  unreliable; fall back to point-cloud planes (`measure_cloud_structure`) there.
- MoGe estimates its own focal length per frame; normals are slightly affected when it differs from
  VGGT's. Treat differences under ~5° as noise.

## Media-only input

When a clip has no reconstruction bundle, model from the decoded images and mark depth,
camera calibration and metric scale as unknown. Previously imported evidence remains
available even without a GPU.
