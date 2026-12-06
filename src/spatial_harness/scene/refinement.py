"""Bounded component refinement with fixed scope and reviewable checkpoints."""
import json
import shutil

GUIDANCE = '''Outside a progressive scene-build workflow only: for requests to refine/detail an existing object, use begin_refinement with exact mesh names
(all parts of that object), and a concrete reference-based objective. Inspect the supplied front/rear
BEFORE views and select relevant photos. Improve silhouette/proportions first, then connections,
curvature/thickness/bevels, then material roughness/texture scale. Use curves, bmesh, subdivision,
modifiers and shader nodes where appropriate; extra polygons alone are not quality.
Use run_blender for each focused stage (maximum 3 executions per refinement). It enforces scope,
archives each stage and sends new component renders on the next call. New part names must be
explicitly declared in allowed_objects. Do not replace the room or reset the scene. Record observed
versus inferred details in work/refinement-notes.md. Compare before/after and preserve other objects.
If no visible improvement or evidence is insufficient, stop and report the limitation. Never equate
successful execution, smooth shading or increased polygon count with fidelity.'''

class Refinement:
    def __init__(self, ws, session, visual=None):
        self.ws, self.session, self.visual = ws, session, visual
        self.targets = []
        self.round = 0

    async def inspect(self):
        result = await self.session('inspect_component', objects=self.targets)
        if not result.get('ok'):
            raise ValueError(result.get('error', 'Component rendering failed'))
        if self.visual:
            self.visual.pending_renders = result['images']
        return result

    def archive(self, label):
        folder = self.ws.path('work/refinement/'+label)
        folder.mkdir(parents=True, exist_ok=False)
        for name in ['scene.blend','scene.glb','scene.png','scene-index.json','component-front.png','component-rear.png']:
            path = self.ws.path('work/'+name)
            if path.exists(): shutil.copy2(path, folder/name)
        return str(folder.relative_to(self.ws.root))

    async def begin_refinement(self, objects: list[str], objective: str) -> dict:
        """Start ONE scoped refinement of an existing component, including all its mesh parts. Produces fixed front/rear BEFORE views and checkpoint. Up to 3 run_blender stages; no scene reset."""
        if self.targets: raise ValueError('Refinement already started; continue existing scope')
        await self.session('index')
        index = json.loads(self.ws.path('work/scene-index.json').read_text())
        available = {o['name']:o for o in index['objects']}
        names = list(dict.fromkeys(objects))
        if not names or len(names)>60 or any(n not in available or available[n].get('type')!='MESH' for n in names):
            raise ValueError('Select 1–60 existing mesh names from scene_index')
        self.targets = names
        try:
            result = await self.inspect()
            checkpoint = self.archive('00-before')
        except Exception:
            self.targets = []
            raise
        self.ws.path('work/refinement/plan.json').write_text(json.dumps({'objects':names,'objective':objective,'max_stages':3},ensure_ascii=False))
        return {**result,'checkpoint':checkpoint,'objects':names,'max_stages':3}

    def allowed(self, proposed):
        if self.round>=3: raise ValueError('Three refinement stages completed; stop and report results')
        existing={o['name'] for o in json.loads(self.ws.path('work/scene-index.json').read_text())['objects']}
        added=list(dict.fromkeys(proposed or []))
        if any(n in existing and n not in self.targets for n in added):
            raise ValueError('Cannot expand refinement scope to unrelated existing objects')
        return list(dict.fromkeys(self.targets+added))

    async def after(self, result, allowed):
        if not result.get('ok'): return result
        self.round += 1
        index=json.loads(self.ws.path('work/scene-index.json').read_text())
        self.targets=[o['name'] for o in index['objects'] if o['name'] in allowed and o.get('type')=='MESH']
        views = await self.inspect()
        checkpoint = self.archive(f'{self.round:02d}-stage')
        return {**result,'component_views':views['images'],'checkpoint':checkpoint,'remaining_stages':3-self.round}
