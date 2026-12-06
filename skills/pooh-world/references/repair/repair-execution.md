# Geometry Repair: Evidence and Review Status

This entry checks if the record is complete, does not execute Blender, does not automatically judge similarity, and cannot prove the submitter did not forge evidence. The web page and old runner are not yet automatically integrated. When manually executing geometry repair using this Skill, records should be logged through this entry; the old general event `checked` still only indicates checking, not improvement.

## Execute steps

1. Save the modified scene, then extract the evaluated mesh and world transform fingerprints at the same frame using `scripts/capture_geometry.py`. Record the target object name and the names of objects to protect.
2. Write down the original evidence, the issue, the affected area, and the proposed operations. `proposed` only indicates a plan.
3. Run actual Blender operations, save the new candidate scene, script, and execution log, then extract the modified fingerprint at the same frame. Mark as `executed` only if the operation succeeds and the target geometry/transform changes. Changes in file metadata, repeated exports, or only textual responses do not count as geometry fixes.
4. Render before and after with identical camera, lighting, frame, resolution and shading. The agent or user should inspect whether the change improved the target and whether other views regressed. Record `reviewed_improved` or `reviewed_rejected`. Verify that protected objects are unchanged before acceptance. On rejection, the operator selects the previous version to restore.
5. Use `run_record.py record` to write events; errors will be reported if evidence is missing or states are contradictory, preventing successful records. For no changes or anomalies, use ordinary failed/generated events to record reasons, and do not count them as "fixed".

Blender command: `blender -b before.blend --python "$SKILL/scripts/capture_geometry.py" -- /absolute/new-before.json`. Modify similarly after. Script does not overwrite existing files; output contains only mesh fingerprints, not replacing saved scenes. It does not check materials, lights, or non-Mesh objects; material fixes are reviewed separately. Floating-point or topological changes only indicate change, not meaningfulness.

## Event format

All files use absolute paths; events are read by `run_record.py record --run ... --event ...`.

```json
{
  "stage": "geometry_repair",
  "status": "checked",
  "repair": {
    "id": "ear-join-01",
    "phase": "reviewed_improved",
    "problem": "The original shows a continuous ear base. The current model has a gap.",
    "operation": "Bridge the ear-base boundary and smooth it locally.",
    "targets": ["Head"],
    "protected_objects": ["Body"],
    "reference_image": "/absolute/source.png",
    "implementation": "/absolute/repair.py",
    "execution_log": "/absolute/blender.log",
    "candidate_asset": "/absolute/candidate.blend",
    "before_geometry": "/absolute/before.json",
    "after_geometry": "/absolute/after.json",
    "before_render": "/absolute/before.png",
    "after_render": "/absolute/after.png",
    "render_conditions": "/absolute/conditions.json",
    "review": {
      "by": "agent",
      "decision": "accept",
      "reason": "The front-view gap at the ear base is smaller and the visible source silhouette is preserved.",
      "regression_check": "The side and oblique views show no new intersections. The back is unverified."
    }
  }
}
```

conditions.json contains equal `before` and `after` dictionaries with `camera` (actual matrix/projection settings), `lighting`, `resolution`, `frame`, `shading`. This is the runner's submitted condition log; the tool checks equality but does not retroactively verify that the rendered images used these settings.

phase corresponds to event status: proposed→planned; executed→generated; two reviewed→checked. Propose phase needs only id/problem/operation/targets/reference_image; execute phase needs script, log, asset, two geometry snapshots; review phase needs render, conditions, and review conclusion. Reject corresponds to reviewed_rejected.

`quality_verified_automatically` is always false, and improvements are attributed to the actual reviewer. New and old geometry must be the same frame; it still cannot prove correct alignment with the source video or camera.
