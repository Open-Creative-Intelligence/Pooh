from __future__ import annotations

import json
import asyncio
import os
import functools
import inspect


def recoverable_tool(fn, *, workspace=None):
    """Expected local-tool errors go back to the agent; cancellation still propagates."""

    def failure(exc):
        error = (str(exc) or type(exc).__name__)[:500]
        if workspace is not None:
            workspace.log('tool_error', tool=fn.__name__, error=error)
        return {
            "ok": False,
            "error_code": type(exc).__name__,
            "error": error,
            "next_action": "Correct the tool arguments or report the limitation; do not assume success.",
        }

    if inspect.iscoroutinefunction(fn):

        @functools.wraps(fn)
        async def wrapped(*args, **kwargs):
            try:
                return await fn(*args, **kwargs)
            except Exception as exc:
                return failure(exc)

    else:

        @functools.wraps(fn)
        def wrapped(*args, **kwargs):
            try:
                return fn(*args, **kwargs)
            except Exception as exc:
                return failure(exc)

    return wrapped


from .core import Workspace, blender_execute, validate_artifacts
from spatial_harness.models.providers import BACKENDS, public_error


def local_tools(ws: Workspace, visual=None):
    from .refinement import Refinement
    from .video_frames import VideoFrames

    video_frames = VideoFrames(ws)
    from .motion_evidence import MotionEvidence

    motion_evidence = MotionEvidence(ws)

    def load_evidence_skill() -> dict:
        """Load evidence-curation skill and versioned project guidance for the current coding model."""
        from .agent.evidence_skill import load

        return load(ws)

    def load_modeling_evidence_template() -> dict:
        """Read the detailed handoff template. It defines information fields, not a prescribed evidence-selection strategy."""
        from .agent.evidence_skill import BASE
        from .agent.completion_policy import GUIDANCE

        return {
            'template': (BASE.parent / 'references/evidence-template.md').read_text(),
            'completion_guidance': GUIDANCE,
            'role': 'information interface; choose your own evidence and method',
        }

    def read_modeling_evidence(claim_id: str | None = None, include_history: bool = False) -> dict:
        """List inherited conclusions, check outcomes and legacy context. Read an ID for its views, changed/missing sources and optional history."""
        from .agent.modeling_evidence import read_packet

        return read_packet(ws, claim_id, include_history)

    def save_modeling_evidence(
        packet: dict,
        source_paths: list[str],
        claim_id: str | None = None,
        base_revision: int | None = None,
        reason: str | None = None,
    ) -> dict:
        """Save one conclusion under a stable claim_id. Supply objects (stable IDs), kind (observation, measurement,
        inference, hypothesis or unknown), finding, use and check. These five fields and the optional missing_view and
        check_result are the complete claim packet schema. Put frame/photo paths in source_paths. The tool
        derives each source's view, frame index and PTS from its citation. An optional check_result records
        outcome, detail and a cited evidence_path after a comparison.
        For corrections supply the current base_revision, reason and complete updated claim.
        Omitting claim_id saves a free-form summary alongside the claims."""
        from .agent.modeling_evidence import save_packet

        return save_packet(ws, packet, source_paths, claim_id, base_revision, reason)

    def revise_evidence_skill(
        base_revision: int, guidance: str, lesson: str, result_paths: list[str]
    ) -> dict:
        """Review actual results and version project guidance. Records unchanged guidance too; never certifies quality."""
        from .agent.evidence_skill import revise

        return revise(ws, base_revision, guidance, lesson, result_paths)

    async def organize_scene_evidence(
        object_ids: list[str], frame_index: int | None = None
    ) -> dict:
        """Interpret 1–6 source objects using the separately configured evidence model. Measurements remain immutable. Returns observed/inferred/uncertain and version. No scene changes or model fallback."""
        from .agent.evidence_agent import organize

        return await organize(ws, object_ids, frame_index=frame_index)

    async def review_scene_evidence(
        object_ids: list[str], issue: str, base_version: int, frame_index: int | None = None
    ) -> dict:
        """Revisit evidence conflicts, not code errors. Requires current version and concrete issue; maximum two review attempts per object. Original inputs, never generated renders, ground revisions."""
        if not issue.strip():
            raise ValueError('Describe a concrete evidence conflict')
        from .agent.evidence_agent import organize

        return await organize(
            ws, object_ids, issue=issue, base_version=base_version, frame_index=frame_index
        )

    def prepare_scene_evidence(
        object_ids: list[str] | None = None, frame_index: int | None = None
    ) -> dict:
        """Join segmentation IDs, source photos and measured object-cloud bounds. Max 20 IDs; use a common frame for relationships. No semantic support/contact claims. Writes work/scene-evidence.json without changing geometry."""
        from .reconstruction.scene_evidence import prepare

        return prepare(ws, object_ids, frame_index)

    def measure_scene_region(
        frame_index: int,
        polygon: list[list[float]],
        object_id: str | None = None,
        exclude_object_ids: list[str] | None = None,
        confidence_quantile: float | None = None,
        plane_tolerance: float | None = None,
        use_frame_high_confidence: bool = False,
    ) -> dict:
        (
            'Measure visible bounds and a plane in a normalized inference-image polygon with '
            'optional same-frame SAM masks. Set use_frame_high_confidence to fit the stored VGGT '
            'frame-wide high tier. confidence_quantile ranks within the remaining selection. Returns '
            'coverage and source hashes.'
        )
        from .reconstruction.region_measurement import measure

        return measure(
            ws,
            frame_index,
            polygon,
            object_id,
            exclude_object_ids,
            confidence_quantile,
            plane_tolerance,
            use_frame_high_confidence,
        )

    def inspect_reconstructed_objects() -> dict:
        """Read per-object GPU reconstruction summaries: shared coordinates, bounds and representative frame paths. Motion remains unknown; use the point clouds as structural constraints and code editable meshes, never fuse moving poses."""
        from .reconstruction.bundle import summary

        return summary(ws)

    def inspect_metric_evidence() -> dict:
        """List MoGe source-image hashes, depth/normal frames and scale status. Predicted metres are not measured truth; no Blender alignment or rescaling occurs."""
        path = ws.path('evidence/metric/index.json')
        return (
            json.loads(path.read_text())
            if path.exists()
            else {'frames': [], 'status': 'unavailable'}
        )

    def measure_metric_distance(frame_id: str, pixels: list[list[int]]) -> dict:
        """Measure two [x,y] pixels in ONE MoGe frame. Returns predicted 3D straight-line distance and surface-normal angle, not a calibrated world-space constraint."""
        from .metric_evidence import measure_registered

        index = inspect_metric_evidence()
        frame = next((f for f in index['frames'] if f['id'] == frame_id), None)
        if frame is None:
            raise ValueError('Unknown metric frame; inspect_metric_evidence first')
        return {
            **measure_registered(ws, frame, pixels),
            'frame_id': frame_id,
            'source_image': frame['image'],
            'image_sha256': frame['image_sha256'],
            'model': index['model'],
        }

    def list_input_videos() -> dict:
        """List task videos and sampling limits. Use only when existing references lack a needed view."""
        return video_frames.catalog()

    async def request_video_frames(video_id: str, timestamps: list[float], reason: str) -> dict:
        (
            'Extract 1–3 frames at exact seconds from a task video; at most 12 new frames per task. '
            'Repeated timestamps reuse cached files. Returns image paths and timestamps, not image '
            'tokens; inspect them with view_scene_image, subject to its existing per-edit limit. '
            'Explain what missing evidence the frames should provide.'
        )
        return await video_frames.extract(video_id, timestamps, reason)

    def read_task_file(path: str, offset: int = 0, max_chars: int | None = None) -> str | dict:
        """Read a workspace UTF-8 file. Small files return text. Large files or an explicit range return
        text, next_offset and eof. Pass next_offset as offset to continue. max_chars accepts 1–8000 characters."""
        p = ws.path(path)
        if max_chars is None and offset == 0 and p.stat().st_size <= 200_000:
            return p.read_text(encoding='utf-8')
        from .token_economy import text_page

        return text_page(ws, path, offset, 6000 if max_chars is None else max_chars)

    def write_script(path: str, code: str) -> str:
        """Write a Blender Python script under work/."""
        p = ws.path(path)
        if not p.is_relative_to(ws.root / "work") or p.suffix != ".py":
            raise ValueError("Only work/*.py script writes allowed")
        from .execution_policy import validate_script

        validate_script(code, path)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(code)
        return path

    async def session_call(action, **fields):
        from .blender_session import request, stop

        task = asyncio.create_task(
            asyncio.to_thread(request, ws, os.getenv("BLENDER_BIN", "blender"), action, **fields)
        )
        try:
            return await asyncio.shield(task)
        except asyncio.CancelledError:
            stop(ws)
            try:
                await asyncio.wait_for(asyncio.shield(task), 3)
            except Exception:
                pass
            raise

    from .agent import edit_context

    async def inspect_edit_context(object_names: list[str] | None = None) -> dict:
        """Refresh bounded scene state and changes since this edit started."""
        result = await session_call('index')
        if not result.get('ok'):
            return result
        return edit_context.inspect_context(ws, object_names)

    async def expand_edit_scope(object_names: list[str], reason: str) -> dict:
        """Declare a necessary dependency BEFORE editing a protected object; requires manual review."""
        result = await session_call('index')
        if not result.get('ok'):
            return result
        return edit_context.expand_scope(ws, object_names, reason)

    def select_edit_references(reference_ids: list[str], reason: str) -> dict:
        """Select 1–3 task references with optional marked/projected crop boxes; does not load images."""
        return edit_context.select_references(ws, reference_ids, reason)

    from .temporal_workflow import TemporalWorkflow

    async def check_motion_contacts(contacts: list[dict], static_names: list[str]) -> dict:
        (
            'Measure declared contacts on current animation. Each contact needs a,b object names, '
            'local_a/local_b xyz anchors, times (source-relative seconds), max_gap (scene units), '
            'evidence_note. Use driven helpers for deforming surfaces. Also check declared static '
            'objects stay fixed. Sampling diagnostics do not certify visual fidelity.'
        )
        return await session_call('motion_contacts', contacts=contacts, static_names=static_names)

    temporal = TemporalWorkflow(ws, session_call, visual)
    from .grounded_tools import GroundedTools

    grounded = GroundedTools(session_call)
    refinement = Refinement(ws, session_call, visual)
    from .modeling_workflow import SceneBuild

    build = SceneBuild(ws, session_call, visual)

    def plan_scene_build(objects: list[dict], scene_objects: list[str]) -> dict:
        (
            'Plan WHOLE scene procedural Blender modeling. Each object: id, parts (exact future '
            'Blender names), reference_ids, criteria, sculpt (bool). Include construction '
            '(mesh-building recipe), parameters (compact finite JSON with source units), evidence '
            '(measurements/frame IDs), inferred (uncertain parts). Scripts can read these designs '
            'from work/scene-build.json. scene_objects lists camera/light/helper names. Workflow: '
            'layout, ALL blockouts, modeling, optional sculpt, materials, assembly. Existing plan '
            'persists.'
        )
        from .modeling_workflow import plan

        return plan(ws, objects, scene_objects)

    def inspect_scene_program() -> dict:
        """Inspect object designs, code snapshot paths/hashes, source integrity and missing declared parts. Writes work/scene-program.json. This source index does not guarantee standalone replay, complete input coverage or video/4D motion fidelity."""
        from .scene_program import report

        return report(ws)

    async def sculpt_mesh(
        asset_id: str,
        object_name: str,
        center: list[float],
        radius: float,
        strength: float,
        operation: str = 'inflate',
        iterations: int = 1,
        observations: str = '',
    ) -> dict:
        (
            'Sculpt actual modeled mesh vertices within a world-space sphere: inflate, smooth, '
            'crease. |strength| <= radius/4, 1–10 iterations. Requires planned sculpt stage and '
            'prior blockout/modeling. Use coding edits/subdivision for sufficient topology first. '
            'Returns staged checkpoint and actual renders; not a full Blender UI brush engine.'
        )
        from .modeling_workflow import read

        data = read(ws)
        allowed = build.scope(data, asset_id, 'sculpt')
        if object_name not in allowed:
            raise ValueError('Sculpt target must belong to the planned object')
        params = dict(
            object_name=object_name,
            center=center,
            radius=radius,
            strength=strength,
            operation=operation,
            iterations=iterations,
        )
        path = 'work/_sculpt_stroke.py'
        ws.path(path).write_text(
            'import modeling_brush\nmodeling_brush.apply(**' + repr(params) + ')\n'
        )
        return await build.execute_modeling_step(asset_id, 'sculpt', path, observations)

    async def scene_index(query: str = "") -> dict:
        """Inspect current Blender objects; query by name before coding. Coordinates are Z-up."""
        return await session_call("index", query=query)

    async def run_blender(
        script: str,
        preview_objects: list[str] | None = None,
        allowed_objects: list[str] | None = None,
    ) -> dict:
        """Run work/*.py in persistent Blender. Return changes and PNG path. Optional exact object-name allowlist rejects other detected changes. Preview targets are Blender object names."""
        if ws.path('work/scene-build.json').exists():
            raise ValueError(
                'Whole-scene build active: use execute_modeling_step so object scope, progress and checkpoints are recorded'
            )
        allowed = (
            refinement.allowed(allowed_objects) if refinement.targets else (allowed_objects or [])
        )
        result = await session_call(
            "execute",
            script=script,
            preview_objects=refinement.targets or preview_objects or [],
            allowed_objects=allowed,
        )
        return await refinement.after(result, allowed) if refinement.targets else result

    async def render_scene_preview(objects: list[str] | None = None) -> dict:
        """Render safely without editing or exporting geometry. Empty list shows whole scene; exact object names isolate a component. Does not count as modeling progress."""
        result = await session_call('render_preview', objects=objects or [])
        if visual and result.get('ok'):
            visual.pending_renders = [result['preview']]
        return result

    async def measure_scene(script: str) -> dict:
        """Run a work/*.py diagnostic in Blender and restore the scene afterwards. Iterate obj.parent_recursive
        for ancestors (nearest first) inside measure_scene. Write measurements to work/*.json and print a compact summary."""
        result = await session_call('measure', script=script)
        error = result.get('error', '')
        if not result.get('ok') and error.startswith('Traceback '):
            result = {
                **result,
                'error': error.rstrip().splitlines()[-1],
                'traceback_log': 'logs/events.jsonl',
            }
        return result

    def measure_scene_layout(
        track_ids: list[str] | None = None,
        height_range: list[float] | None = None,
        source_indices: list[int] | None = None,
        up_hint: list[float] | None = None,
        bounds: list[float] | None = None,
    ) -> dict:
        """Measure a visible furniture footprint in reconstruction units. Select SAM IDs or a residual height slab
        above the fitted floor, up to 24 source views in one shot. Optional aligned XY bounds [xmin,ymin,xmax,ymax].
        Returns both coordinate transforms, measured fits, residuals, a contour file and a height-coloured plan PNG.
        Missing points under occlusion do not establish the unseen shape."""
        from .scene_layout import measure_layout

        result = measure_layout(ws, track_ids, height_range, source_indices, up_hint, bounds)
        return {
            **result,
            'fits': [
                {k: v for k, v in fit.items() if k not in ('outline', 'outline_scene')}
                for fit in result['fits']
            ],
        }

    async def overlay_scene_cloud(
        source_indices: list[int],
        layout_report: str | None = None,
        height_range: list[float] | None = None,
        asset_labels: list[str] | None = None,
        track_bindings: dict[str, str] | None = None,
        frame_at_origin: float = 0,
        scene_to_blender: list[list[float]] | None = None,
    ) -> dict:
        """Compare the saved candidate with visible static geometry at 1–6 original frames/photos.
        Pass measure_scene_layout's report or an above-floor height slab. Bind furniture SAM IDs to asset names.
        Provide the shared world-to-Blender transform if it differs from the native glTF axis conversion.
        Read report for per-frame/asset metrics; inspect every triptych and the top view."""
        from .scene_overlay import overlay

        result = await asyncio.to_thread(
            overlay,
            ws,
            source_indices,
            layout_report,
            height_range,
            asset_labels,
            track_bindings,
            frame_at_origin,
            scene_to_blender,
        )
        return {
            k: result[k]
            for k in ('report', 'top_view', 'cloud_explained', 'model_unsupported', 'issues')
        } | {'triptychs': [f['triptych'] for f in result['frames']]}

    async def measure_cloud_structure() -> dict:
        """Fit source-cloud plane hypotheses without assuming upright axes. Confirm their semantic identity using calibrated photos; returns normals, bases, bounds and residuals. Never modifies geometry."""
        return await session_call('measure_cloud_structure')

    async def geometry_check() -> dict:
        """Validate matched COLMAP PINHOLE photos + axial Z depth against the original PLY. Returns per-view agreement; do not guess coordinates on failure."""
        return await session_call("geometry_check")

    async def reconstruct_surface(
        reference_ids: list[str], stride: int = 8, bbox: list[float] | None = None
    ) -> dict:
        """Build editable photo-textured depth meshes from 1–3 validated views. Optional normalized image bbox limits local repair. Retains holes; not fused/watertight or PBR. Run geometry_check first. Use other views for validation."""
        from .white_model import enabled

        if enabled(ws.root):
            raise ValueError(
                'White models must be built through procedural geometry scripts. Use point clouds/depth only to measure structure; plan_scene_build then execute_scene_blockout.'
            )
        if ws.path('work/scene-build.json').exists():
            raise ValueError(
                'Progressive modeling active: keep depth/point clouds as references and build objects with execute_modeling_step'
            )
        if refinement.targets:
            raise ValueError("Finish component refinement before rebuilding measured surfaces")
        result = await session_call(
            "reconstruct_surface", reference_ids=reference_ids, stride=stride, bbox=bbox
        )
        if visual and result.get('ok'):
            visual.pending_renders = ['work/scene.png']
        return result

    async def compare_reference(reference_id: str) -> dict:
        """Render from a calibrated source camera and measure sampled visible-surface depth errors. Prefer a held-out view not used for reconstruction. Source-view agreement alone is not validation."""
        result = await session_call("compare_reference", reference_id=reference_id)
        if visual and result.get('ok'):
            visual.pending = [reference_id]
            visual.pending_renders = [result['render']]
        return result

    def plan_scene_assets(assets: list[dict]) -> dict:
        (
            'Plan separate editable objects, NOT one scanned scene. Each asset: id (lowercase '
            'snake_case), label, method (scan_patch / plane_box / coding), min/max (Blender-world '
            'XYZ bounds), reference_ids, optional thickness and inferred notes. Bounds are proposed '
            'segmentation, not truth. Scan_patch keeps measured detail; plane_box fits planar '
            'structures; coding supports detailed generated parts.'
        )
        from .asset_plan import save_plan

        return save_plan(ws, assets)

    async def build_scene_asset(asset_id: str) -> dict:
        """Build an independently parented scan patch or fitted planar structure from a saved asset plan. Preserves source layers. Does not complete hidden surfaces. Fix bounds if extraction contains other objects."""
        from .white_model import enabled

        if enabled(ws.root):
            raise ValueError(
                'White-model assets must use the procedural scene build: plan_scene_build, write_script, execute_modeling_step. Keep scans as constraints.'
            )
        if refinement.targets:
            raise ValueError("Assemble assets before starting scoped component refinement")
        return await session_call("build_scene_asset", params={"aid": asset_id})

    async def register_asset_parts(asset_id: str, object_names: list[str]) -> dict:
        """Register coded mesh parts under one asset root, preserving world transforms and making mesh/material data independent. Requires coding method in plan. Parts must fit planned measured bounds (10% margin). Inferred geometry must be documented."""
        return await session_call(
            "register_asset_parts", params={"aid": asset_id, "names": object_names}
        )

    async def edit_scene_asset(
        asset_id: str,
        translation: list[float] | None = None,
        base_color: list[float] | None = None,
        part_names: list[str] | None = None,
    ) -> dict:
        """Move an entire registered asset by relative XYZ; optionally REPLACE selected part materials with independent PBR RGB (0–1). Photo textures are replaced only when base_color is supplied. Moving does not fill the revealed background."""
        return await session_call(
            "edit_scene_asset",
            params={
                "aid": asset_id,
                "translation": translation,
                "base_color": base_color,
                "part_names": part_names,
            },
        )

    async def verify_scene_assets(asset_only: bool = False) -> dict:
        (
            'Check all planned assets exist, test isolated group translation then restore, check '
            'independent meshes/materials and open boundaries. Optional asset_only hides reference '
            'layers for output. Never equate editability with fidelity or background completion. '
            'Also run compare_reference.'
        )
        return await session_call("verify_scene_assets", params={"asset_only": asset_only})

    def check_common_sense() -> dict:
        (
            'After export, check ground support near the cameras, stationary actor parts, standard '
            "figure dimensions, motion and facing marks. requested_objects compares the user's "
            'explicit object list with mesh-bearing GLB names and asset labels. Inspect uncertain '
            'matches against the original before changing geometry.'
        )
        from .scene_sanity import check_candidate

        path = ws.path('work/scene.glb')
        return (
            check_candidate(ws)
            if path.is_file()
            else {'ok': False, 'issues': [], 'note': 'work/scene.glb is not exported yet'}
        )

    async def measure_video_actor_routes(
        track_ids: list[str],
        start_index: int = 0,
        stop_index: int | None = None,
        cut_indices: list[int] | None = None,
    ) -> dict:
        (
            'Measure SAM mask centres and screen speed at original decoder PTS before posing. Use '
            'one shot per window or give its cut indices. Read the returned file for per-frame '
            'pixels, visibility gaps and same-mask VGGT support, and, when SAM 3D Body ran, chest '
            'view yaw, exact review frame indices, and separate provisional shoulder candidates for '
            'occluded hips.'
        )
        from .video_actor_routes import measure

        return await asyncio.to_thread(measure, ws, track_ids, start_index, stop_index, cut_indices)

    async def measure_video_actor_poses(
        track_ids: list[str],
        start_index: int = 0,
        stop_index: int | None = None,
        cut_indices: list[int] | None = None,
    ) -> dict:
        (
            'Measure limb and facing directions on route-verified SAM tracks. Prefer SAM 3D Body, '
            'then mediapipe_3d approximate camera directions on the same mask. MediaPipe image-only '
            'estimates are marked mediapipe_2d. Pass the returned report path directly to '
            'previs_person.follow and check beats and contacts in the original.'
        )
        from .video_actor_poses import measure_poses

        scope = dict(
            tool='measure_video_actor_poses',
            track_ids=track_ids,
            start_index=start_index,
            stop_index=stop_index,
        )
        ws.log('tool_start', **scope)
        result = await asyncio.to_thread(
            measure_poses, ws, track_ids, start_index, stop_index, cut_indices
        )
        ws.log('tool_finish', **scope, report=result['report'])
        return {
            **result,
            'contact_workflow': 'Call previs_person.follow(parts, report_path, track, source_camera), then previs_person.settle(parts, track, source_camera) after placing the set. Save and call check_actor_environment before handing in.',
        }

    async def check_previs_timeline(
        subjects: list[str],
        source_tracks: dict[str, str] | None = None,
        start_index: int = 0,
        stop_index: int | None = None,
        beat_indices: list[int] | None = None,
        frame_at_origin: float = 0,
    ) -> dict:
        (
            'Check the saved .blend on original video PTS for intersections and camera coverage. '
            'Supply subject roots and confirmed SAM IDs. Set beat_indices to save source-camera '
            'pairs and a five-check worksheet per person. Inspect the pairs before marking verdicts. '
            'Use adjacent half-open windows for long clips. For a verified nonzero source time '
            'origin, pass the Blender frame at the first source PTS as frame_at_origin.'
        )
        from .previs_timeline import check

        return await asyncio.to_thread(
            check,
            ws,
            subjects,
            source_tracks,
            start_index,
            stop_index,
            beat_indices,
            frame_at_origin,
        )

    async def check_actor_environment(explanations: dict[str, str] | None = None) -> dict:
        """After follow and settle, audit the saved candidate across the timeline. Inspect the per-issue camera pairs, overview and below-floor view. Pass issue IDs and source-based explanations after reviewing residuals."""
        from .actor_environment import check

        doc = await asyncio.to_thread(check, ws, explanations=explanations)
        return {
            **{
                k: doc[k]
                for k in (
                    'report',
                    'overview',
                    'before_count',
                    'after_count',
                    'summary',
                    'settle_summary',
                )
            },
            'below_floor': doc['images'].get('below_floor'),
            'settle_missing': [
                name for name, r in doc['settle'].items() if r['pooh_settle_frames'] is None
            ],
            'examples': [{k: r[k] for k in ('id', 'text', 'image')} for r in doc['issues'][:12]],
        }

    def check_artifacts() -> dict:
        """List generated artifacts; file presence is not scene correctness."""
        return validate_artifacts(ws)

    def record_previs_beat_review(report: str, observations: list[dict]) -> dict:
        (
            'Save visually inspected beat rows against their paired images. Each row needs '
            'source_index, root, checks from the worksheet (pass/fail/unverified/not_applicable), '
            'verdict (pass/fail/unverified/out_of_view), cue, and a correction for a failed beat. '
            'For a visible person with model_facing in the worksheet, include source_facing for head '
            'and chest, each with cue and sectors (front, front_right, right, back_right, back, '
            'back_left, left, front_left; [] when unclear). Returns failed rows and unreviewed count.'
        )
        from .previs_timeline import record_beat_review

        return record_beat_review(ws, report, observations)

    async def prepare_feedback_pair(frame_index: int) -> dict:
        """Render candidate at an actual reconstruction frame's timestamp and estimated camera. Returns immutable pair_id plus reference/render paths. Inspect BOTH with view_scene_image; estimated camera alignment is not verified."""
        from .agent.combined_feedback import seal_pair

        return seal_pair(ws, await session_call('feedback_render_pair', frame_index=frame_index))

    def organize_combined_feedback(observations: list[dict]) -> dict:
        (
            'Rank self-reviewed issues, never auto-execute fixes. Each observation: object_name, '
            'track_id(optional), pair_ids, reference_bbox [0..1 xyxy], observation, interpretation, '
            'proposed_edit, counterevidence, confidence [0,1], severity 1–3, camera_assessment '
            'consistent/suspected_mismatch/unknown. Cite inspected current pairs. Low confidence, '
            'single-frame support or conflicting evidence returns inspect_before_edit. Visual '
            'severity/confidence determines priority; reliable point deviation only breaks ties, '
            'never a blended fidelity score. Optional region_status: '
            'observed_surface/occluded/unobserved/reconstruction_failed/confirmed_opening/unknown; '
            'visual_support: visible_surface/visible_opening/visible_absence/not_visible/unknown; '
            'proposed_action: adjust/complete/remove/create_opening/inspect. point_reliability: '
            'reliable/partial/unreliable/unknown with point_reliability_reason; only reliable '
            'current measurements with a reason add point priority. Unseen completion needs '
            'completion_basis and remains provisional. Missing points never justify '
            'removal/openings. These are self-assessments, not verified labels.'
        )
        from .agent.combined_feedback import combine

        return combine(ws, observations)

    from .track_constraints import enabled as track_enabled, build as build_tracks

    async def validate_track_constraints() -> dict:
        """Check mapped meshes against each observed point cloud at matching timestamps; returns per-track/per-time surface error. Does not certify identity or visual fidelity."""
        from .agent.edit_context import scene_digest

        result = await session_call('track_constraints_validate')
        result['scene_digest'] = scene_digest(ws)
        ws.path('work/track-constraint-check.json').write_text(json.dumps(result))
        return result

    def bind_track_constraints(bindings: list[dict]) -> dict:
        (
            'Declare track_id -> mesh_names identity mapping. Each binding requires identity_note '
            'and identity_observations [{frame_index, reason}] from >=2 tracked frames. Returns '
            'shared Blender-frame measured centers, visible bounds and immutable source hashes. '
            'Centers are partial observations, not root trajectories. Read source images/masks '
            'before choosing identity.'
        )
        return build_tracks(ws, bindings)

    extra = [bind_track_constraints, validate_track_constraints] if track_enabled(ws) else []
    extra.extend((measure_video_actor_routes, measure_video_actor_poses, record_previs_beat_review))
    return [
        recoverable_tool(t, workspace=ws)
        for t in extra
        + [
            inspect_metric_evidence,
            measure_metric_distance,
            prepare_feedback_pair,
            organize_combined_feedback,
            check_common_sense,
            check_actor_environment,
            check_previs_timeline,
            motion_evidence.request_motion_window,
            check_motion_contacts,
            load_evidence_skill,
            load_modeling_evidence_template,
            read_modeling_evidence,
            save_modeling_evidence,
            revise_evidence_skill,
            organize_scene_evidence,
            review_scene_evidence,
            prepare_scene_evidence,
            measure_scene_region,
            inspect_edit_context,
            expand_edit_scope,
            select_edit_references,
            temporal.begin_scene_animation,
            temporal.analyze_object_motion,
            temporal.animate_scene_object,
            temporal.execute_animation_script,
            temporal.validate_scene_motion,
            temporal.inspect_animation_stability,
            inspect_reconstructed_objects,
            list_input_videos,
            request_video_frames,
            grounded.prepare_grounded_initialization,
            grounded.begin_grounded_edit,
            grounded.validate_grounded_scene,
            read_task_file,
            write_script,
            scene_index,
            run_blender,
            render_scene_preview,
            check_artifacts,
            refinement.begin_refinement,
            geometry_check,
            reconstruct_surface,
            compare_reference,
            plan_scene_assets,
            build_scene_asset,
            register_asset_parts,
            edit_scene_asset,
            verify_scene_assets,
            plan_scene_build,
            build.execute_scene_blockout,
            build.execute_modeling_step,
            measure_scene,
            measure_cloud_structure,
            sculpt_mesh,
            measure_scene_layout,
            overlay_scene_cloud,
            build.check_scene_build,
            inspect_scene_program,
        ]
    ]


def dispatch_tool(
    ws: Workspace,
    max_jobs: int = 3,
    timeout: int = 600,
    allowed_backends: set[str] | None = None,
    on_event=None,
    engine="opencode",
    executor=None,
):
    count = 0
    allowed = set(BACKENDS) if allowed_backends is None else set(allowed_backends)
    blocked = set()

    async def run_coding_task(backend: str, task: str) -> dict:
        """Run the selected API model through OpenCode. Serial scene writes."""
        nonlocal count
        if backend not in BACKENDS:
            return {"ok": False, "error": "Unsupported backend"}
        if backend not in allowed:
            return {
                "ok": False,
                "error": "Backend was not selected for this run; no automatic fallback allowed",
            }
        if backend in blocked:
            return {
                "ok": False,
                "error": "Backend quota/rate limit reached earlier; start a new run after resolving it",
            }
        if not ws.lock.acquire(blocking=False):
            return {"ok": False, "error": "Workspace busy"}
        version = None
        try:
            if count >= max_jobs:
                return {"ok": False, "error": "Coding-job limit reached"}
            count += 1
            if on_event:
                on_event({"stage": "editing", "message": f"{backend} 正在处理场景修改"})
            version = ws.snapshot()
            from .blender_session import request as geometry_request
            from .geometry_gate import regression

            # The geometry check compares against calibrated multi-view cameras. Projects without them
            # (a single photo, video frames, a plain GLB) skip it instead of failing on a missing file.
            calibrated = all(
                ws.path(f'evidence/sparse/0/{n}').is_file() for n in ('cameras.txt', 'images.txt')
            )

            async def measure_geometry():
                if not calibrated:
                    return {
                        'verified': False,
                        'applicable': False,
                        'regions': [],
                        'reason': 'No calibrated multi-view cameras in this project; geometry check skipped',
                    }
                try:
                    measured = await asyncio.to_thread(
                        geometry_request,
                        ws,
                        os.getenv('BLENDER_BIN', 'blender'),
                        'geometry_workflow',
                    )
                    if not measured.get('ok'):
                        return {
                            'verified': False,
                            'regions': [],
                            'reason': measured.get('error', 'Geometry check failed'),
                        }
                    return measured
                except Exception as exc:
                    return {
                        'verified': False,
                        'regions': [],
                        'reason': f'Geometry check unavailable: {type(exc).__name__}',
                    }

            if on_event:
                on_event(
                    {
                        'stage': 'geometry_check',
                        'message': (
                            '正在检查原始坐标与多视角几何，建立修改前基线'
                            if calibrated
                            else '这个项目没有多视角相机数据，跳过几何检查'
                        ),
                    }
                )
            geometry_before = await measure_geometry()
            ws.path('logs/geometry-before.json').write_text(
                json.dumps(geometry_before, ensure_ascii=False)
            )
            task += (
                '\nDiagnostic geometry baseline: read logs/geometry-before.json; unavailable calibration '
                'does not block building a candidate. Preserve the original calibrated world '
                'coordinates; never fit the whole scene by bounding box. Prioritize the user-selected '
                'image region and concrete visual discrepancies; use reliable measurements to support '
                'local edits. Missing calibration means unverified, not permission to invent '
                'measurements. Final geometry checks run automatically and regressions roll back.'
            )
            from spatial_harness.agent.backends import execute_backend

            result = await (executor or execute_backend)(
                backend, ws, task, timeout, on_event=on_event, engine=engine
            )
            if result.get('cut_off'):
                # Stopped at the time limit with a saved scene. The Blender worker may still be finishing a
                # request (and rolling back or restoring files), so wait for it before judging the files.
                try:
                    settled = await asyncio.to_thread(
                        geometry_request, ws, os.getenv('BLENDER_BIN', 'blender'), 'index'
                    )
                except Exception as exc:
                    settled = {'ok': False, 'error': type(exc).__name__}
                if settled.get('ok'):
                    result.update(ok=True, needs_manual_review=True)
                    result.pop('error', None)
                else:
                    result['cut_off'] = False
            geometry_after = await measure_geometry()
            ws.path('logs/geometry-after.json').write_text(
                json.dumps(geometry_after, ensure_ascii=False)
            )
            geometry_issues = regression(geometry_before, geometry_after)
            result['geometry_validation'] = geometry_after
            # Never let a visual/model self-review override missing geometric evidence.
            result['needs_manual_review'] = bool(
                result.get('needs_manual_review') or not geometry_after.get('verified')
            )
            from .agent.combined_feedback import soft_enabled

            soft_feedback = soft_enabled(ws)
            if geometry_issues and not soft_feedback:
                result.update(
                    ok=False,
                    error='几何检查发现退步，已保留原场景。' + '; '.join(geometry_issues[:5]),
                )
            if on_event:
                on_event(
                    {
                        'stage': 'geometry_check',
                        'message': (
                            (
                                '几何检查发现偏差，保留候选供修正'
                                if soft_feedback
                                else '几何检查发现退步，将回退修改'
                            )
                            if geometry_issues
                            else (
                                '抽样几何检查通过；外观仍需确认'
                                if geometry_after.get('verified')
                                else (
                                    '没有相机数据可核对几何，请在预览里确认形状和比例'
                                    if geometry_after.get('applicable') is False
                                    else '几何尚未验收：' + geometry_after.get('reason', '缺少测量')
                                )
                            )
                        ),
                    }
                )
            from .temporal_workflow import validate_all

            async def temporal_call(action, **fields):
                return await asyncio.to_thread(
                    geometry_request, ws, os.getenv('BLENDER_BIN', 'blender'), action, **fields
                )

            try:
                temporal_checks = await validate_all(ws, temporal_call)
            except Exception as exc:
                if not soft_feedback:
                    raise
                temporal_checks = {
                    'applicable': True,
                    'passed': False,
                    'motion_verified': False,
                    'reason': 'Quality diagnostic unavailable: ' + type(exc).__name__,
                    'objects': [],
                }
            result['temporal_validation'] = temporal_checks
            if temporal_checks['applicable']:
                result['needs_manual_review'] = True
                if not temporal_checks['passed'] and not soft_feedback:
                    result.update(
                        ok=False,
                        error='动画逐帧检查未通过，已保留原场景。请检查对象轨迹、缺帧和白模结构。',
                    )
            if soft_feedback:
                result['quality_status'] = (
                    'unverified'
                    if not geometry_issues and temporal_checks.get('passed')
                    else 'needs_improvement'
                )
                result['needs_manual_review'] = True
            checks = validate_artifacts(ws)
            if not result.get("ok") or not checks["artifact_check_passed"]:
                if (
                    ws.path('work/grounded-validation.json').exists()
                    or geometry_issues
                    or temporal_checks['applicable']
                ):
                    import shutil

                    shutil.copytree(
                        ws.path('work'), ws.path('logs/grounded-best-candidate'), dirs_exist_ok=True
                    )
                    result['retained_candidate'] = 'logs/grounded-best-candidate'
                ws.restore(version)
                result["ok"] = False
                result["rolled_back"] = True
            result.update({"backend": backend, "before_version": version, "checks": checks})
            ws.log("coding_task", **result)
            if on_event:
                on_event(
                    {"stage": "checking", "message": "已检查输出文件；几何与视觉质量仍需预览确认"}
                )
            return result
        except asyncio.CancelledError:
            if version:
                ws.restore(version)
            raise
        except Exception as exc:
            if version:
                ws.restore(version)
            ws.log("coding_error", backend=backend, error=type(exc).__name__)
            error = public_error(exc)
            ws.log("provider_failure", **error)
            if error["error_code"] == "quota_or_rate_limit":
                blocked.add(backend)
            return {**error, "rolled_back": version is not None}
        finally:
            ws.lock.release()

    return run_coding_task
