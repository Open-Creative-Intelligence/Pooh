"""Explicit white-model output profile; source evidence remains untouched."""
import hashlib
import json
from pathlib import Path

def enabled(root):
    p=Path(root)/'evidence/brief.json'
    return p.exists() and json.loads(p.read_text()).get('output_profile')=='white_model'

GUIDANCE='''WHITE MODEL DELIVERABLE: build editable geometry, not textured scan surfaces.
Use procedural programming as the construction method. Plan every visible semantic object,
describe its geometry recipe and evidence-backed parameters, then write/execute the Python.
Retain source scripts along with assets; inspect_scene_program reports their object/stage mapping.
Hybrid scan asset builders are unavailable in this profile. Refine silhouettes with actual mesh
operations or procedural sculpture; a collection of default cubes is only an initial blockout.
Use original PLY and calibrated images as measurement/reference only. Preserve the source frame.
Call measure_cloud_structure first. Plane normals and bases are hypotheses, not semantic labels.
IMPORTANT: preserving source coordinates does NOT mean source Z is physical up. Infer gravity/hall axes
from fitted planes and calibrated photos. Build in that measured basis, never a guessed axis-aligned hall.
Measure roof cross sections and repeated support positions; record supporting samples and residuals.
Build CONTINUOUS semantic components from measured parameters: entire floor slabs, wall shells with
real openings, full parametric roof arches, connected repeated columns and trusses. Missing points
are NOT holes. Never output occupied-cell tiles, point-density mosaics or scan patches.
Photos distinguish openings from unscanned surfaces. Label uncertain completion, but complete shapes.
Reuse measurements from unchanged source evidence. Patchwork is not a completed white model.
Detail/assembly stages are blocked until fresh calibrated depth checks pass. Until then use layout/blockout
to correct geometry, and stop with an honest incomplete result if evidence cannot support reconstruction.
Read and batch measurements BEFORE begin_grounded_edit. Use measure_scene for diagnostic scripts:
its temporary scene edits are discarded, while work/*.json measurements are kept.
First plan all major components. Use execute_scene_blockout ONCE to build every major component
and scene helpers in one script, then refine individual components with execute_modeling_step.
Hard surfaces need real thickness, connected supports, bevels, curves and repeated parts.
Organic shapes need adequate subdivision plus sculpt_mesh or procedural vertex deformation.
The product keeps set, animals and props neutral. Build people with the previs_person helper
so their identity colours and front-facing marks survive export.
White-model plans have no materials stage. Judge silhouette, dimensions, structure and geometry detail.
Do not begin tight edit contracts before all components exist. Missing evidence remains uncertain.
Output the entire scene before fine detail, retain checkpoints, and report unfinished parts honestly.
'''

_PERSON_PARTS = {'hips', 'chest', 'head'} | {
    f'{part}_{side}' for side in ('L', 'R') for part in
    ('upper_arm', 'forearm', 'hand', 'thigh', 'shin', 'foot')
}


def _person_paint(obj):
    """Recognize the helper's painted body and two marks, including existing untagged parts."""
    if obj.type != 'MESH' or len(obj.material_slots) != 1:
        return False
    carrier = obj.parent
    while carrier is not None and not carrier.get('pooh_actor'):
        carrier = carrier.parent
    if carrier is None:
        return False
    label = carrier.get('asset_label')
    if not isinstance(label, str) or not label:
        return False
    # Older helper carriers kept the construction prefix in their object name even when
    # the scene author replaced asset_label with a translated or descriptive display name.
    prefix, separator, _ = carrier.name.rpartition('__carrier')
    if not separator:
        prefix = label
    part = obj.get('pooh_previs_part')
    if not part:
        if not obj.name.startswith(prefix + '__'):
            return False
        part = obj.name[len(prefix)+2:]
    mat = obj.material_slots[0].material
    if not mat:
        return False
    if part in ('head_bar', 'chest_bar'):
        expected = 'Previs facing marks'
    elif part in _PERSON_PARTS:
        expected = carrier.get('pooh_identity_material') or prefix + '__identity'
    else:
        return False
    if mat.name != expected:
        return False
    return not mat.use_nodes or all(node.type in ('BSDF_PRINCIPLED', 'OUTPUT_MATERIAL')
                                    for node in mat.node_tree.nodes)


def apply(root):
    if not enabled(root):return
    import bpy
    mat=bpy.data.materials.get('Harness_White_Model') or bpy.data.materials.new('Harness_White_Model')
    mat.use_nodes=True;mat.diffuse_color=(.65,.65,.65,1)
    nodes=mat.node_tree.nodes;nodes.clear();bs=nodes.new('ShaderNodeBsdfPrincipled');out=nodes.new('ShaderNodeOutputMaterial');bs.inputs['Base Color'].default_value=(.65,.65,.65,1);bs.inputs['Metallic'].default_value=0;bs.inputs['Roughness'].default_value=.75;mat.node_tree.links.new(bs.outputs[0],out.inputs['Surface'])
    for o in bpy.context.scene.objects:
        if o.name=='reference':o.hide_render=True;continue
        if o.get('asset_label') and not o.get('asset_id'):
            # The director picks the whole assembly only when its two exported extras exist.
            # Blender object names are unique within the file. Keep this ID through later renames.
            o['asset_id'] = 'previs_' + hashlib.sha256(o.name.encode()).hexdigest()[:20]
        if o.type not in ('MESH','CURVE','SURFACE','FONT') or _person_paint(o):
            continue
        if o.material_slots and all(s.material == mat for s in o.material_slots):
            continue
        if o.data.users > 1 and o.material_slots:
            # A linked prop may share a mesh with a coloured person. Change only this instance.
            for slot in o.material_slots:
                slot.link = 'OBJECT'
                slot.material = mat
        else:
            o.data.materials.clear()
            o.data.materials.append(mat)
            o.material_slots[0].link = 'DATA'


def set_output_profile(root, profile):
    """Only change the new candidate; legacy feedback preserves its inherited profile."""
    if profile is None:
        return
    if profile not in ('white_model', 'renderable_3d'):
        raise ValueError('Unsupported output profile')
    p = Path(root) / 'evidence/brief.json'
    brief = json.loads(p.read_text()) if p.exists() else {}
    brief['output_profile'] = profile
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(brief, ensure_ascii=False, indent=2))
