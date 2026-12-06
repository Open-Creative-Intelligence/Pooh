"""Executed by Blender, not the host Python. Local trusted code only."""
import bpy
import ast
import hashlib
import json
import math
import os
import re
from pathlib import Path
import time
import shutil
import traceback
import uuid
import sys
package_root = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(package_root.parent), str(package_root), str(package_root / '_compat')]
from mathutils import Vector

ROOT = Path(os.environ["SPATIAL_WORKSPACE"])
IPC = ROOT / "logs/blender-session"
WORK = ROOT / "work"


def atomic(path, value):
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(value, ensure_ascii=False))
    tmp.replace(path)


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()


def parent_chain(obj):
    parents = []
    parent = obj.parent
    while parent is not None:
        parents.append(parent)
        parent = parent.parent
    return tuple(parents)


def modifier_state(mod):
    result={'name':mod.name,'type':mod.type}
    for prop in mod.bl_rna.properties:
        if prop.identifier=='rna_type':continue
        try:
            value=getattr(mod,prop.identifier)
            if isinstance(value,(str,int,float,bool)):result[prop.identifier]=value
            elif prop.is_array:result[prop.identifier]=list(value)
            elif isinstance(value,bpy.types.ID):result[prop.identifier]=value.name
        except (TypeError,AttributeError):pass
    return result


def animation_state(owner):
    data=getattr(owner,'animation_data',None)
    action=data.action if data else None
    return [(c.data_path,c.array_index,[(list(k.co),k.interpolation) for k in c.keyframe_points]) for c in action.fcurves] if action else []


def index():
    objects = []
    for obj in bpy.context.scene.objects:
        if "spatial_id" not in obj:
            obj["spatial_id"] = uuid.uuid4().hex
        bounds = [obj.matrix_world @ Vector(v) for v in obj.bound_box]
        materials = []
        for slot in obj.material_slots:
            m = slot.material
            if not m:
                continue
            nodes = []
            if m.use_nodes:
                for node in m.node_tree.nodes:
                    inputs = {}
                    for socket in node.inputs:
                        if hasattr(socket, "default_value"):
                            value = socket.default_value
                            try:
                                inputs[socket.name] = list(value)
                            except TypeError:
                                inputs[socket.name] = value if isinstance(value, (str, int, float, bool, type(None))) else str(value)
                    nodes.append({"name": node.name, "type": node.type, "inputs": inputs,
                                  "image": getattr(getattr(node, "image", None), "filepath", None)})
            materials.append({"name": m.name, "color": list(m.diffuse_color), "nodes": nodes, "links": [(l.from_node.name,l.from_socket.name,l.to_node.name,l.to_socket.name) for l in m.node_tree.links] if m.use_nodes else []})
        geo_hash = None
        if obj.type == "MESH":
            geo_hash = digest({"vertices": [list(v.co) for v in obj.data.vertices],
                               "faces": [list(p.vertices) for p in obj.data.polygons],
                               "uv": [[list(v.uv) for v in layer.data] for layer in obj.data.uv_layers],
                               "material_indices": [p.material_index for p in obj.data.polygons]})
        row = {"id": obj["spatial_id"], "name": obj.name, "type": obj.type,
               "parent": obj.parent.name if obj.parent else None,
               "location": list(obj.matrix_world.translation), "dimensions": list(obj.dimensions),
               "bounds": {"min": [min(v[i] for v in bounds) for i in range(3)],
                          "max": [max(v[i] for v in bounds) for i in range(3)]},
               "matrix": [list(r) for r in obj.matrix_world],
               "materials": [m["name"] for m in materials],
               "vertices": len(obj.data.vertices) if obj.type == "MESH" else 0,
               "hidden": [obj.hide_render, obj.hide_viewport],
               "asset_id": obj.get("asset_id"), "asset_role": obj.get("asset_role"),
               "source_reference": obj.get("source_reference"),
               "modifiers": [modifier_state(m) for m in obj.modifiers],
               "geometry_hash": geo_hash, "material_hash": digest(materials)}
        if obj.type == "LIGHT":
            row["light"] = {"type": obj.data.type, "energy": obj.data.energy,
                            "color": list(obj.data.color), "shadow": obj.data.use_shadow}
        elif obj.type == "CAMERA":
            row["camera"] = {"type": obj.data.type, "lens": obj.data.lens,
                             "ortho_scale": obj.data.ortho_scale,
                             "clip_start": obj.data.clip_start, "clip_end": obj.data.clip_end}
        if obj.get('pooh_actor') and 'pooh_settle_samples' in obj:
            row['settle_hash'] = digest(obj['pooh_settle_samples'])
        row['animation_hash']=digest(animation_state(obj))
        if obj.type=='MESH' and obj.data.shape_keys:
            row['shape_animation_hash']=digest({'keys':[(k.name,[list(v.co) for v in k.data]) for k in obj.data.shape_keys.key_blocks],
                                                'curves':animation_state(obj.data.shape_keys)})
        if obj.type=='ARMATURE':
            row['rig_hash']=digest([(b.name,b.parent.name if b.parent else None,list(b.head_local),list(b.tail_local)) for b in obj.data.bones])
        row["fingerprint"] = digest(row)
        objects.append(row)
    data = {"coordinate_system": "Blender world Z-up; glTF point (x,y,z) becomes (x,-z,y)",
            "units": bpy.context.scene.unit_settings.system, "object_count": len(objects),
            "objects": objects,
            "limitations": ["Semantic classes and source-image correspondences are not inferred.",
                           "Change hashes cover base mesh, transforms, material inputs and visibility; not all Blender state."]}
    atomic(WORK / "scene-index.json", data)
    return data


def diff(before, after):
    a = {o["id"]: o for o in before["objects"]}
    b = {o["id"]: o for o in after["objects"]}
    return {"added": [b[k]["name"] for k in b.keys()-a.keys()],
            "removed": [a[k]["name"] for k in a.keys()-b.keys()],
            "changed": [b[k]["name"] for k in a.keys() & b.keys()
                        if a[k]["fingerprint"] != b[k]["fingerprint"]]}


def settle_video_actors(allowed, contract):
    """Every video scene export uses the final evaluated set, including edits after follow."""
    scene = bpy.context.scene
    actors = [o for o in scene.objects if o.get('pooh_actor')]
    camera = next((o for o in scene.objects if o.type=='CAMERA' and o.get('pooh_source')=='video'),None)
    if not actors or (not camera and not any((ROOT/'evidence/videos').glob('*'))):
        return {}
    scripts = ROOT/'evidence/pooh-skill/scripts'
    if not (scripts/'previs_settle.py').is_file():
        from paths import skill_root
        scripts = skill_root()/'scripts'
    sys.path.insert(0,str(scripts))
    try:
        import previs_person
        from previs_settle import actor_parts
        result = {}
        for actor in actors:
            if (allowed and actor.name not in allowed) or (contract and actor.name not in contract['editable_objects']):
                continue
            track = (actor.get('pooh_pose_track') or actor.get('pooh_settle_track') or actor.get('source_track')
                     or actor.get('asset_id') or actor.name.removesuffix('__carrier'))
            result[actor.name] = previs_person.settle(actor_parts(actor),track,camera,workspace=ROOT)
        return result
    finally:
        sys.path.remove(str(scripts))


def preview(names, output="scene.png", direction=(.6, -1, .55), isolate=False):
    scene = bpy.context.scene
    targets = [o for o in scene.objects if o.type == "MESH" and not o.hide_render
               and (not names or o.name in names)]
    if not targets:
        return None
    points = [o.matrix_world @ Vector(v) for o in targets for v in o.bound_box]
    low = Vector([min(p[i] for p in points) for i in range(3)])
    high = Vector([max(p[i] for p in points) for i in range(3)])
    center, span = (low+high)*.5, max((high-low).length, .1)
    camdata = bpy.data.cameras.new("_harness_preview")
    camera = bpy.data.objects.new("_harness_preview", camdata)
    scene.collection.objects.link(camera)
    camera.location = center + Vector(direction).normalized()*span*2.0
    camera.rotation_euler = (center-camera.location).to_track_quat("-Z", "Y").to_euler()
    # Frame the projected bounds, rather than leaving a small object at twice
    # the scene diagonal. The preview camera never changes scene geometry.
    basis = camera.rotation_euler.to_matrix()
    right, up = basis.col[0], basis.col[1]
    width = max(p.dot(right) for p in points)-min(p.dot(right) for p in points)
    height = max(p.dot(up) for p in points)-min(p.dot(up) for p in points)
    camdata.type = 'ORTHO'
    camdata.ortho_scale = max(width, height*640/480, .1)*1.15
    camdata.clip_end = max(1000, span*10)
    old = (scene.camera, scene.render.engine, scene.render.resolution_x, scene.render.resolution_y,
           scene.render.resolution_percentage, scene.render.filepath, scene.render.image_settings.file_format)
    hidden = [(o, o.hide_render) for o in scene.objects if isolate and o.type == "MESH" and o.name not in names]
    for obj, _ in hidden:
        obj.hide_render = True
    # Fresh reconstructions may contain no lights. Use temporary studio
    # illumination for inspection and restore the original scene afterwards.
    old_world = scene.world
    studio_world = bpy.data.worlds.new('_harness_preview_world')
    studio_world.use_nodes = True
    background = studio_world.node_tree.nodes.get('Background')
    background.inputs['Color'].default_value = (.18, .18, .18, 1)
    background.inputs['Strength'].default_value = .65
    light_data = bpy.data.lights.new('_harness_preview_light', 'SUN')
    light_data.energy = 2.5
    light_data.angle = .35
    light = bpy.data.objects.new('_harness_preview_light', light_data)
    scene.collection.objects.link(light)
    light.rotation_euler = camera.rotation_euler
    try:
        scene.world = studio_world
        scene.camera = camera
        scene.render.engine = "CYCLES"
        old_device = scene.cycles.device
        scene.cycles.device = "CPU"
        samples = scene.cycles.samples
        scene.cycles.samples = 8
        scene.render.resolution_x = 640
        scene.render.resolution_y = 480
        scene.render.resolution_percentage = 100
        scene.render.image_settings.file_format = "PNG"
        scene.render.filepath = str(WORK / output)
        bpy.ops.render.render(write_still=True)
        return "work/" + output
    finally:
        scene.world = old_world
        bpy.data.objects.remove(light, do_unlink=True)
        bpy.data.lights.remove(light_data)
        bpy.data.worlds.remove(studio_world)
        for obj, value in hidden:
            obj.hide_render = value
        scene.cycles.samples = samples
        scene.cycles.device = old_device
        (scene.camera, scene.render.engine, scene.render.resolution_x, scene.render.resolution_y,
         scene.render.resolution_percentage, scene.render.filepath, scene.render.image_settings.file_format) = old
        bpy.data.objects.remove(camera, do_unlink=True)
        bpy.data.cameras.remove(camdata)


def import_reference():
    """Import the reference cloud in the frame the web viewer shows it in.

    The viewer draws raw PLY coordinates as glTF world (Y up), so Blender needs (x, -z, y); importing them raw left
    the exported model 90 degrees off the cloud. Projects with calibrated views keep the raw frame, because
    geometry_blender.py registers those cameras and depths in raw PLY coordinates.
    """
    path = str(ROOT / "evidence/reference.ply")
    raw = (ROOT / "evidence/sparse/0/cameras.txt").exists()
    before = set(bpy.data.objects)
    if bpy.app.version >= (4, 0, 0):
        bpy.ops.wm.ply_import(filepath=path)
    else:
        bpy.ops.import_mesh.ply(filepath=path)
    if not raw:
        # Turn the vertices, not the object: scripts that read mesh coordinates then see world positions.
        from mathutils import Matrix
        for obj in set(bpy.data.objects) - before:
            obj.data.transform(Matrix(((1, 0, 0, 0), (0, 0, -1, 0), (0, 1, 0, 0), (0, 0, 0, 1))))
            obj.data.update()



def load_scene():
    if (WORK / "scene.blend").exists():
        bpy.ops.wm.open_mainfile(filepath=str(WORK / "scene.blend"), load_ui=False)
    else:
        bpy.ops.object.select_all(action="SELECT")
        bpy.ops.object.delete(use_global=False)
        if (WORK / "scene.glb").exists():
            bpy.ops.import_scene.gltf(filepath=str(WORK / "scene.glb"))
        elif (ROOT / "evidence/reference.ply").exists():
            import_reference()
    from spatial_harness.scene.white_model import apply as apply_white
    apply_white(ROOT)
    index()


def socket_value(socket):
    value=socket.default_value
    if isinstance(value,(str,int,float,bool)):return value
    try:return list(value)
    except TypeError:return str(value)


def global_state():
    scene=bpy.context.scene
    world=scene.world
    return {'camera':scene.camera.name if scene.camera else None,
            'render':{k:getattr(scene.render,k) for k in ('engine','resolution_x','resolution_y','resolution_percentage','pixel_aspect_x','pixel_aspect_y','film_transparent')},
            'view':{k:getattr(scene.view_settings,k) for k in ('view_transform','look','exposure','gamma')},
            'world':world.name if world else None,'world_color':list(world.color) if world else None,'world_links':[(l.from_node.name,l.from_socket.name,l.to_node.name,l.to_socket.name) for l in world.node_tree.links] if world and world.use_nodes else [],
            'world_nodes':[(n.name,n.type,[(v.name,socket_value(v)) for v in n.inputs if hasattr(v,'default_value')]) for n in world.node_tree.nodes] if world and world.use_nodes else []}

def grounded_state():
    data=index();data['global_state']=global_state();return data

def grounded_log(record):
    path=ROOT/'logs/grounded-edits.jsonl';path.parent.mkdir(parents=True,exist_ok=True)
    with path.open('a') as f:f.write(json.dumps(record)+'\n')


def sculpt_final():
    """Measure each sculpted object's real change since its first native stroke in this job.

    scripts/sculpt_strokes.py saves the object's mesh before its first stroke in work/sculpt-baseline/. Later
    scripted edits (e.g. blending a stroke back toward the original) count here, so the workbench's sculpt check
    sees the final mesh, not what a stroke reported.
    """
    folder = WORK / "sculpt-baseline"
    if not folder.is_dir():
        return
    report = {}
    depsgraph = bpy.context.evaluated_depsgraph_get()
    for path in sorted(folder.glob("*.json")):
        try:
            data = json.loads(path.read_text())
        except ValueError:
            continue
        obj = bpy.data.objects.get(data.get("object", ""))
        if obj is None or obj.type != "MESH":
            report[data.get("object", path.stem)] = {"missing": True}
            continue
        evaluated = obj.evaluated_get(depsgraph)
        mesh = evaluated.to_mesh()
        try:
            co = data.get("co") or []
            world = obj.matrix_world.to_3x3()
            if len(co) != 3 * len(mesh.vertices):
                report[obj.name] = {"size": max(obj.dimensions), "topology_changed": True}
                continue
            total = max(((world @ (v.co - Vector(co[3 * i:3 * i + 3]))).length for i, v in enumerate(mesh.vertices)), default=0.0)
            report[obj.name] = {"size": max(obj.dimensions), "total_max_displacement": total}
        finally:
            evaluated.to_mesh_clear()
    atomic(WORK / "sculpt-final.json", report)


def execute(request):
    action = request.get("action", "index")
    if action=='feedback_render_pair':
        import spatial_harness.blender.feedback_pair_blender as feedback_pair_blender
        return feedback_pair_blender.render(ROOT,request['frame_index'])
    if action=='track_constraints_validate':
        import spatial_harness.blender.track_constraints_blender as track_constraints_blender
        return track_constraints_blender.validate(ROOT)
    if action=='motion_contacts':
        import spatial_harness.blender.motion_contacts_blender as motion_contacts_blender
        return motion_contacts_blender.check(ROOT,request.get('contacts',[]),request.get('static_names',[]))
    if action=='temporal_begin':
        contract=WORK/'grounded-contract.json';folder=WORK/'motion';folder.mkdir(exist_ok=True)
        validation=None
        if contract.exists():
            import spatial_harness.blender.grounded_blender as grounded_blender
            validation=grounded_blender.report(ROOT,grounded_state())
            if (not validation['all_pass'] or validation['unknown_count']) and not request.get('candidate_only',False):raise ValueError('Static contract must fully pass before animation; candidate_only permits an unaccepted diagnostic candidate')
            tag=validation['contract_signature'][:16]
            shutil.copy2(contract,folder/('static-contract-'+tag+'.json'))
            atomic(folder/('static-validation-'+tag+'.json'),validation)
            contract.unlink()
        return {'ok':True,'static_validation':validation,'motion_verified':False,'note':'Static constraint record preserved; validate every animated frame separately'}
    if action=='animation_stability':
        from spatial_harness.blender.animation_stability_blender import inspect
        scene=bpy.context.scene
        manifest=ROOT/'evidence/reconstruction/manifest.json'
        origin=json.loads(manifest.read_text())['frames'][0]['time_seconds'] if manifest.exists() else 0.
        names=request.get('object_names')
        if names is None:
            names=[o.name for o in scene.objects if o.type!='CAMERA' and (
                o.animation_data and o.animation_data.action or o.type=='ARMATURE' or
                o.type=='MESH' and o.data.shape_keys and o.data.shape_keys.animation_data)]
        report=inspect(names,scene.frame_start,scene.frame_end,
            scene.render.fps/scene.render.fps_base,origin)
        atomic(WORK/'animation-stability.json',report)
        return {'ok':True,**report,'report':'work/animation-stability.json'}
    if action=='temporal_validate':
        import spatial_harness.blender.temporal_blender as temporal_blender
        path=(ROOT/request['plan']).resolve()
        if not path.is_relative_to(WORK/'motion') or not path.name.endswith('-plan.json'):raise ValueError('Expected saved motion plan')
        plan=json.loads(path.read_text());report=temporal_blender.validate(ROOT,plan)
        old=bpy.context.scene.frame_current;previews=[]
        try:
            for j,t in enumerate(sorted(set([report['frames'][0]['time_seconds'],report['frames'][len(report['frames'])//2]['time_seconds'],report['frames'][-1]['time_seconds']])) if request.get('render_previews',True) else []):
                manifest=json.loads((ROOT/'evidence/reconstruction/manifest.json').read_text())
                frame=temporal_blender.keytime(t,manifest['frames'][0]['time_seconds'],plan['fps'])
                bpy.context.scene.frame_set(int(frame),subframe=frame%1)
                previews.append(preview(plan['parts'],output=f"motion-{plan['root_name']}-{j}.png",isolate=True))
        finally:bpy.context.scene.frame_set(old)
        return {'ok':True,**report,'previews':[p for p in previews if p]}
    if action=='measure':
        import contextlib,io
        from spatial_harness.agent.execution_policy import validate_script
        script=(ROOT/request['script']).resolve()
        if not script.is_relative_to(WORK) or script.suffix!='.py':raise ValueError('Use work/*.py')
        code=script.read_text();validate_script(code,str(script))
        snapshot=IPC/'measurement-checkpoint.blend';bpy.ops.wm.save_as_mainfile(filepath=str(snapshot),copy=True)
        saved={}
        for name in ('scene.blend','scene.glb','scene.png','last-execution.json'):
            path=WORK/name;saved[name]=path.exists()
            if path.exists():shutil.copy2(path,IPC/('measure-'+name))
        output=io.StringIO()
        add_parents = not hasattr(bpy.types.Object, 'parent_recursive')
        try:
            if add_parents:
                bpy.types.Object.parent_recursive = property(parent_chain)
            with contextlib.redirect_stdout(output):
                exec(compile(code,str(script),'exec'),{'__name__':'__main__','__file__':str(script),'bpy':bpy})
            return {'ok':True,'measurement_output':output.getvalue()[-12000:],'note':'Temporary scene mutations discarded; measurement is not an accepted edit'}
        finally:
            if add_parents and hasattr(bpy.types.Object, 'parent_recursive'):
                del bpy.types.Object.parent_recursive
            bpy.ops.wm.open_mainfile(filepath=str(snapshot),load_ui=False)
            for name,existed in saved.items():
                if existed:shutil.copy2(IPC/('measure-'+name),WORK/name)
                else:(WORK/name).unlink(missing_ok=True)
            index()

    if action=='render_preview':
        names=request.get('objects',[])
        if not isinstance(names,list) or any(not isinstance(n,str) or n not in bpy.data.objects for n in names):
            raise ValueError('Use existing exact object names')
        image=preview(names,output='inspection.png',isolate=bool(names))
        return {'ok':bool(image),'preview':image,'changes':{},'note':'View only; no geometry changed or fidelity claimed'}
    if action=='measure_cloud_structure':
        from spatial_harness.blender.geometry_blender import cloud_points
        from spatial_harness.scene.cloud_structure import measure
        report=measure(cloud_points(ROOT))
        (WORK/'cloud-structure.json').write_text(json.dumps(report,indent=2))
        return {'ok':True,**report}
    if action=='geometry_workflow':
        import spatial_harness.blender.geometry_blender as geometry_blender
        return geometry_blender.workflow_check(ROOT)
    if action.startswith('grounded_'):
        import spatial_harness.blender.grounded_blender as grounded
        from spatial_harness.scene.grounded_checks import validate_requirements, signature
        if action=='grounded_initialization':return grounded.initialization(ROOT)
        if action=='grounded_begin':
            names=request['editable_objects'];requirements=validate_requirements(request['requirements'])
            if not isinstance(names,list) or not 1<=len(names)<=100 or any(not isinstance(n,str) or not n for n in names):raise ValueError('Declare 1–100 exact editable names')
            contract={'editable_objects':sorted(set(names)),'requirements':requirements,'require_improvement':bool(request.get('require_improvement',True))}
            cid=signature(contract)
            ledger_path=ROOT/'logs/grounded-budget.json';ledger=json.loads(ledger_path.read_text()) if ledger_path.exists() else {}
            budget=ledger.get(cid,{'attempts':0,'rejections':0})
            if budget['attempts']>=8 or budget['rejections']>=2:raise ValueError('This contract exhausted its edit budget; report the limitation')
            atomic(WORK/'grounded-contract.json',contract)
            result=grounded.report(ROOT,grounded_state())
            return {'ok':True,'contract_id':cid,'baseline':result,'remaining_attempts':8-budget['attempts'],'remaining_rejections':2-budget['rejections']}
        if action=='grounded_validate':return {'ok':True,**grounded.report(ROOT,grounded_state())}
        raise ValueError('Unknown grounded operation')
    if action in ("geometry_check", "reconstruct_surface", "compare_reference"):
        import spatial_harness.blender.geometry_blender as geometry
        if action == "geometry_check":
            return geometry.workflow_check(ROOT) if (ROOT/"evidence/reconstruction/manifest.json").is_file() else geometry.check(ROOT)
        if action == "compare_reference":
            return geometry.compare(ROOT, request["reference_id"])
        # Route mutations through the same checkpoint/rollback/export as coding edits.
        params = {"ids": request["reference_ids"], "stride": request.get("stride", 8), "bbox": request.get("bbox")}
        script = WORK / "_measured_reconstruction.py"
        script.write_text("import geometry_blender\nfrom pathlib import Path\ngeometry_blender.reconstruct(Path(" + repr(str(ROOT)) + "), **" + repr(params) + ")\n")
        result = execute({**request, "action":"execute", "script":"work/_measured_reconstruction.py"})
        if result.get("ok"):
            result["reconstruction"] = json.loads((WORK / "reconstruction.json").read_text())
            atomic(WORK / "last-execution.json", result)
        return result
    if action == "asset_report":
        import spatial_harness.blender.hybrid_assets as hybrid_assets
        return hybrid_assets.audit(ROOT)
    if action in ("build_scene_asset", "register_asset_parts", "edit_scene_asset", "verify_scene_assets"):
        import spatial_harness.blender.hybrid_assets as hybrid_assets
        method = {"build_scene_asset":"build", "register_asset_parts":"register", "edit_scene_asset":"edit", "verify_scene_assets":"audit"}[action]
        params = request.get("params", {})
        script = WORK / "_hybrid_operation.py"
        script.write_text("import hybrid_assets\nfrom pathlib import Path\n_hybrid_result = hybrid_assets." + method + "(Path(" + repr(str(ROOT)) + "), **" + repr(params) + ")\n")
        result = execute({**request, "action":"execute", "script":"work/_hybrid_operation.py"})
        if result.get('ok'):
            result['assets'] = hybrid_assets.audit(ROOT)
            atomic(WORK / "last-execution.json", result)
        return result
    if action == "index":
        data = index()
        query = re.sub(r"[^a-z0-9]", "", request.get("query", "").lower())
        return {"ok": True, "runtime": {"blender_version": bpy.app.version_string, "available_modules": ["bpy", "bmesh", "mathutils", "numpy", "Python standard library"], "unavailable_modules": ["sklearn", "scipy", "open3d"], "instruction": "Do not install dependencies. Use numpy or Blender mesh operations; report unsupported algorithms."}, "object_count": data["object_count"],
                "objects": [{k:v for k,v in o.items() if k not in ("matrix", "geometry_hash", "material_hash", "fingerprint")}
                            for o in data["objects"] if query in re.sub(r"[^a-z0-9]", "", o["name"].lower())][:100],
                "index": "work/scene-index.json", "coordinate_system": data["coordinate_system"]}
    if action == "inspect_component":
        names = request.get("objects", [])
        if not names or any(name not in bpy.data.objects or bpy.data.objects[name].type != "MESH" for name in names):
            raise ValueError("Choose existing mesh objects by exact name")
        images = []
        for label, direction in [("front", (.6, -1, .55)), ("rear", (-.6, 1, .55))]:
            images.append(preview(names, "component-"+label+".png", direction, True))
        return {"ok": True, "images": images, "note": "Isolated component views; surrounding occlusion hidden for inspection, not evidence of scene fit."}
    if action == "reload":
        load_scene()
        return {"ok": True}
    material_edit = action == 'reference_materials'
    if action != "execute" and not material_edit:
        raise ValueError("Unsupported operation")
    if not material_edit:
        script_name = request["script"]
        # Deep Agents filesystem uses /work as a virtual task-root path.
        if script_name.startswith("/work/"):
            script_name = script_name[1:]
        script = (ROOT / script_name).resolve()
        if not script.is_relative_to(WORK) or script.suffix != ".py":
            raise ValueError("Script must be inside work/")
        source_code = script.read_text()
        # Direct renders can initialize Cocoa/OpenGL in the headless macOS process
        # and abort Blender before Python can report an error. The harness owns previews.
        from spatial_harness.agent.execution_policy import validate_script
        validate_script(source_code,str(script))
        (IPC / ("script-" + request["id"] + ".py")).write_text(source_code)
    before = index()
    scene_globals_before = global_state()
    contract_path=WORK/'grounded-contract.json'
    contract=json.loads(contract_path.read_text()) if not material_edit and contract_path.exists() else None
    baseline=None
    if contract:
        import spatial_harness.blender.grounded_blender as grounded
        from spatial_harness.scene.grounded_checks import decision, signature
        cid=signature(contract);ledger_path=ROOT/'logs/grounded-budget.json'
        ledger=json.loads(ledger_path.read_text()) if ledger_path.exists() else {}
        budget=ledger.setdefault(cid,{'attempts':0,'rejections':0})
        if budget['attempts']>=8 or budget['rejections']>=2:raise ValueError('Grounded edit budget exhausted: stop and report remaining failures')
        baseline=grounded.measure(contract['requirements']);global_before=global_state()
        budget['attempts']+=1;atomic(ledger_path,ledger)
    checkpoint = IPC / "checkpoint.blend"
    bpy.ops.wm.save_as_mainfile(filepath=str(checkpoint), copy=True)
    backups = {}
    from spatial_harness.blender import reference_materials
    for name in ("scene.blend", "scene.glb", "scene.png", "asset-manifest.json", "reconstruction.json", "source-cameras.json", reference_materials.REPORT):
        source = WORK / name
        backups[name] = source.exists()
        if source.exists():
            shutil.copy2(source, IPC / ("before-" + name))
    try:
        if not material_edit:
            exec(compile(source_code, str(script), "exec"),
                 {"__name__": "__main__", "__file__": str(script), "bpy": bpy})
        from spatial_harness.scene.white_model import apply as apply_white
        apply_white(ROOT)
        bpy.context.view_layer.update()
        allowed = request.get("allowed_objects", [])
        brief_path = ROOT / 'evidence' / 'brief.json'
        palette = json.loads(brief_path.read_text()).get('reference_materials') if brief_path.is_file() else None
        override = request.get('override') if material_edit else None
        if palette or override:
            scope = set(allowed) if allowed else None
            edit_path = WORK / 'edit-context.json'
            if not material_edit and edit_path.is_file():
                context = json.loads(edit_path.read_text())
                if context.get('scope') == 'selected':
                    editable = set(context.get('editable_objects', []))
                    scope = editable if scope is None else scope & editable
            reference_materials.apply(ROOT, palette, allowed=scope, override=override)
        if not material_edit:
            sculpt_final()
        after = index()
        changes = diff(before, after)
        settled = {}
        if not material_edit and (any(changes.values()) or global_state()!=scene_globals_before):
            settled = settle_video_actors(allowed, contract)
            if settled:
                after = index()
                changes = diff(before, after)
        if contract:
            touched=set(sum(changes.values(),[]))
            if touched-set(contract['editable_objects']):raise ValueError('Grounded contract protected objects changed: '+str(sorted(touched-set(contract['editable_objects']))))
            if global_state()!=global_before:raise ValueError('Grounded contract protected global camera/render/world settings changed')
            if not touched:raise ValueError('Empty grounded edit')
            measured=grounded.measure(contract['requirements'])
            accepted,reason=decision(baseline,measured,contract['require_improvement'])
            candidate={'contract_id':cid,'before':baseline,'candidate':measured,'accepted':accepted,'reason':reason}
            atomic(WORK/'grounded-candidate.json',candidate)
            if not accepted:raise ValueError('Grounded validation rejected edit: '+reason)
        unexpected = sorted(set(sum(changes.values(), []))-set(allowed)) if allowed else []
        if unexpected:
            raise ValueError("Changes outside allowed objects: " + ", ".join(unexpected))
        if any(not math.isfinite(v) for o in after["objects"] for v in o["dimensions"]+o["location"]):
            raise ValueError("Non-finite scene transform")
        if not any(changes.values()) and global_state()==scene_globals_before:
            return {'ok':True,'changes':changes,'preview':None,'index':'work/scene-index.json',
                    'no_scene_change':True,'note':'No scene change: skipped render and asset export. Diagnostic files remain available. Use render_scene_preview for a view-only request.'}
        image = preview(request.get("preview_objects", [])) if request.get("render", True) else None
        bpy.ops.wm.save_as_mainfile(filepath=str(WORK / "scene.blend"))
        # Point, spot and sun lights travel with the scene in Blender's own values (W, W/m²); the web viewer converts them.
        bpy.context.scene["pooh_light_units"] = "blender_raw"
        # The world light and the view transform travel too, so the web view can light and tone the scene as Blender does.
        def world_light(w):
            if w is None: return [0.0, 0.0, 0.0]
            if not w.use_nodes: return [float(v) for v in w.color[:3]]
            bg = next((n for n in w.node_tree.nodes if n.type == "BACKGROUND" and n.outputs[0].is_linked), None)
            if bg is None or bg.inputs[0].is_linked or bg.inputs[1].is_linked: return [0.05, 0.05, 0.05]  # textured sky: a neutral guess
            k = float(bg.inputs[1].default_value); return [float(v) * k for v in bg.inputs[0].default_value[:3]]
        bpy.context.scene["pooh_world"] = world_light(bpy.context.scene.world)
        bpy.context.scene["pooh_view"] = bpy.context.scene.view_settings.view_transform
        bpy.context.scene["pooh_exposure"] = float(bpy.context.scene.view_settings.exposure)
        bpy.ops.export_scene.gltf(filepath=str(WORK / "scene.glb"), export_format="GLB",
                                 export_extras=True, export_lights=True, export_import_convert_lighting_mode="RAW", use_renderable=bool(bpy.context.scene.get("spatial_asset_only", False)),
                                 use_visible=bool(bpy.context.scene.get("spatial_asset_only", False)))
        from spatial_harness.previs.glb_animation_time import align_seconds, exporter_time_factor
        factor=exporter_time_factor(bpy.context.scene)
        if factor is not None:
            align_seconds(WORK / 'scene.glb',factor)
        import spatial_harness.blender.source_cameras as source_cameras
        source_cameras.write(WORK)
        if contract:
            validation=grounded.report(ROOT,grounded_state())
            grounded_log({**candidate,'scene_signature':validation['scene_signature'],'attempt':budget['attempts']})
        return {"ok": True, "grounded_validation": validation if contract else None, "changes": changes, "preview": image, "index": "work/scene-index.json",
                **({"settle": settled, "next_check": "Call check_actor_environment now and report before_count and after_count."} if settled else {}),
                "visual_fidelity_verified": False, "geometry_verified": False,
                "checks": {"finite_transforms": True, "allowed_object_check": bool(allowed)},
                "note": "Preview camera is automatically fitted, not registered to the source photograph."}
    except Exception as error:
        if contract:
            budget['rejections']+=1;atomic(ledger_path,ledger)
            grounded_log({'contract_id':cid,'accepted':False,'reason':str(error),'attempt':budget['attempts']})
        bpy.ops.wm.open_mainfile(filepath=str(checkpoint), load_ui=False)
        for name, existed in backups.items():
            if existed:
                shutil.copy2(IPC / ("before-" + name), WORK / name)
            else:
                (WORK / name).unlink(missing_ok=True)
        index()
        if contract:grounded.report(ROOT,grounded_state())
        raise


load_scene()
atomic(IPC / "ready.json", {"pid": os.getpid()})
last = time.monotonic()
while time.monotonic()-last < 180:
    for path in sorted(IPC.glob("request-*.json")):
        request = json.loads(path.read_text())
        path.unlink()
        started = time.monotonic()
        try:
            result = execute(request)
        except Exception:
            result = {"ok": False, "error": traceback.format_exc()[-6000:], "rolled_back": True}
        result.update(pid=os.getpid(), elapsed_seconds=round(time.monotonic()-started, 3))
        if request.get("action") == "execute":
            # A failed attempt is rolled back to the scene the last successful one left, so that success stays the
            # outcome: one later failed try (an empty or rejected edit) must not throw away a finished edit.
            done = WORK / "last-execution.json"
            try: kept = not result.get("ok") and result.get("rolled_back") and json.loads(done.read_text()).get("ok") is True
            except (OSError, ValueError): kept = False
            atomic(WORK / ("last-failed-execution.json" if kept else "last-execution.json"), result)
        atomic(IPC / ("response-"+request["id"]+".json"), result)
        last = time.monotonic()
    time.sleep(.05)

(IPC / "ready.json").unlink(missing_ok=True)
