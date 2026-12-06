# Previs acceptance: when a director-stage scene is done

A previs set is judged by what a director and a video model can read from it, not by how much geometry it has. Object
count, subdivision and sculpt passes are not evidence that it is right.

## Representation level is separate from correctness

Pick the level from the request (the workbench fidelity slider maps onto it); the level never relaxes space, action, timing or
camera:

| Level | Objects look like | Still required |
|---|---|---|
| Proxy | a few primitives each; counts, identity, rough proportions and relative size right | every item in the checklist below |
| Simplified | recognisable shapes with the important parts and silhouettes | same |
| Detailed | the specific visible instances, their parts and articulated action | same |

At every level a person or animal whose limbs visibly move keeps moving limbs: never replace a visible action with one
rigid block sliding along its path.

## Checklist (what must be right)

Scene, checked in the file:

- Entities: every person and thing the shots need exists once, with a stable name and identity (one top-level group).
- Layout: positions, sizes relative to people, ground contact, who occludes whom.
- Spaces: floors, openings, steps and edges people use are where people use them.
- Routes: each mover's path, start, end and timing.
- Events: actions happen in order, cause before effect, with contacts (feet, hands, props) at the right frames.
- Camera: per shot position, aim, lens and motion.
- Cuts: shot boundaries at the right frames.
- Physical validity: no walking through solids or water too deep, no floating, no sliding feet, plausible speeds.

Screen, checked in the rendered greybox from each shot camera:

- Identity: each subject is recognisable as itself: every person in their own identity colour with head and chest facing bands (SKILL.md, People's look).
- Action: what they do can be read.
- Visibility: what matters is in frame and not hidden.
- Story: the beats read in order.

Mark each as pass, fail or not verified; a successful export is not a pass.

## Source-camera review by beat

Record the candidate job or file digest. Decode the full original at its presentation timestamps. Keep the source framing, including the area outside the inference crop. Render the exported GLB at the same times through its saved source camera, using the director player's simultaneous animation clips. Blender's default glTF import can select a single action from a multi-clip export. Verify playback on a moving subject before judging a held pose. Label a fallback camera as diagnostic. For a photo-directed action compare the first pose to the photo, then compare later beats to the direction.

Inventory people, animals and carried props across all shots. Use the original and SAM 3 tracks, including reappearances, background actors, and hands holding an object. A high-confidence VGGT region can help establish placement. Match each identity to an exported root and then to visible pixels. If someone disappears, check projection, the frontmost surface, the source crop and the authored visibility interval. Record the cause when established.

Put the original and the delivered view side by side at each shot's start and last visible frame, on both sides of each cut, and before, during and after a change of action or support. For each visible actor at each beat, record frame/PTS, identity, **presence, screen place and size, chest facing, head facing and pose/contact**. Record pass, fail or unverified for each applicable field and the visible cue. Use N/A for a confirmed exit or an inapplicable body part. A close crop can leave a foot or grip unverified. An occluded facing band alone cannot establish a back view.

Score the [five motion checks](../motion/action-and-facing.md#five-motion-checks) for each person at each beat. Keep one row per person with the source frame/PTS, paired view, line of action, rhythm, speed and weight, story contacts, facing, overall pass/fail and first correction. Give a reason for hidden or inapplicable cues. Review the action at playback speed as well as the paired stills. For a seated person check pelvis support and thigh direction. For a quadruped check trunk, head and supports at posture changes. Repair the permitted actor at the first failure, render the same pairs and replay through the next beat.

After an animation change and before export, run [Motion clipping](../motion/motion-clipping.md) over the full route. Check visual obstruction separately. A wall between the camera and the runner can ruin the shot even when their meshes never intersect.

In the workbench, `check_previs_timeline(..., beat_indices=[...])` produces the actual pairs.
Submit the inspected person-beat rows to `record_previs_beat_review` and use its failed rows
to choose the first actor edit. The saved worksheet and review carry the candidate digest.

## Order of work

1. A shot plan first: for each shot its frames, what the audience must see, subjects and their screen place, action
   beats and contacts, camera intent. Separate what is observed from what is estimated.
2. Block the masses, the movers' root motion and the cameras over the whole clip; render a cheap full preview.
3. Then animate in dependency order: root motion and balance, planted feet, opposing arm and leg swing, contacts with
   things, props (one object through grip, release and catch), gaze, secondary motion, camera response last. Carry the
   body's state from beat to beat; do not reset the pose after each beat.
4. Compare with the source at shot boundaries, contacts and fast moments; fix timing, sliding, same-side gait,
   penetration and lost framing before adding any detail.

## Building fast and selectable

- Write important dimensions as checkable constraints (aligned edges, clearances from the most protruding part, shared
  heights) and measure them; typical sizes are labelled estimates.
- Build one prototype of a repeated object, check it, then repeat it: as instances, an array or one parametric object.
  A railing is one object with parameters, not dozens of loose posts.
- Ask one short question only when an ambiguity would change the structure; otherwise label the assumption and go on.
