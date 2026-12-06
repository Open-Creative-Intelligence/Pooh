# Validation, reruns and iteration

## Run log

Use the `scripts/run_record.py` script from this Skill to create new record directories; the tool only records and validates, not baking or executing models in Blender. Write records to an explicitly chosen output directory outside the source checkout. Check the storage retention policy before relying on it for reproducibility.

```sh
python "$SKILL/scripts/run_record.py" init --output "$RUN/record" --mode generate   --input "$SOURCE_VIDEO" --input "$EVIDENCE_JSON"   --implementation "$IMPLEMENTATION"   --config "$PUBLIC_RUN_CONFIG"
python "$SKILL/scripts/run_record.py" record --run "$RUN/record" --event "$EVENT_JSON"
python "$SKILL/scripts/run_record.py" verify --run "$RUN/record"
```

`SKILL`, `RUN` are the actual paths, do not copy the example cases. Configuration includes only non-sensitive parameters: task mode, model/checkpoint hash, seed, sampling scheme, software version, parameters, execution command or parameter array, parent version, and output directory. Do not include API Key, login cache, or full set of environment variables. All actual implementations and their dependent modules must be archived through repeated `--implementation` or the runner's existing snapshot mechanism; missing dependencies must be clearly reported.

events JSON example: `{"stage":"blender_export","status":"generated","artifacts":["/absolute/output/scene.glb"],"notes":"Visual review pending"}`. Status can be planned/running/generated/checked/failed/blocked. Tool checksums not equal to validation content quality. Use native sampling/metric-depth/Blender/video runner own detailed logs as input or output references.

For a rerun, use the recorded Skill and implementation snapshots, inputs and parameters. Verify hashes and dependencies. If inputs move, explicitly map paths and verify the same hashes. The tool checks the original paths. Automatic relocation remains unimplemented. Record process provenance and expect output differences when models or APIs change. Reusing an old result does not count as a rerun.

## Check separately

1. Executability: The task is fully completed, the output can be opened, GLB/Blender transforms are consistent, and the MP4 can be decoded and downloaded.
2. Consistency of Evidence: Same source frame/PTS, same crop and camera, same coordinates/units. Correct axis transformation does not guarantee geometric registration.
3. Visual and Motion: Background coverage, outlines, positions, scales, orientations, occlusions, grounding, and motion rhythm at multiple views and moments. Check continuous clips; don't claim no flicker based on contact tables alone.
4. For dynamic stability, keep dimensions, connections and identity stable. Inspect sudden changes, penetration and motion lost to excessive smoothing. Static geometry keeps the same world-space position over time. Account for screen motion from the camera separately.

Create edit tasks based on specific errors: `object/region + time + observation + suspected layer + edit target + verification method`. For example, "continuous inversion after frame 60" should not be directly changed to "lock all rotations". Prioritize larger errors; failed candidates should continue to be displayed and retained with marks. Adhere to the given budget; record blocks when there's no new evidence, no improvement, or insufficient resources, and do not infinitely consume calls.

## Carry forward outstanding issues

Start generating or fixing after reading the parent version, user latest feedback, unresolved issues from the last round, and passed checks. When recreating the mesh, continue to address these issues: review defects corresponding to reused old code/layout parameters item by item, and do not carry old errors into new candidates and call them fixes.

Keep `issues.json` in the run directory as a record for the operator. Record a stable `id`, `object_ids`, the observation or screenshot with its view or time, a suspected cause, intended operation, acceptance method, protected scope, status, before-and-after evidence and the next step. Use `open`, `attempted`, `resolved`, `regressed` or `blocked`. Label an uncertain cause as a hypothesis.

Each iteration:

1. Carry forward unresolved items. Prioritise structure, pose, support and intersections, then work on detail. Append new feedback and retain earlier issues.
2. Convert the issue into actual Blender operations; record which objects, parameters, or meshes were changed. Only documented the plan or modified Skill, keeping the status as open.
3. Check the result at the source camera. Cross-check other views where available and recheck previously passing items and adjacent objects. Mark a successful operation `attempted` and mark `resolved` only after verifying the specific goal. Mark regressions `regressed` and revert or change the method.
4. Incomplete items must be carried over with clear reasons; write "blocked" if resources or evidence are insufficient. Do not cover up unresolved items with a general "overall improvement," and do not automatically promote a single failure as a hard constraint for all cases.

Each iteration must absorb the shortcomings of the previous one, but no guarantee of improvement in every round, nor is improvement in Skill required. Case issues are documented in the project; confirm general fixes before minimal Skill updates, and label unverified solutions as experiments. Explain reasons for lack of new evidence or continuous no improvement, and switch methods or report blocks; do not enter infinite loops. Web/API/other Agents must actually read this record and execute this Skill to comply with the loop; this is not a backend auto-learning promise.

## Update Skill

Record each case event and result before generalising. Promote an improvement after reproducing the cause and checking for regressions in similar and different cases. Mark insufficient evidence as experimental. Keep a case-specific fix in that case's configuration.

Update: Preserve Skill/code snapshot in old runs; modify minimal relevant references or implementations, increment frontmatter version, document issue evidence and test results. Avoid stacking contradictory strong rules, don't turn rejection into QA. Report specific implementations, actual run scope, costs (unknowns as unknowns), and unresolved issues per cycle.

Measure first, then model, and check against the same camera position. Predicted spatial data and individual indoor cases cannot provide accurate scale or generic layout for film shots.

## Geometry repair log entry

Actual local repair uses [Repair Execution Evidence](../repair/repair-execution.md). The `geometry_repair` event must attach repair evidence; otherwise, it is rejected. This check is integrated into the Skill's log script; product pages and old batch tasks are not automatically updated. Validation passing indicates evidence completeness, but visual improvements still require review, and the project is not automatically upgraded to accepted.

## Transfer and generalization

The learning outcome should support operations on new objects rather than copying example buttons, dimensions, skeletons, or layouts. Each new recipe records: observable issues, mechanism of action, prerequisite conditions, scope of protection, operation choices, failure signals and alternatives, and actual validation range. Keep case-specific parameters in the case record.

Choose a transfer exercise that changes a key condition, such as topology, scale, contact type, camera or occlusion. Record the improvement expected and the quantities to preserve. Run the exercise, compare renders and review the export. Adjust the method or its scope when the result differs from the expectation. Tutorial reconstruction, mechanism tests, cross-case validation and user-project acceptance establish different levels of evidence.

The following is the direction to be verified and does not represent completion:

| Mechanism to check | Potential transfer | Boundaries to re-evaluate |
| --- | --- | --- |
| The foot maintains its world transform during the contact phase. | Clamps fix the workpiece in place, objects falling onto the desk | Contact frames may move with the support. Grab/Release requires phase switching and does not default to using the character's bones. |
| Connected Region Editing and Protect Points | soft padding bulging, clothing wrinkles, local facial shaping | Connected does not necessarily mean semantic regions. Continuous mesh baking still requires selection or weight protection. |
| Continuous wall surfaces, opening, and duplicate face repair | cabinets, window frames, hard surface shells | Different structures have different thickness requirements, openings, and normal directions and cannot simply adopt room dimensions. |
| Diagnosis of Overshoot in Contact Segment Interpolation | door stop position, camera docking, props put down | Over-contraction can disrupt the rhythm. Only fix the errors and check the speed and continuity of playback. |

Before calling existing recipes, determine if the primary error is from camera, object pose, volume, topology, or time correspondence. Do not convert all errors into sculpting or smoothing; if the tool cannot express the target shape, change the construction method. Recipes missing migration evidence should retain experimental markers and not claim general applicability.

## Continuously follow up on the ongoing task

When users require continuous learning, maintain a project-level learning queue: sources and viewed time ranges, replicated operations, failure candidates, validation evidence, unaddressed content, and next exercises. Continuously advance authorized reading and local practice within the same task without requesting "continue" after each small exercise. Record course snippet observations, native tool operations, engineering extensions, and real-case effects separately. Convert failures into specific fixes, document validated methods in relevant Skill branches, then move to the next queue item. The queue is a progress log; do not say background learning is in progress when not integrated with a scheduler.
