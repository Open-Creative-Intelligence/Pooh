"""Persistent, evidence-backed whole-scene modeling, not scan-surface substitution."""
import json
import re
import shutil
import uuid

GUIDANCE = '''For whole-scene creation use plan_scene_build, then execute_modeling_step.
Reconstruct by programming: describe each object's construction, compact parameters,
supporting evidence and inferred parts in the plan. Use named functions for semantic components
(wall with openings, swept arch, continuous sculpted body) and keep measured dimensions explicit.
Read the saved design parameters from work/scene-build.json in scripts rather than repeatedly
guessing dimensions. Preserve object identity across local code edits. Use procedural mesh edits,
profile sweeps, booleans, subdivision and vertex deformation to reach the observed silhouette.
When motion is requested, write explicit transforms/rig/deformation code from time-stamped evidence;
never call a made-up animation observed motion. Input video/4D data requires aligned timestamps and
object correspondences; report absent data. The program manifest does not validate temporal fidelity.
Keep point clouds/photos as references. Do NOT use reconstructed photo surfaces as the final asset.
First execute the scene layout, then model EVERY planned object through its required stages:
blockout -> modeling -> sculpt (organic objects needing fine shape) -> materials.
Use real bpy/bmesh mesh edits, curves, modifiers and sculpt_mesh strokes, not only image planes.
After each step inspect the fresh render, select relevant source photos and correct shape locally.
Scaffold all major objects before spending the entire budget on one object. Architecture needs
connections, thickness and bevels; sculpture needs silhouette, face/hands/clothing shape before detail.
Finally execute scene assembly and inspect check_scene_build and inspect_scene_program.
Executed script snapshots and their hashes are retained with the object/stage provenance.
Stage execution is not proof of quality.
If budget expires keep the latest checkpoint and list remaining objects/stages; never claim whole
scene completion from one finished component. Unseen backs and inferred shapes must be disclosed.'''


def read(ws):
    return json.loads(ws.path('work/scene-build.json').read_text())


def write(ws, data):
    p=ws.path('work/scene-build.json');temp=p.with_suffix('.tmp')
    temp.write_text(json.dumps(data,ensure_ascii=False,indent=2));temp.replace(p)


def plan(ws, objects, scene_objects):
    if ws.path('work/scene-build.json').exists():
        raise ValueError('Build already planned; use check_scene_build and continue saved stages')
    refs=json.loads(ws.path('evidence/feedback.json').read_text()).get('references',[])
    known={r['id'] for r in refs};ids=set();names=set();clean=[]
    if not isinstance(objects,list) or not 1<=len(objects)<=80:raise ValueError('Plan 1–80 objects covering the whole scene')
    for item in objects:
        aid=item.get('id','');parts=item.get('parts',[])
        if not re.fullmatch('[a-z][a-z0-9_]{0,47}',aid) or aid in ids or aid=='scene':raise ValueError('Unique object id required, excluding scene')
        if not parts or len(parts)>100 or any(not isinstance(p,str) or not p or len(p)>120 or p=='reference' or p.startswith('MeasuredSurface_') or p in names for p in parts) or len(set(parts))!=len(parts):raise ValueError('Declare unique Blender part names, separate from reference layers')
        if known and (not item.get('reference_ids') or not set(item['reference_ids'])<=known):raise ValueError('Use known reference IDs for each object')
        from spatial_harness.scene.white_model import enabled
        stages=['blockout','modeling']+(['sculpt'] if item.get('sculpt',False) else [])+([] if enabled(ws.root) else ['materials'])
        if not item.get('criteria'):raise ValueError('State concrete shape/detail criteria per object')
        from spatial_harness.scene.scene_program import design
        clean.append({'id':aid,'parts':parts,'reference_ids':item.get('reference_ids',[]),'criteria':str(item['criteria'])[:2000],'stages':stages,'completed':[], 'design':design(item)})
        ids.add(aid);names.update(parts)
    if len(scene_objects)>100 or len(set(scene_objects))!=len(scene_objects) or any(not isinstance(n,str) or not n or n in names or n=='reference' for n in scene_objects):raise ValueError('Scene camera/light/helper names must be unique and separate')
    data={'mode':'progressive_modeling','objects':clean,'scene_objects':scene_objects,'layout':False,'assembly':False,'steps':[], 'quality_verified':False}
    write(ws,data);return {'ok':True,**data}


def pending(data):
    todo=[]
    if not data['layout']:todo.append('scene:layout')
    for obj in data['objects']:
        todo += [obj['id']+':'+s for s in obj['stages'] if s not in obj['completed']]
    if not data['assembly']:todo.append('scene:assembly')
    return todo


class SceneBuild:
    def __init__(self, ws, session, visual=None):self.ws,self.session,self.visual=ws,session,visual

    def scope(self, data, asset_id, stage):
        if asset_id=='scene':
            if stage not in ('layout','assembly'):raise ValueError('Scene stages: layout or assembly')
            if stage=='assembly' and any(o['completed']!=o['stages'] for o in data['objects']):raise ValueError('Finish all object stages before final scene assembly')
            return data['scene_objects']+[n for o in data['objects'] for n in o['parts']]
        if not data['layout']:raise ValueError('Execute scene layout first')
        obj=next((o for o in data['objects'] if o['id']==asset_id),None)
        if obj is None or stage not in obj['stages']:raise ValueError('Unknown object/stage')
        if any(s not in obj['completed'] for s in obj['stages'][:obj['stages'].index(stage)]):raise ValueError('Complete earlier stages first')
        return obj['parts']

    async def execute_modeling_step(self, asset_id: str, stage: str, script: str, observations: str) -> dict:
        """Execute a real work/*.py Blender edit for scene layout/assembly or an object's blockout/modeling/sculpt/materials stage. Declare parts in plan first. Supply concrete reference observations and uncertainties. Returns checkpoint and fresh views; not quality approval. Repeating a stage invalidates later stages."""
        data=read(self.ws);allowed=self.scope(data,asset_id,stage)
        if not observations.strip():raise ValueError('Record observed targets and inferred details')
        if asset_id!='scene' and stage=='blockout':
            remaining=[o['id'] for o in data['objects'] if 'blockout' not in o['completed']]
        else:remaining=[]
        if stage not in ('layout','blockout') and asset_id!='scene' and any('blockout' not in o['completed'] for o in data['objects']):
            raise ValueError('Block out all planned objects before detail work')
        from spatial_harness.scene.white_model import enabled
        if enabled(self.ws.root) and self.ws.path('evidence/reference.ply').exists() and stage not in ('layout','blockout'):
            geometry=await self.session('geometry_workflow')
            if not geometry.get('verified'):
                return {'ok':False,'error':'Structure has not passed measured multi-view depth checks. Correct layout/blockout in source coordinates before detail or assembly. Do not repeat this request without a structural edit.', 'geometry':geometry}
        source_path=self.ws.path(script.lstrip('/'))
        if not source_path.is_relative_to(self.ws.root/'work') or source_path.suffix!='.py':
            raise ValueError('Use a work/*.py modeling script')
        executed_source=source_path.read_bytes()
        result=await self.session('execute',script=script,allowed_objects=allowed,preview_objects=allowed)
        if not result.get('ok'):return result
        changes=result.get('changes',{})
        if not any(changes.get(k) for k in ('added','changed','removed')):return {'ok':False,'error':'No scene change; stage not advanced'}
        if not result.get('preview'):return {'ok':False,'error':'No rendered evidence; stage not advanced'}
        folder=self.ws.path('work/build-stages/'+str(len(data['steps'])+1).zfill(3)+'-'+uuid.uuid4().hex[:8]);folder.mkdir(parents=True)
        for name in ('scene.blend','scene.glb','scene.png','scene-index.json'):
            if self.ws.path('work/'+name).exists():shutil.copy2(self.ws.path('work/'+name),folder/name)
        (folder/'executed-script.py').write_bytes(executed_source)
        index=json.loads(self.ws.path('work/scene-index.json').read_text())
        target_names=[o['name'] for o in index['objects'] if o['name'] in allowed and o['type']=='MESH']
        images=[result['preview']]
        if asset_id!='scene' and target_names:
            views=await self.session('inspect_component',objects=target_names)
            if views.get('ok'):images+=views.get('images',[])
        if self.visual:self.visual.pending_renders=images
        if asset_id=='scene':
            data[stage]=True
            if stage=='layout':
                data['assembly']=False
                for o in data['objects']:o['completed']=[]
        else:
            obj=next(o for o in data['objects'] if o['id']==asset_id)
            obj['completed']=obj['stages'][:obj['stages'].index(stage)+1];data['assembly']=False
        from spatial_harness.scene.scene_program import source_record, report
        source=source_record(self.ws,str((folder/'executed-script.py').relative_to(self.ws.root)))
        data['steps'].append({'object':asset_id,'stage':stage,'observations':observations[:4000],'checkpoint':str(folder.relative_to(self.ws.root)),'source':source,'changes':changes,'images':images})
        write(self.ws,data)
        report(self.ws)
        return {**result,'checkpoint':str(folder.relative_to(self.ws.root)),'remaining':pending(data),'quality_verified':False}

    async def execute_scene_blockout(self, script: str, observations: str) -> dict:
        """Create ALL planned component blockouts and helpers in ONE Blender script. Only before component detail work. Exact planned names required; saves complete scene checkpoint. Then refine components individually."""
        data=read(self.ws)
        if any(any(s!='blockout' for s in o['completed']) for o in data['objects']):
            raise ValueError('Bulk blockout cannot overwrite existing detail stages')
        if self.ws.path('work/grounded-contract.json').exists():
            raise ValueError('Bulk blockout must precede local contracts')
        result=await self.execute_modeling_step('scene','layout',script,observations)
        if not result.get('ok'):return result
        data=read(self.ws);idx=json.loads(self.ws.path('work/scene-index.json').read_text());names={o['name'] for o in idx['objects'] if o['type'] in ('MESH','CURVE','SURFACE')}
        missing=[]
        for o in data['objects']:
            absent=[n for n in o['parts'] if n not in names]
            if absent:missing+=absent
            else:o['completed']=['blockout']
        write(self.ws,data)
        from spatial_harness.scene.scene_program import report
        report(self.ws)
        return {**result,'ok':not missing,'missing_parts':missing,'remaining':pending(data)}

    async def check_scene_build(self) -> dict:
        """Report actual object coverage, unfinished stages and saved progress. Execution completeness is not visual fidelity or professional sculpt quality."""
        data=read(self.ws);await self.session('index');index=json.loads(self.ws.path('work/scene-index.json').read_text());names={o['name'] for o in index['objects']}
        missing=[p for o in data['objects'] for p in o['parts'] if p not in names]
        from spatial_harness.scene.scene_program import report
        program=report(self.ws)
        return {'ok':not pending(data) and not missing,'remaining':pending(data),'missing_parts':missing,'steps_executed':len(data['steps']),'quality_verified':False,'objects':data['objects'], 'program':program['manifest'], 'source_integrity_verified':program['source_integrity_verified']}
