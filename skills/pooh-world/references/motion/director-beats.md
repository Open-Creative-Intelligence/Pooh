# Directing an existing person

Bind one performance to the GLB node the user selected in `scene_people`. Read the request, any original footage, the marks and the actual objects in this set. Preserve their identities. Plan beats when intention, destination, support, tempo or focus changes. The number, order and duration of beats come from this performance. A template already includes its preparation, weight transfer and recovery. Add a separate approach, hold, reaction or exit when the direction calls for one.

## Inspect animation outside the edit

Read the loaded model's status, accepted version (or candidate identity), clip names and numeric clip durations from the workbench. The source animation clock and the director's edit end are separate. Use numeric animation durations even if a clip name mentions an older duration. A timestamp within the source range can be sampled. The rendered pose at that time is the evidence for a pickup. During loading, or if metadata could not be read, report why the duration is unknown and let the workbench finish loading.

When asked to inspect a pickup beyond the cut, open a temporary source preview and sample the requested times. Keep the saved edit length, cameras, actions and cuts. Expand the finished edit or insert a pickup only on an explicit request to change the edit.

## Beat sheet

Return `{"op":"motion_beats","actor":"<selected node>","beats":[...]}`. For each beat give chronological `start` and `end` times in seconds (up to 60 seconds), a freely named `action` in the user's language, a `target`, `speed` in metres/second, separate `body` and `head` directions, and a list of `contacts`. Both directions accept `"travel"` or world yaw in degrees. Size the timing from distance, actor stature, scene scale and the requested tempo.

Choose the destination by its role in the instruction. A target can be an exact scene object ID, a numbered `{"mark":n}`, a known world point in Three coordinates (Y up), or `{"here":true}` to stay where the preceding beat ended. Use an object or picked point for an interaction. For travel to a named object, set `arrival` to `"near"` to stop in reach, `"through"` to pass through its clear opening, or `"at"` for the supplied point. An approach followed by an interaction should refer to the same object. Use measured surfaces for support and avoid inventing landing or gripping coordinates.

Each contact has `limb` (`hand_L`, `hand_R`, `foot_L` or `foot_R`), `at` (object, mark, world point or `{"ground":true}`), and `from` and `to` fractions of this beat. Use contact to show what bears weight or what the person touches. A hand can reach the near side of a named object. Use a marked point for a particular feature.

### Authoring movement

- Build each continuous motion phrase around the gait the user specifies. When a gait is named for only one stretch, inherit it for an implied approach that supplies momentum, including when the named stretch follows the interaction. Plan a slower approach if the user asks for it, if the surface demands care or if the measured distance is too short for a stride. Preserve the directed order and explicit changes of tempo.
- For a recognizable motor action, supply the matching `template`. Available primitives are `stand`, `walk`, `run`, `jump`, `vault`, `climb`, `sit`, `rise`, `fall`, `get_up`, `turn`, `wave`, `point`, `push` and `take`. Combine them in the order the user describes. Locomotion measures the route and plants the feet. Vault and climb measure the obstacle, plant both hands during the middle support phase (0.34–0.68), clear it and compress on landing.
- For an unfamiliar gesture or a variation a primitive cannot express, author `poses` directly. The actor's action name is free. A list of keys defines the performance and can be supplied without a template. Give at least two ordered keys, including `at` 0 and 1. Include the pose that makes the action recognizable, its timing and its release. To hold a pose, repeat the same body values at the end of the hold.
- Each key gives `at` (beat fraction), `hip` (pelvis height in actor statures), `lean` (forward degrees) and all four hand/foot positions `[x,y,z]` in statures from the actor's feet. In this actor-local frame x is to the actor's right, y is forward and z is up. For an in-place gesture use speed 0. Match the preceding beat's final posture and plan reachable hand positions and weight-bearing feet.

## Checks on the delivered performance

| Rule | Positive example | Counterexample | Self-check |
| --- | --- | --- | --- |
| Resolve the pointing direction independently of the standing position. | For “stay here and point screen-right”, keep both feet on their marks and extend the arm toward that side. For “point at the mark on the floor”, use the measured floor point. | The actor turns to the right with the wrist alongside the thigh, yet the planner accepts the gesture from the chest yaw. | Compare preparation and hold in the exported shot. Trace shoulder, wrist and intended direction. If the arm is foreshortened, inspect the profile as a diagnostic and record what remains readable in the shot. |
| Identify which body segments each disconnected garment piece covers before binding a legacy actor. | A joined jacket contains a torso panel and two sleeves. Preserve the panel on the chest and place each sleeve on its physical arm. | The word “sleeves” routes the entire jacket to the left arm. A movement-distance check then passes while the jacket leaves the chest. | Scrub a planted one-arm gesture. Compare chest coverage, left and right cuffs, and the unraised side against the starting silhouette. Repeat after exporting the dressed figure. |
| Carry the previous gaze into the first frame of a directed glance. | With the chest still, show the head leaving its previous bearing, passing an intermediate angle and settling on the new subject. | Both head and chest reach their correct final bearings, but the head jumps directly to its final angle on the first frame. | Compare the frame before the cue, the first frame, a frame during the turn and the hold. Track the head bar independently of the chest bar. |

## Bake and review

The web figure and route are temporary blocking. The headless worker reads the source GLB and builds the performance on articulated rigid parts. Acceptance stores a versioned take in the play. Reopening, scrubbing and web film export use the baked GLB. Each take has a private `work/plan.json`, `work/scene.glb`, paired shot/profile PNGs per beat and `work/motion-check.json`.

Inspect the five criteria in the batch review. Check that the line of action reads in silhouette, the limbs alternate in rhythm, speed and weight show through flight and landing compression, the hands actually touch the story object, and chest and eyes face their target. Inspect floor clearance and solid intersections at the reported frames. A numerical pass remains subject to review from the shot camera.

Read the projected actor height in `attempts[].shot_visibility` (field `actor_height_fraction_of_shot` on the sampled view) together with the actual shot and side images. Choose an unobstructed profile view so that support-foot and hand contacts can be read. The seated beat needs a frame with weight visibly on the seat. For a fast action, compare travelled distance in statures per second with stride changes and flight. If the route and requested arrival time force a walking pace, identify which constraint would have to change. Keep a straight, unobstructed route straight. Review the actual candidate for doorway clearance, motion and visibility using its current scene, measurements and shot images.

For reconstructed video people, name the moment in the original frame that establishes attention. The rooftop runner's profile gives a screen direction. A dancer turning toward the lens establishes a direction but can leave the person being watched unidentified. When the stage health check signals a frozen eye, visible self mesh or inconsistent load, report the camera, time and measured result to the user and stop adjusting the shot.

When two deterministic passes cannot achieve the action, continue correcting the isolated candidate in Blender. Read its plan, the individual failed measurements and both views. Preserve the selected person's identity and unselected objects. Replace the failing beat with keyed articulated poses, check support and contacts, then render the same two views again. Keep failed measurements and distinguish what you inspected visually. Never animate a simple translation of a frozen split stance or interpolate disconnected shapes to simulate a gait.

For a display-only request, use the person or crowd representation operation. Keep the stored performance when a user switches to a pillar or a head-and-body proxy. Apply the chosen tier to the white guide before video generation.
