"""Agent-facing temporal stages: inspect -> code canonical asset -> bind -> validate."""
import asyncio
import hashlib
import json
from spatial_harness.reconstruction.motion import analyze


class TemporalWorkflow:
    def __init__(self,ws,call,visual=None):self.ws=ws;self.call=call;self.visual=visual

    async def analyze_object_motion(self,object_id:str)->dict:
        """Estimate rigid transforms from a tracked object's per-frame point clouds. Bounded ICP, no LLM image cost. Failed registration remains unknown, not a static/dynamic label. Build canonical white meshes at representative pose before animation."""
        return await asyncio.to_thread(analyze,self.ws,object_id)

    async def begin_scene_animation(self, candidate_only: bool = False)->dict:
        """Finish the static stage before animation: remeasure any active grounded contract, require ALL declared checks to pass, archive it and retain its validation. candidate_only=True allows an explicitly unaccepted diagnostic candidate while retaining failed constraints for final validation. Default remains strict."""
        return await self.call('temporal_begin',candidate_only=True) if candidate_only else await self.call('temporal_begin')

    async def animate_scene_object(self,object_id:str,object_names:list[str],mode:str='rigid',fps:int=24)->dict:
        """Bind an existing coded white asset to estimated motion: rigid transforms, bounded deform shape keys, or skeleton from worker pose evidence. Requires analyze_object_motion first. Preserves coded topology. Does not certify original motion or identity. Rebinding existing animation is refused; use a fresh candidate. All objects share source time origin."""
        if mode not in {'rigid','deform','skeleton'} or type(fps)!=int or not 1<=fps<=60:raise ValueError('Invalid mode or FPS')
        if not object_names or len(object_names)>100 or any(not isinstance(n,str) or not n for n in object_names):raise ValueError('Declare 1–100 mesh parts')
        tag=hashlib.sha256(object_id.encode()).hexdigest()[:16];path=f'work/motion/{tag}.json'
        report=json.loads(self.ws.path(path).read_text());manifest=self.ws.path('evidence/reconstruction/manifest.json')
        if report['source_manifest_sha256']!=hashlib.sha256(manifest.read_bytes()).hexdigest():raise ValueError('Evidence changed; reanalyze motion')
        if report.get('missing_frames'):raise ValueError('Track has missing frames: visibility/occlusion is unresolved; do not interpolate across missing evidence')
        if report['object_id']!=object_id:raise ValueError('Motion report mismatch')
        if self.ws.path('work/grounded-contract.json').exists():raise ValueError('Active static geometry contract: finish its constraints and call begin_scene_animation first')
        plan={'object_id':object_id,'parts':object_names,'mode':mode,'fps':fps,'report':path,
              'root_name':'Motion_'+tag,'result':f'work/motion/{tag}-binding.json','validation':f'work/motion/{tag}-validation.json'}
        script=f'work/motion/{tag}-bind.py';self.ws.path(script).write_text('import temporal_blender\ntemporal_blender.bind('+repr(str(self.ws.root))+','+repr(plan)+')\n')
        result=await self.call('execute',script=script,allowed_objects=object_names+[plan['root_name']],preview_objects=object_names)
        if not result.get('ok'):return result
        self.ws.path(f'work/motion/{tag}-plan.json').write_text(json.dumps(plan,indent=2))
        if self.visual and result.get('preview'):self.visual.pending_renders=[result['preview']]
        return {**result,'motion_verified':False,'next_action':'validate_scene_motion, then inspect temporal previews; do not declare animation fidelity from export success'}

    async def execute_animation_script(self, object_id: str, object_names: list[str], rig_names: list[str],
                                       script: str, evidence_note: str, fps: int = 24) -> dict:
        """Execute the coding agent's Blender rig/skin/keyframe script and register mandatory temporal checks. Build existing canonical meshes first. Estimates must be disclosed, never treated as observed motion. No generated fallback animation."""
        if type(fps)!=int or not 1<=fps<=60:raise ValueError('Invalid FPS')
        if not object_names or len(object_names)>100 or len(rig_names)>20:
            raise ValueError('Declare mesh parts and up to 20 rig/helper objects')
        names=object_names+rig_names
        if len(set(names))!=len(names) or any(not isinstance(n,str) or not n or len(n)>120 for n in names):
            raise ValueError('Unique bounded object names required')
        if not isinstance(evidence_note,str) or not 1<=len(evidence_note)<=3000:
            raise ValueError('Describe observed evidence, estimates and missing motion')
        path=self.ws.path(script)
        if not path.is_relative_to(self.ws.path('work')) or path.suffix!='.py' or not path.is_file():
            raise ValueError('Write a work/*.py script first')
        from spatial_harness.agent.execution_policy import validate_script
        code=path.read_text();validate_script(code)
        if self.ws.path('work/grounded-contract.json').exists():
            raise ValueError('Finish static constraints and begin_scene_animation first')
        from spatial_harness.scene.track_constraints import enabled as track_enabled
        from spatial_harness.agent.combined_feedback import soft_enabled
        if track_enabled(self.ws) and not soft_enabled(self.ws):
            contract=self.ws.path('work/track-constraints.json')
            if not contract.exists():raise ValueError('Call bind_track_constraints after inspecting identity in >=2 tracked frames before coding animation')
            constraints=json.loads(contract.read_text())
            binding=next((b for b in constraints['objects'] if b['track_id']==object_id),None)
            if binding is None or set(binding['mesh_names'])!=set(object_names):raise ValueError('Animation target must match the declared track-to-mesh binding')
        manifest=self.ws.path('evidence/reconstruction/manifest.json')
        data=json.loads(manifest.read_text())
        obj=next((o for o in data['objects'] if o['id']==object_id),None)
        if obj is None or len(obj['frames'])<2:raise ValueError('Need a known track with multiple observations')
        if data.get('time_basis')=='view_order_not_time':raise ValueError('Photos are not motion timing')
        tag=hashlib.sha256(object_id.encode()).hexdigest()[:16]
        plan={'object_id':object_id,'parts':object_names,'rig_names':rig_names,'root_name':'AgentMotion_'+tag,'mode':'agent_script','fps':fps,
              'time_origin_seconds':data['frames'][0]['time_seconds'],
              'source_manifest_sha256':hashlib.sha256(manifest.read_bytes()).hexdigest(),
              'script':script,'script_sha256':hashlib.sha256(code.encode()).hexdigest(),
              'evidence_note':evidence_note,'motion_verified':False,
              'validation':f'work/motion/{tag}-validation.json'}
        if self.ws.path(f'work/motion/{tag}-plan.json').exists():
            raise ValueError('Track already bound; use a fresh candidate for rebinding')
        # Retain exact authored code, including on a failed execution.
        snapshot=self.ws.path(f'logs/animation-scripts/{tag}.py');snapshot.parent.mkdir(parents=True,exist_ok=True);snapshot.write_text(code)
        result=await self.call('execute',script=script,allowed_objects=names,preview_objects=object_names)
        if not result.get('ok'):return result
        dest=self.ws.path(f'work/motion/{tag}-plan.json');dest.parent.mkdir(parents=True,exist_ok=True);dest.write_text(json.dumps(plan,indent=2))
        if self.visual and result.get('preview'):self.visual.pending_renders=[result['preview']]
        return {**result,'motion_verified':False,'time_origin_seconds':plan['time_origin_seconds'],
                'next_action':'validate_scene_motion and inspect temporal renders; review results using the evidence skill. Script execution is not motion fidelity.'}

    async def validate_scene_motion(self,object_id:str)->dict:
        """Evaluate animated meshes against every observed frame and render start/middle/end. Reports diagnostic support, never 1:1 recovery. Reject/repair failing candidates and inspect previews with view_scene_image."""
        tag=hashlib.sha256(object_id.encode()).hexdigest()[:16]
        result=await self.call('temporal_validate',plan=f'work/motion/{tag}-plan.json')
        if self.visual and result.get('previews'):self.visual.pending_renders=result['previews']
        return result

    async def inspect_animation_stability(self, object_names: list[str])->dict:
        """Read-only full-timeline frame/half-frame check of an authored candidate, even without tracked-cloud data. Reports named size changes, large rotations and broken connected bones. Review flagged source timestamps; fast motion is not automatically an error. No smoothing, acceptance or geometry edits."""
        if not object_names or len(object_names)>120 or len(set(object_names))!=len(object_names) or any(not isinstance(n,str) or not n for n in object_names):
            raise ValueError('Declare 1–120 unique animation objects')
        return await self.call('animation_stability',object_names=object_names)


async def validate_all(ws,call):
    """Final automatic gate; re-evaluate current scene, never trust stale saved checks."""
    reports=[]
    for path in sorted(ws.path('work/motion').glob('*-plan.json')):
        r=await call('temporal_validate',plan=str(path.relative_to(ws.root)),render_previews=False)
        reports.append({'plan':str(path.relative_to(ws.root)),**r})
    # Coded/video-only animations may not have a point-cloud binding plan.
    # Check them too; an unregistered animation is not exempt from diagnostics.
    stability=await call('animation_stability')
    if stability.get('applicable') or not stability.get('ok'):
        reports.append({'kind':'animation_stability',**stability,
            'sampling_check_passed':bool(stability.get('ok') and stability.get('structural_passed'))})
    unresolved=[]
    for path in sorted(ws.path('work/motion').glob('static-validation-*.json')):
        validation=json.loads(path.read_text())
        if not validation.get('all_pass') or validation.get('unknown_count'):
            unresolved.append(str(path.relative_to(ws.root)))
    from spatial_harness.scene.track_constraints import enabled as track_enabled
    if track_enabled(ws):
        if ws.path('work/track-constraints.json').exists():
            result=await call('track_constraints_validate')
            reports.append({'kind':'observed_point_to_surface','sampling_check_passed':result.get('passed',False),**result})
        else:
            reports.append({'kind':'observed_point_to_surface','ok':False,'sampling_check_passed':False,'reason':'Track identity binding and constraints missing'})
    return {'applicable':bool(reports or unresolved),'unresolved_static_checks':unresolved,'passed':not unresolved and all(r.get('ok') and r.get('sampling_check_passed') for r in reports),
            'motion_verified':False,'objects':reports}
