# Motion clipping in the saved Blender scene

Run `scripts/check_motion_clipping.py` on the candidate after route, pose or support changes and before export. The static scene sanity check excludes animated meshes. The existing frame comparison can also record relative-depth and actor-to-actor intersections. This check tests moving subject parts against the named set, and measures sole clearance along the scene's gravity direction.

```sh
blender -b work/scene.blend --python-exit-code 1 --python "$SKILL/scripts/check_motion_clipping.py" -- work/clipping-plan.json work/motion-clipping.json
```

Use the original frame indices and PTS for video. For a directed animation use its authored clock. For a reconstructed video include every decoded source frame in the final review. A sampled run is an interim diagnostic. Check `coverage.every_source_frame` for a single full-clip report, or verify that the union of split reports contains every original index at its PTS on the same candidate. For an authored animation sample at intervals of at most 0.1 s including both ends. In this short example, source image 0 is keyed at Blender frame 1. Choose that mapping from the actual file.

```json
{
  "source_frame_count": 3,
  "frames": [{"source_index":0,"pts":0.0},{"source_index":1,"pts":0.04},{"source_index":2,"pts":0.08}],
  "origin_seconds": 0.0,
  "frame_at_origin": 1,
  "metres_per_unit": 1.0,
  "scale_basis": "The set was authored against a measured 2.1 m doorway.",
  "up_world": [0,0,1],
  "subjects": {"Runner": {"feet":["Left sole","Right sole"],"grounded":[[0,1]],"airborne":[[2,2]]}},
  "solids": ["Corridor floor","Wall","Benches"],
  "supports": ["Floor surface"]
}
```

Use actual Blender names. Supply every moving actor root, including animals, plus the set roots or mesh objects. Descendant meshes are evaluated with parent motion, constraints, modifiers and shape keys. Name the actual sole, paw or hoof meshes. List each actor's applicable support meshes under its own `supports` when elevated platforms or stacked levels overlap in plan. Identify the supporting surface beneath the feet at a transition. Split a plan by support assignment when necessary, retaining original indices and clock origin, and account for all frames across the reports. A grounded interval means at least one foot should support weight. Mark observed or directed airborne intervals including a run's suspension. Leave an uncertain phase unspecified.

An interior witness deeper than **2 cm**, any measured sole below its supporting surface by more than **3 cm**, or the lowest sole above its support by more than **5 cm** during a grounded phase is a failure. Use measured or explicitly authored units. Omit `metres_per_unit` for an unscaled reconstruction and retain raw scene-unit witnesses. Blender's unit display and VGGT confidence do not calibrate scale. A missing support ray, an untested foot, an open surface or an unknown scale can leave a threshold unverified. The BVH interior depth is a sampled lower bound. Inspect fast crossings and thin or open geometry on either side of a flagged frame.

Read the frame/PTS, actor, mesh pair, depth or clearance in the report. Recheck the rendered contact and fix the actor's route, planted foot or pose within the edit scope. Replay the neighbouring frames and rerun the check on the saved revision. Retain unresolved cases in the delivery review.
