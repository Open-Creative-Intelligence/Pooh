# Separate mesh deformation from action errors

## Choose the next step based on the symptoms

- Bone endpoints are stable, but the surface is pulled into sharp triangles: Freeze the camera and all animation channels, check cross-section ring directions, ring bridging, and weight distribution across joints. Do not smooth motion or reduce amplitude first.
- If a whole limb flips suddenly or the endpoints themselves jump, check observation identity, reference space, bend side and rotation continuity. Keep pose estimation and mesh repair separate.
- For floating or sliding feet, verify the support surface and camera first, then compare the soles at the same times across the contact interval. Preserve the overall character trajectory and correct support contacts without arbitrary per-frame translation.
- Blender correct, browser error: Check export and playback. Cannot go back to modify source action to compensate for player error.

## Repair options for sparse section meshes

If adjacent sections are fully owned by different bones and only a few bridging surfaces are prone to shear and collapse at large angles, consider increasing topology near joints and reweighting, fixing topological pose for deformation, or testing rigid segments for cases requiring a coarse model.

Rig Segments: Each segment is constructed along the local Y-axis of the bone, with vertices following a single bone with fixed weights; the round ends belong to the segment geometry and do not add independent animated joint spheres. Fixed dimensions, not rebuilt frame by frame. Uses the same skeleton and timeline as the original asset. Joint overlaps at connections are a coarse approximation, not a continuous skin; this candidate should not be called a completed character retopology. For close-ups of real humans or continuous skin, choose topology and retopology that fix skinning.

Modify one major mechanism at a time. Record the source version, modified objects, and unchanged animations and camera positions. Re-bake the modified cage and export for verification. Old mask checks do not inherit as new conclusions. Improved average overlap does not mean improved per frame; list degraded frames and check their shapes, contacts, and occlusions.

## Temporal repair

Inspect evaluated world transforms and the channels that actually drive the current rig. A historical generator or an object's name does not establish the cause of a current defect.

If filtering is justified by the observations, use a consistent coordinate space and continuous quaternion paths, then reconstruct parent-child transforms. Preserve source timestamps, camera motion and root travel. Reset at shot or identity changes; do not smooth across a cut or erase a fast intentional turn.

Compare maximum and percentile joint changes, worst frames, silhouette loss, support contacts and occlusions before and after. Reduced average jitter can still introduce a severe flip or delay contact. Choose strength from the current evidence; no fixed filter setting establishes correct motion. Keep the original candidate and mark unresolved pose, contact and registration errors explicitly.
