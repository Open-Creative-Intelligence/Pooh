# 4D: continuous geometry and replayable state

General rules for turning static geometry into continuous motion. These mechanics do not recover motion from video by themselves.

- Fix object identity, control mesh and local scale first, then animate the root, shape keys or a needed armature. Do not
  add/remove spheres per frame, and do not assume every subject is a human.
- The origin/local axes decide how things rotate: a door about its hinge, a wheel about its axle, a body about an
  evidence-supported centre. Check parent/child transforms for double transforms and drifting parts.
- Static objects keep the same world transform and evaluated geometry over time. Apparent motion may come from the camera;
  never write camera motion into railings or floors.
- Time-varying geometry keeps fixed vertex identity; shape keys need the same vertex count and order. After a per-frame
  remesh, vertex-wise interpolation is invalid.
- Exporting the current static pose: turning off glTF shape keys does not guarantee the evaluated pose (a bed sheet once
  exported back to its initial flat state). Copy the evaluated mesh and export that, then re-import and check positions.
  Animation stays in the source .blend; a static GLB is not an animated asset.
- Simulate in frame order, then cache/bake. Scrubbing backwards, random frame jumps and reopening the file must all replay
  the same; sequential playback alone is not enough.
- Check in-between times, not just keys: overshoot, contact, size and orientation. Fixed topology improves continuity but
  does not recover the real motion or remove wrong estimates.
- Simulation and smoothing do not replace same-frame video, masks and reliable dynamic points. Keep the subject
  composition the user chose and fit its main motion and direction within what that representation can express.
- Collision and cloth settings are model assumptions, not a motion estimator.
