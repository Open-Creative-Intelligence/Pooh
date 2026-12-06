# Action references and character facing

## What comes from the source

For a still photo plus a motion request, use the photo to place the person, choose the starting pose and facing, locate visible support and match the framing. Author the subsequent motion to the user's direction. If feet, face or floor are hidden, identify the assumptions that affect the shot. A short action reference can supply the order of contacts, weight shifts and turns. Keep its actor, route, camera, timing and joint angles specific to that reference. For reconstruction from video, the target's own frames and presentation times govern the performance.

Record the relevant source image or clip ID, person, frame/PTS and visible cue beside the decision. Distinguish an observation in the target, a pattern borrowed from another performance, and newly directed motion. Use an original and its matched white-model view to decide which parts of an earlier performance are worth transferring.

When learning another action, save the beat where the contact or facing changes and a visible cue on either side. Describe the relationship a second shot can reuse, such as a planted foot through a pivot. Check it on another route or view when available and keep any exception with the example.

## Plan video beats from the original

Use the same bundled articulated person and the same action templates for video and photo-directed performances. In a video, build a beat plan for each visible person **before posing**. Choose a run, walk, turn, climb or other template from the observed action. For an unusual gesture use observed key poses. Fit the template's phase, stride and holds to this performance.

Build new actors with [the jointed figure](../../scripts/previs_person.py). The [motion templates](../../scripts/previs_motion.py) implement the supported patterns. For video, drive the editable parts on the source clock, including any beat that falls between template samples.

1. Locate each change in the decoded original, including a glance, plant, lift-off, first touch, release or cut. Record the first frame showing the change, its decoder PTS and the preceding visible cue. At a cut start a new shot. For a photo, the starting pose comes from the image and the later beats come from the direction.
2. Bind each actor root to its SAM 3 track. Measure the mask centre or a consistent visible landmark per frame in original-image coordinates, allowing for the inference crop. Use displacement divided by the actual elapsed time for screen speed. Fit the route in the saved moving camera with supported VGGT-Ω depth and stable set landmarks. During occlusion or a track gap mark the interval and any interpolation explicitly. Keep camera motion, apparent screen speed and inferred world speed distinct.
3. Key chest and head independently. Use shoulders, chest front and back for the body, and face, profile or back of head for gaze. Record whom or what the person attends to and the visible cue. At contact, record the side, hand or foot, partner or surface, and the first touch, hold and release frames where visible.
4. Play the delivered candidate through the saved source camera at normal speed. At the first and last frame of each shot and **every person's change of action**, pair the original with the model at exactly that source frame and PTS, with matching framing. Inspect the neighbouring pairs for timing, suspension and release. Include every person visible at the beat, including background actors. Keep the actor, frame/PTS, pair and five decisions together.

Before posing in the workbench, call `measure_video_actor_routes(track_ids=[...], start_index=first, stop_index=after_last, cut_indices=[...])`. Read the returned per-frame report for the original-pixel centre, screen velocity and VGGT-Ω coverage within each person's observed mask. Speed is unavailable across missing observations, window starts and declared cuts. Inspect the original for changes of action and contacts even when the centre stays still.

On the saved candidate call `check_previs_timeline(subjects=[...], source_tracks={...}, start_index=first, stop_index=after_last, beat_indices=[...])` with the measured original indices. Open each pair listed in `beat_review.report`. The worksheet starts with empty decisions for each person. Record the five judgements and visual cues in the review and verify the exported GLB plays the same action. A missing source-camera pair leaves the beat open. Short windows including the preceding frame also make long route reports easy to inspect.

## Five motion checks

| Check | Evidence in the shot |
| --- | --- |
| Line of action | Can you read the action in silhouette? A runner leans into the stride, a climber reaches and transfers weight over the hands, a fall tips beyond the supporting feet. |
| Rhythm | Look for the observed change of lead foot, planted interval and opposing arm swing. Compare neighbouring frames for a held stance sliding across the ground. |
| Speed and weight | Match the timing of the stride and loading. Running has suspension, a landing lowers the hips, and a slow walk keeps a supporting foot down, where the original shows it. |
| Story contacts | Follow the specific hand or foot to its target through touch, hold and release. Check palm support on the coping or hand and door moving together when the action calls for a push. |
| Facing | Compare the head and chest separately to the person or object being watched. A glance, sidestep or turn can give them different directions. |

For each person and beat, write **pass or fail** for each observable, applicable check and an overall verdict. Use N/A for an inapplicable action. Record an occluded or cropped required cue as unverified with its reason. When a person has an unresolved required cue and no known failure, give that beat an unverified overall verdict. A required cue that the candidate fails to show, a missing visible actor, or any unresolved required check blocks a pass. Fix failed beats first on the affected actor, render the same pairs again, and check adjacent beats, shared contacts and the full route for clipping. Keep the original and revised witnesses.

Use `record_previs_beat_review(report=..., observations=[...])` to save the inspected rows together. Each row names the worksheet's source frame and actor root, the five checks, a visible cue, an overall verdict and the first correction for a failure. A confirmed exit can be recorded as `out_of_view`. The returned record lists failed rows and unreviewed people. After a repair, score the pairs from the revised candidate's own worksheet.

## Action-specific timing

For an authored run and jump, time alternating support and swing, the final loaded step, take-off, flight, landing and recovery to the requested distance and duration. During a plant, keep the contact point on the supporting surface. In flight check both feet against that surface. Preserve a photographed initial pose even when a reference starts in another stride phase.

## Read and animate facing

Track travel, pelvis/chest facing and head facing separately. Screen-right travel can occur while facing the lens, turning away, stepping sideways or backing up. Use visible cues such as the nose/ear profile, front of the shirt, shoulder overlap or toes. SAM identifies the subject and VGGT high-confidence points can support depth and placement. A symmetric mask or a moving centre alone leaves front/back unresolved.

At a change in action, compare the source frames before, during and after it. Note the direction of the chest and head in that camera, including profile or three-quarter back when visible. A glance may move the head ahead of the chest while a support foot holds. A pivot changes the body's support and heading. If a moving camera reveals the back of a stationary person, keep the world heading. Respect a steady gaze or heading for as long as the reference supports it. At a cut, establish facing in the new shot. For key interpolation across ±180°, retain the observed turn direction and check the intervening poses.

The articulated head and chest are separate children of the carrier. Key the head locally for a glance. When the torso turns, maintain the shoulder and arm connections. For a whole-body pivot, move the carrier around the planted contact and let the two bands follow their own body parts. Use continuous angles through profiles and three-quarter views.

In the saved camera render, inspect the actual head and chest bands, the surrounding silhouette and the support foot. For the standard actor, `scripts/previs_facing.py` reads the evaluated marker planes. In the workbench's video frame audit, `frames[].model_facing` in `comparison.json` reports the head and chest separately. `world_front` is a Blender world unit vector. In `view_yaw_deg`, zero faces the camera, +90 faces screen right and ±180 faces away. `view_elevation_deg` gives the up/down component. A missing or ambiguous marker yields null. Yaw is also undefined when looking straight up or down in the view. These are model measurements. Only the original view can corroborate a turn, and the saved render shows whether the audience can see it.

For a large video report, inspect a specific beat with `check_previs_timeline(..., start_index=i, stop_index=i+1)`. For a photo-directed performance, collect `pairs = marked_parts(actor.children_recursive)` in a Blender measurement. Call `facing_in_view(pairs, shot_camera, bpy.context.evaluated_depsgraph_get())` after setting each scene frame. Compare the first pose to the photo and the later poses to the directed action.

When SAM 3D Body is available, use the route report's `review_source_indices` to find actual samples for this person. A cropped seated actor can have two well-supported shoulders and hidden hips. A `shoulder_candidate_yaw_deg` is a provisional chest direction in the original camera view. Compare the shoulders, clothing front and overlap with the original at that exact PTS. Key the chest only when the visible cue supports the change; check head direction independently. A single visible shoulder, a guessed pelvis or the next camera cut cannot establish the current beat's chest yaw. After exporting, run `check_previs_timeline` at the verified source index and inspect `body_chest_evidence` beside the rendered pair. A small candidate-to-model difference checks application of the pose; the original image determines the verdict.

For each current worksheet row with `model_facing`, give `record_previs_beat_review` the source-camera observation for both parts. For instance, `source_facing={"head":{"sectors":["right","back_right"],"cue":"Nose in right profile, far cheek hidden"},"chest":{"sectors":["front"],"cue":"Shirt front and both shoulders visible"}}`. Name adjacent plausible sectors when a boundary is unclear. With no directional cue use `sectors: []` and record why. The worksheet compares the model's yaw to those 45° sectors on a circle. A residual of up to 5° outside a selected sector is labelled near the boundary and stays open for adjacent-frame review. The 5° margin is a review convention. Inspect pitch, visible bars, timing and contact in the paired views before scoring. For a missing marker check the local part axes and rendered mesh. Save an unresolved verdict when the comparison cannot be established. A clear mismatch in either part fails facing even when the other part is hidden.
