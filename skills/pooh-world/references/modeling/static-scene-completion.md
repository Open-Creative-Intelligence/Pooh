# Static-scene completion from images and the current scene

Use for incomplete environments when the user requests completion. Keep the selected scene
as the baseline, including its coordinates and scale. Do not start over from an old template.

## Two modes

- Observed: complete missing structures visible in original images or other source frames.
  Unseen regions remain unresolved.
- Imagine: infer plausible backsides, occluded or out-of-frame static structures from the
  observed architecture, materials and spatial relationships. The explicit request permits
  this inference; it does not make it measured reconstruction or authorize replacing motion.

Inspect full originals, representative video frames, current geometry and reliable spatial
evidence. List gaps by region and separate missing geometry from intentional open sky,
doors/windows, circulation or empty space. Bound the environment to a useful coherent scene;
“all places” does not require an infinite world or arbitrary decorative objects.

Preserve dynamic subjects, rigs, carried props, camera parameters, source timing and shared
scale. Record baseline transforms/animation and compare afterward. A stationary subject in
one frame is not necessarily a static object. Resolve identity before editing.

Choose geometry operations from the error: extend/bridge continuous surfaces, add thickness
and backs, complete repeated structures and supports, or locally shape irregular terrain.
Retain observed boundaries and openings; avoid one giant plane hiding missing architecture.
Match material transitions where materials are requested. Keep inferred objects in a separate
InferredCompletion collection and tag completion_basis=inferred. Record source references,
assumptions, modified object IDs and unresolved regions in work/scene-completion-report.json.

Render original views and multiple orbit/overhead views. Review coverage, support, openings,
intersections, occlusion and protected motion. Save editable Blender and GLB candidates with
comparison evidence. Do not auto-accept or claim unseen details are an exact reconstruction.

## Current workbench integration

The “Complete Static Scene” control prepares the task; the normal Generate action submits it. All project
reference images are attached by ID; original video remains project evidence. The request is
stored as mark.scene_completion with schema static-scene-completion-v1 and mode observed or
imagine, and the shared Agent runtime supplies execution guidance. Existing local selection
and dynamic-composition controls do not narrow or override this explicit static task.
This integration prepares and runs the existing Agent workflow; it is not a separately trained
completion model and does not guarantee complete geometry without inspecting its output.
