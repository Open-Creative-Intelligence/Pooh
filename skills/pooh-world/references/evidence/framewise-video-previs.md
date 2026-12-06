# Video alignment and interpenetration

Keep the actual source frame index, decoder presentation time and video hash throughout.
Read the original view and use the same-time SAM mask and VGGT-Ω confidence-ranked points.
An original margin outside the registered inference grid has only image evidence. Record the
raw confidence cutoff and coverage of the subject. For source constraints, fit a polygon or a SAM
mask with `measure_scene_region(..., use_frame_high_confidence=True)`. A regional percentile alone
can select the best pixels of an entirely low-confidence subject. Keep low-support pose or contact uncertain.
For an important depth decision, reproject a supported surface into a nearby view within the
same shot and compare the predicted camera depth at the projected pixels. Where possible,
keep the same observed structure or SAM identity on both sides. Record visible coverage and
the residual. A high rank can survive a same-frame reprojection while disagreeing with
another view, particularly near occlusion edges.
Use a persistent 3D root per subject. Across a cut, keep source identity only when the original
views support it. Check large adjacent-frame appearance changes against the two decoded
original images, including clips catalogued as a single shot. At a confirmed hard edit,
restart temporal fitting, cross-view consistency checks and camera interpolation.

For animated people, [measure the action beats](../motion/action-and-facing.md#plan-video-beats-from-the-original) on the decoded original before posing. Use the per-frame SAM 3 observations for position and screen speed, and review the delivered pose from the source camera at the exact action changes.

For every reconstructed animated video, apply the [delivery review](../delivery/video-delivery-review.md) to the saved candidate. Run the [set and support check](../motion/motion-clipping.md) at the same source times. For the original-camera comparison, save the playable candidate first. In the workbench call
`check_previs_timeline(subjects=[...], source_tracks={blender_root: sam_track_id})`.
It opens the saved scene, decodes the original presentation times and pixel-registers each available
source mask. Read the flagged pairs, camera coverage and per-frame visible overlap. After local
edits, export again and rerun the same interval; retain both reports. For a separate audit process open
the saved .blend with Blender and run `scripts/check_previs_frames.py` using a JSON plan containing
`frames` (one `source_index` and `pts` for every original decoded video frame), `source_size`,
the explicit Blender root names in `subjects`, and an `output` directory. The script samples fixed
original-frame times, returns visible group/depth grids and checks evaluated meshes for interior
overlap. When an older tool session has no checker, record which indices still need comparison.

Pass `beat_indices=[...]` inside the requested original interval to save paired images and
a per-person five-check worksheet in `beat_review.report`. The left side is the decoded original,
the right side is the saved Blender performance through its tagged video camera. Check the
exported GLB's playback too. Read the missing-pair status when the camera or its framing is unresolved.

Read `camera_role` and `frames_with_tagged_video_camera` on the returned timeline report.
An active-camera fallback can still reveal mesh intersections. To establish original framing,
tag the matching perspective camera and compare its saved view. Each matched subject also
has `frame_high_confidence` at its original SAM resolution. Read the supported pixel count,
the full mask count and their ratio. A measured zero, a flat score field and a missing
confidence map carry different evidence. Keep visible 2D actions during gaps in depth support.

When a camera films a television or projection, track the bezel against the room and the
depicted subjects against the screen. A SAM person and ranked points inside the bezel can
belong to the depicted action. Keep that action editable relative to the screen, including
its own camera moves or cuts. Check whether a key prop is legible in the saved render. For
a small or low-contrast prop, compare two identifiable image landmarks in original pixel
coordinates at adjustment frames and at nearby frames withheld from the fit.
For a close shot with visible faces, check what the camera ray reaches at each projected
head centre and inspect the surrounding face silhouette in the render. A nearer chest or
forearm can hide the face throughout an otherwise correctly timed motion.

For fractional frame rates, match Blender's `fps / fps_base` against the GLB sampler
timestamps. The workbench probes its installed exporter when saving and corrects the seconds
and cubic tangents if needed. Seek the exported GLB on the original frame PTS, including
the last one. For uncertain timing compare a moving mesh's world positions in Blender and
the director-stage player. Count endpoint holds or out-of-range frames explicitly.
The workbench stage timestamps camera samples as Blender frame divided by playback FPS.
For new full-clip shots, place source index zero at Blender frame zero for both the camera
and subjects. Check that the first two source frames seek distinct authored times. For an
existing animation, verify the source origin against its authored keys. When the first original image was keyed at Blender frame 1, pass `frame_at_origin=1` to the audit and use the same mapping in the clipping plan. Compare the exported player clock independently. Record any actual initial hold.

Match the same persistent group to a reliable SAM identity over a shot. Compare its visible
silhouette, screen position and front/back ordering within the registered image area at every
PTS. Keep frames with insufficient observations visible in the report. Check original video
and neighbouring frames for re-entry, brief hand/foot movements, foreground occlusion and cuts.
In a crowded entrance, count distinguishable subjects in the original as they appear. Check
which SAM mask covers each one on adjacent frames. An extra ID covering part of an ear or
sleeve needs evidence of a separate body before it becomes another editable subject. Record
the first visually identifiable source frame separately from the first frame with usable
depth support. At each, record the number of frame-wide high-confidence pixels inside the mask
and the total mask area. Preserve the visible entrance time even when this count is zero.
Use a later supported view to estimate the hidden depth and label any earlier estimate.
When a person mask lies on a sign or poster, inspect its common depth plane and motion with
the wall in two views before assigning an animated character to that detection.
When human joint evidence exists, compare only visible landmarks. Predicted 3D joints locate
visible surfaces approximately.

For each action that must read on screen, choose a visible relationship that changes during
it. In a step, follow the swinging foot relative to the pelvis and the planted foot against
a ground feature when visible. For a long handled prop, follow the grip and the far visible
end against a fixed set edge. For a supported lift or descent, follow the two hands and the
relative heights of the people. Mark the source index and PTS at the approach, change and
recovery. Compare the same parts in the saved camera render at those times and through the
intervening frames. Score the route and the action separately. When the source shows the
working limb or prop and the render omits it, mark the action as failed and save the paired
frames. When the original hides the landmark, leave that part of the action unverified.

Inspect interior overlap separately from screen occlusion. Adjacent rig joints meet intentionally.
A surface-only hit, an open mesh or an unobserved contact needs review. The mesh checker reports
an interior witness and depth relative to the subject's extent. When testing a thin, rotated
floor, also check signed distance from the foot to its top surface. Use flagged frame numbers to
repair the local limb, path or support, keep original camera framing, then repeat the **entire**
timeline and inspect neighbouring frames. Report the before/after pair counts, coverage and any
remaining deep overlaps. Playability and timestamps alone do not establish a visual match.

At a narrow passage, include the opening, carried props and nearby people when testing a
change to one route. Count the target pair and new overlaps with the surrounding set in
the same interval. Compare both people's visible masks and inspect the entry and exit.

If a shared view shows two people holding hands, keep the hands and wrists connected as
you resolve the interior overlap. With closed hand meshes, test small displacements away
from the other hand and towards the corresponding wrist. Find the nearest pose whose
outer surfaces still meet and whose wrists meet their own forearms. Reopen the saved scene
and check all three contacts, the interior depth and the visible silhouettes at each source
time. When the grip is hidden, record that its exact shape is inferred.
For the block rig, `scripts/previs_hand_contact.py` provides `hand_contact_offsets(hand_a,
hand_b, forearm_a, forearm_b, depsgraph)` on the evaluated pose. Convert its two world
offsets to each parent space and apply them to the existing hand location keys.

For a person-only correction, keep the animal, set, cameras, body proportions and paint fixed.
On the same saved frame, test small human-root displacements tangent to the observed support
plane or a local limb adjustment. Evaluate each trial against both participants' visible SAM
silhouettes, screen centres and supported front/back order as well as actual mesh interiors.
Check projected height and width while the actor approaches the lens. A run or camera move can
have the right timing while the actor still fills the wrong fraction of the frame. Inspect the
lowest-overlap subject in each time window, including entrances, cuts and the final pose.
Include the original pose as a candidate at every frame. Prefer a temporally smooth sequence
that reduces confirmed penetration without sacrificing the source silhouette; reset smoothing
at a cut. Check the untouched objects' world transforms, geometry and camera intrinsics across
all source times. Report any remaining tradeoff in the two measurements separately.

When a white animal is hard to distinguish from snow or a white set, use a temporary
studio-light or silhouette diagnostic from the exact saved camera. Keep the original render
alongside it. Assess species silhouette, articulated parts and contact without adding the
human identity colours or facing bars to an animal.
For an upright fantasy or animal character, check the original face, head silhouette,
hands or paws and tail before choosing the human mannequin. Clothes, a held prop and an
upright walk alone do not establish human identity. If using a temporary human proxy,
record the substitution explicitly when reviewing character fidelity.
