"""Blender-side assembly of independently editable evidence-backed object groups."""
import json
from pathlib import Path
import numpy as np
import bpy
import bmesh
from mathutils import Matrix, Vector
from spatial_harness.blender.geometry_blender import cloud_points


def spec(root, aid):
    plan=json.loads((Path(root)/'work/asset-plan.json').read_text())
    match=next((a for a in plan['assets'] if a['id']==aid),None)
    if match is None:raise ValueError('Unknown asset id; create an explicit plan first')
    return match


def group(a):
    name='Asset_'+a['id']
    if bpy.data.objects.get(name):raise ValueError('Asset exists; edit it instead of replacing its identity')
    obj=bpy.data.objects.new(name,None);bpy.context.scene.collection.objects.link(obj)
    obj.location=(Vector(a['min'])+Vector(a['max']))*.5
    obj['asset_id']=a['id'];obj['asset_label']=a['label'];obj['asset_method']=a['method']
    obj['reference_ids']=json.dumps(a['reference_ids']);obj['inferred_parts']=a['inferred']
    obj['semantic_status']='Proposed bounds; segmentation not independently verified'
    bpy.context.view_layer.update()
    return obj


def parent_part(obj, parent, role):
    bpy.context.view_layer.update()
    matrix=obj.matrix_world.copy()
    obj.parent=parent
    obj.matrix_parent_inverse=parent.matrix_world.inverted()
    obj.matrix_world=matrix
    bpy.context.view_layer.update()
    if max(abs(obj.matrix_world[i][j]-matrix[i][j]) for i in range(4) for j in range(4))>1e-4:
        raise ValueError('Grouping changed world placement; operation must roll back')
    obj['asset_id']=parent['asset_id'];obj['asset_role']=role
    # Separate datablocks prevent subsequent edits leaking into other assets.
    obj.data=obj.data.copy()
    for i,mat in enumerate(obj.data.materials):
        if mat:obj.data.materials[i]=mat.copy()


def bounds(obj):
    corners=[obj.matrix_world@Vector(v) for v in obj.bound_box]
    return np.min(corners,axis=0).tolist(),np.max(corners,axis=0).tolist()


def build(root, aid):
    a=spec(root,aid)
    if a['method']=='coding':raise ValueError('Create detailed parts with coding tools, then register_asset_parts')
    lo,hi=np.asarray(a['min']),np.asarray(a['max'])
    meshes=[]
    if a['method']=='scan_patch':
        sources=[o for o in bpy.context.scene.objects if o.type=='MESH' and o.get('evidence_backed') and not o.get('asset_id')]
        for source in sources:
            world=source.matrix_world
            bm=bmesh.new();bm.from_mesh(source.data)
            remove=[v for v in bm.verts if any((world@v.co)[i]<lo[i] or (world@v.co)[i]>hi[i] for i in range(3))]
            bmesh.ops.delete(bm,geom=remove,context='VERTS')
            # Remove unused vertices; never cap unknown boundaries automatically.
            bmesh.ops.delete(bm,geom=[v for v in bm.verts if not v.link_faces],context='VERTS')
            if not bm.faces:bm.free();continue
            mesh=bpy.data.meshes.new('Part_'+aid);bm.to_mesh(mesh);bm.free()
            for mat in source.data.materials:mesh.materials.append(mat)
            obj=bpy.data.objects.new('Part_'+aid,mesh);bpy.context.scene.collection.objects.link(obj);obj.matrix_world=world.copy()
            obj['source_surface']=source.name;obj['source_reference']=source.get('source_reference','')
            obj['surface_status']='Measured clipped patch; open boundaries and overlapping views may remain'
            meshes.append(obj)
        if not meshes:raise ValueError('Bounds contain no measured triangles; inspect sources and correct the object scope')
    else:
        pts=cloud_points(root);pts=pts[((pts>=lo)&(pts<=hi)).all(axis=1)]
        if len(pts)<30:raise ValueError('Need at least 30 reference points inside bounds')
        center=np.median(pts,axis=0);_,sv,axes=np.linalg.svd(pts-center,full_matrices=False)
        if sv[1]<1e-8 or sv[2]/sv[1]>.15:raise ValueError('Selected region is not planar enough; split scope or use coding/scan_patch')
        basis=axes.T
        if np.linalg.det(basis)<0:basis[:,2]*=-1
        local=(pts-center)@basis;pmin,pmax=np.quantile(local,[.01,.99],axis=0)
        dims=pmax-pmin;dims[2]=a['thickness'];center=center+basis@((pmin+pmax)*.5)
        bpy.ops.mesh.primitive_cube_add(size=1)
        obj=bpy.context.object;obj.name='Part_'+aid
        transform=np.eye(4);transform[:3,:3]=basis@np.diag(dims);transform[:3,3]=center;obj.matrix_world=Matrix(transform.tolist())
        obj['surface_status']='Plane and extents fitted to cropped cloud; thickness inferred, not measured'
        obj['fit_point_count']=len(pts);obj['plane_residual_ratio']=float(sv[2]/sv[1]);meshes.append(obj)
    parent=group(a)
    for obj in meshes:parent_part(obj,parent,'measured_patch' if a['method']=='scan_patch' else 'fitted_structure')
    bpy.context.view_layer.update()
    return {'ok':True,'asset_id':aid,'root':parent.name,'parts':[o.name for o in meshes],
            'limitations':'Bounds-based extraction is not semantic segmentation. Hidden geometry is not completed. Scan patches retain baked photo appearance.'}


def register(root, aid, names):
    a=spec(root,aid)
    if a['method']!='coding':raise ValueError('Registration is for coding-method assets')
    if not names or len(set(names))!=len(names):raise ValueError('Choose unique existing mesh parts')
    objects=[]
    for name in names:
        obj=bpy.data.objects.get(name)
        if obj is None or obj.type!='MESH' or obj.get('asset_id') or obj.get('evidence_backed') or name=='reference':raise ValueError('Only unregistered, newly modeled mesh parts may be registered')
        if obj.parent:raise ValueError('Detach from previous group before registering')
        low,high=bounds(obj);margin=(np.asarray(a['max'])-a['min'])*.1
        if np.any(np.asarray(low)<np.asarray(a['min'])-margin) or np.any(np.asarray(high)>np.asarray(a['max'])+margin):raise ValueError('Part exceeds planned region by more than 10%; check scale and placement')
        objects.append(obj)
    parent=group(a)
    for obj in objects:parent_part(obj,parent,'generated_completion')
    return {'ok':True,'root':parent.name,'parts':names,'geometry_status':'Generated from references; fidelity requires calibrated comparison'}


def edit(root, aid, translation=None, base_color=None, part_names=None):
    spec(root,aid);parent=bpy.data.objects.get('Asset_'+aid)
    if parent is None:raise ValueError('Build/register asset first')
    parts=[o for o in parent.children_recursive if o.type=='MESH']
    if part_names:
        if not set(part_names)<={o.name for o in parts}:raise ValueError('Material targets must belong to this asset')
        parts=[o for o in parts if o.name in part_names]
    if translation is not None:
        if len(translation)!=3 or not np.isfinite(translation).all():raise ValueError('Finite XYZ translation required')
    if base_color is not None:
        if len(base_color)!=3 or not np.isfinite(base_color).all() or not all(0<=v<=1 for v in base_color):raise ValueError('base_color must be RGB in [0,1]')
    if translation is not None:parent.location+=Vector(translation)
    if base_color is not None:
        for obj in parts:
            # Explicit replacement, independent from source and other assets.
            mat=bpy.data.materials.new('Editable_'+obj.name);mat.use_nodes=True
            mat.node_tree.nodes.get('Principled BSDF').inputs['Base Color'].default_value=(*base_color,1)
            mat.diffuse_color=(*base_color,1);obj.data.materials.clear();obj.data.materials.append(mat)
            obj['material_status']='User/agent assigned editable PBR base color; photo texture replaced'
    bpy.context.view_layer.update()
    return {'ok':True,'asset_id':aid,'parts':[o.name for o in parts],'translation':translation,'base_color':base_color}


def audit(root, asset_only=False):
    plan=json.loads((Path(root)/'work/asset-plan.json').read_text());rows=[]
    # Reference layers stay intact in the .blend, but can be hidden for asset-only export.
    if asset_only:
        bpy.context.scene["spatial_asset_only"]=True
        for obj in bpy.context.scene.objects:
            if obj.name=='reference' or (obj.get('evidence_backed') and not obj.get('asset_id')):
                obj.hide_render=True;obj.hide_viewport=True;obj.hide_set(True)
    for a in plan['assets']:
        parent=bpy.data.objects.get('Asset_'+a['id'])
        if parent is None:rows.append({'id':a['id'],'built':False});continue
        parts=[o for o in parent.children_recursive if o.type=='MESH'];outside=[o for o in bpy.context.scene.objects if o!=parent and o not in parts and o not in parent.children_recursive]
        before={o.name:o.matrix_world.copy() for o in parts+outside};old=parent.location.copy();delta=Vector((.137,0,0))
        try:
            parent.location+=delta;bpy.context.view_layer.update()
            moves=all((o.matrix_world.translation-before[o.name].translation-delta).length<1e-4 for o in parts)
            untouched=all(max(abs(o.matrix_world[i][j]-before[o.name][i][j]) for i in range(4) for j in range(4))<1e-5 for o in outside)
        finally:parent.location=old;bpy.context.view_layer.update()
        other_meshes={o.data.as_pointer() for o in outside if o.type=='MESH'}
        other_mats={m.as_pointer() for o in outside if o.type=='MESH' for m in o.data.materials if m}
        boundary=0
        for o in parts:
            bm=bmesh.new();bm.from_mesh(o.data);boundary+=sum(e.is_boundary for e in bm.edges);bm.free()
        rows.append({'id':a['id'],'label':a['label'],'built':True,'root':parent.name,'parts':[o.name for o in parts],
            'moves_together':bool(parts) and moves,'other_objects_unchanged':untouched,
            'independent_mesh_data':all(o.data.as_pointer() not in other_meshes for o in parts),
            'independent_material_data':all(m.as_pointer() not in other_mats for o in parts for m in o.data.materials if m),
            'open_boundary_edges':boundary,'method':a['method'],'inferred':a['inferred'],
            'complete_geometry_verified':False,'reference_fidelity_verified':False})
    report={'ok':all(r.get('built') and all(r.get(k) for k in ('moves_together','other_objects_unchanged','independent_mesh_data','independent_material_data')) for r in rows),
            'assets':rows,'asset_only':bool(bpy.context.scene.get('spatial_asset_only',False)),'limitations':'Editability checks do not establish semantic correctness, watertightness, background completion after moving an object, or reference fidelity.'}
    (Path(root)/'work/asset-manifest.json').write_text(json.dumps(report,ensure_ascii=False,indent=2));return report
