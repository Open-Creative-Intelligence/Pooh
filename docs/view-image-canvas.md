# AI image canvas

The canvas is a frontend workspace around the existing frozen-view image workflow. It does not add a generation endpoint or relax plan confirmation. `view-image-canvas-api.js` sends the same snapshot, reference-source, review, SHA-256 confirmation, adoption and result-import contracts as `view-images.js`. The latter remains available to legacy validation clients through `?view_image_control=1`.

## Where existing controls moved

| Existing panel feature | Canvas location |
| --- | --- |
| Prepare from current view | Camera viewfinder → shutter; bottom direction field → Prepare |
| Automatic / edit original / new view | Generation node → ⋯ → mode |
| Base scene version | Generation node → ⋯ → base version |
| Strict / moderate / loose layout | Generation node header; click to cycle |
| Target-camera edit base | Generation node → ⋯ → target edit base; forces strict |
| Previously adopted consistency image | Generation node → ⋯ → consistency checkbox |
| Automatic reference selection | Reference cards at left; automatic badge and role/subject label |
| Add / replace / crop reference | Dashed add card, hover replace/crop, or card metadata |
| Reorder / remove reference | Drag cards; hover × or Delete after selection |
| Exclude a reference from generation | Click its SVG connection or focus the connection and press Enter/Delete; reconnect on the card |
| Video / project images / generations / upload | Four picker tabs with grids; video filmstrip and exact-time control |
| Source-colour / IDs / depth / skeleton | Generation node pills |
| Raw and simplified white model, packed inputs | Click generation preview → image tabs |
| Annotation, changes, scene information, omitted inputs | Generation preview → details |
| Bilingual reviewed plan | Bubble beside generation node, English disclosure |
| Revise direction / confirm | Bottom direction; Modify; explicit Confirm generation button |
| Previously reviewed plans | Top bar → Reviewed plans; load selected plans with their stored hashes |
| Completed tasks from previous sessions | Top bar → Generation history; load results without submitting or regenerating |
| Results and older versions | Right-hand cards for the same camera, projection and time; older results faded |
| Three-image comparison and quality checks | Result hover → Compare; draggable dividers |
| Adopt / use as reference / download | Result hover; drag result to reference column |
| Cancel a running generation | Top bar during generation |
| Download package / import external PNG result | Generation preview → details |

## Camera and image frames

Opening the canvas takes the current view, or the director viewfinder pose, time and aspect. Preview rendering uses the workbench renderer. The shutter freezes the pose, including its projection matrix. Unfreezing, changing time/aspect or moving the camera invalidates its snapshot. Generation and review always use a frozen snapshot. The camera card offers orbit, right-drag pan, wheel dolly, focal presets, thirds, enlargement and existing-camera thumbnails. Phone takeover starts at the card pose; a phone snapshot freezes that card.

The director's K shortcut and ◆ button pin the active camera/time. The camera-keyframe button remains available separately. Pins are also shown on cut segments, where double-click adds a pin; cameras outside the cut remain eligible. Pin edits use the existing stage edit/undo/save operations. `image_frames` is optional in older documents. Each entry stores a camera ID, fractional time, selection and scene-version tag. `image_covers` maps camera IDs to retained result paths. Removing a camera removes its pins and cover. These fields belong to the existing version-tagged director document, whose revisions remain independent of accepting another scene model.

Selected frames are sorted by camera order and time. Each gets a camera/generation pair. Reference ownership is retained per frame, with identical source/role/crop references deduplicated across frames. Disconnected references are omitted from authoritative snapshot payloads. Shared direction and optional frame-specific notes are reviewed serially. One confirmation captures all reviewed task IDs and hashes; generation proceeds one task at a time. Failure is retained and later frames continue. Retrying a frame is an explicit review/confirm operation. Switching projects stops further submissions.

Click a result to choose it for the storyboard. The storyboard labels shot, time and focal length, exports a PNG without stretching images, and can assign a result as a director-camera cover. No adoption happens automatically.

## What the result represents

The camera and control images guide the generated frame. Use Compare to check the result
against the frozen view, or download the original-size image. Image generation leaves the
editable 3D scene in place. A generated frame can fill in unseen details, so use the scene
and its source evidence when checking camera or geometry.

See [reference images and controls](view-image-references.md),
[appearance consistency](view-image-consistency.md), and
[quick edits](view-image-quick-edit.md) for those controls in more detail.

## Validation

Run `scripts/check.py` with Node, FFmpeg and FFprobe configured. The core/API tests cover immutable cameras, pin selection/order, reference connections and payload order, hash confirmation and a queue with an intervening failed frame. Python tests cover optional document fields, invalid camera/time/selection/cover data and persisted fractional times.

Use `scripts/platform_run.py --view-image-canvas PROJECT --out DIR` for browser acceptance on a new project copy. It uses real snapshot and picker endpoints, browser-only review/generation/adoption doubles, and an existing image as an explicitly recorded display fixture. It must not be reported as new model generation. It records desktop, narrow-screen, plan-bubble, comparison and storyboard screenshots plus an exported storyboard. Every attempt retains its run record, including failures.

## Rendering and persisted history

Camera previews and existing-camera thumbnails are cached by pose, time, aspect, scene version and stage revision. Model-only views preserve their actor visibility when snapshotting. The visible camera library has its own pin lanes and counts, including cameras outside the cut. A fixed summary opens selected frames without depending on a hidden director panel. Stage saves are serialized to avoid conflicting revisions after rapid pin edits.

Storyboard PNG labels use the computed UI font and await font loading. Browser tests load a local CJK font from `POOH_TEST_CJK_FONT` when set (otherwise the system font is used); the product does not load an external font CDN. Completed tasks can be opened with `poohImageCanvas.openResults(items)` without review or generation.


## Frame checklist

`view-image-frame-list.js` presents the canvas's existing frozen frames without owning model requests. Multi-frame opens default to the checklist; one frame defaults to the graph. The same ordered frame array drives selected-only preparation, confirmation, and storyboard order. Unchecked frames stay visible; removing a pinned frame uses the director's undoable document edit and never deletes image tasks/results.

Pinned frames retain their pin IDs. Reopening after director edits reconciles camera/time changes and new/deleted pins while retaining unchanged frozen evidence, reference assignments and local ordering. New pins have a New badge. The list has grouped previews, colour-ID hover, keyboard navigation and a source-time viewer. The graph groups shared references into one labelled edge, collapses other camera finders, and can filter to the current frame.

Use `scripts/platform_run.py --frame-list PROJECT --out DIR` for a browser smoke test with model calls simulated. See [browser validation](browser-validation.md).

### Animation keyframes

The canvas now defaults to `mode: keyframe`, including at an exactly matched source
camera. The snapshot is rendered as `new_view` with `plan.workflow: keyframe`:
current animation layout determines camera, placement, scale, action and occlusion.
The original artwork is selected as style only, never as an edit base. Automatically
selected source identity/action crops are not carried over; explicitly selected
object references and established designs still provide appearance without restoring
positions from an earlier frame. Render, colour IDs, depth and skeleton are enabled
by default and retained ahead of appearance cards when budgeting logical inputs.
An explicit original-image editing mode remains available for separate local edits.
Previously reviewed packets remain immutable; reopen the frame workspace and prepare
new keyframe plans to use the new workflow.

## 中文

导演台用 K 或 ◆ 固定当前构图和时间。多帧出图默认打开清单，单帧默认打开画布。可以勾选、排序、放大预览，或回到导演台对应时间。清单删除会同步移除图钉，可用导演台撤销。已生成图片仍在历史里。

每一帧用冻结的机位和场景准备控制图、参考图及方向说明。核对方案后确认才出图。共用和单帧参考图分别显示，断开的连线会排除相应参考。动画关键帧默认以当前白模确定机位、站位、大小、动作和遮挡。原画提供风格。改原图模式另可选。分镜可导出 PNG 或设为导演台镜头封面。
