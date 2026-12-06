"""Blender-side geometry tools; all paths constrained to task workspace."""
import json
import hashlib
from pathlib import Path
import numpy as np
import bpy
from mathutils import Matrix, Vector
from mathutils.bvhtree import BVHTree
from spatial_harness.scene.geometry import catalog, load_depth, alignment, safe_path, surface, backproject, project


def cloud_points(root):
    # Read the original PLY explicitly: Blender's importer can drop point colors.
    path=Path(root)/'evidence/reference.ply'
    with path.open('rb') as f:
        header=[]
        while True:
            line=f.readline()
            if not line or len(header)>100:raise ValueError('Invalid PLY header')
            header.append(line.decode('ascii').strip())
            if header[-1]=='end_header':break
        if 'format binary_little_endian 1.0' not in header:raise ValueError('Geometry check currently requires binary little-endian PLY')
        fields=[]; count=0; in_vertices=False
        types={'float':'<f4','double':'<f8','uchar':'u1','uint8':'u1','float32':'<f4','float64':'<f8'}
        for line in header:
            v=line.split()
            if v[:2]==['element','vertex']: count=int(v[2]);in_vertices=True
            elif v[0]=='element':in_vertices=False
            elif v[0]=='property' and in_vertices:
                if v[1] not in types: raise ValueError('Unsupported PLY property type')
                fields.append((v[2],types[v[1]]))
        if not 0<count<=10000000:raise ValueError('Unsupported cloud size')
        data=np.fromfile(f,dtype=fields,count=count)
    xyz=np.stack([data[k] for k in ('x','y','z')],axis=1)
    xyz=xyz[np.isfinite(xyz).all(axis=1)]
    return xyz[::max(1,len(xyz)//100000)]


def evidence_digest(root,views):
    h=hashlib.sha256()
    for name in sorted({'evidence/reference.ply','evidence/sparse/0/cameras.txt','evidence/sparse/0/images.txt'}|{v['depth'] for v in views}|{v['image'] for v in views}):
        p=safe_path(root,name);h.update(name.encode())
        with p.open('rb') as f:
            while chunk:=f.read(1024*1024):h.update(chunk)
    return h.hexdigest()


def check(root):
    views=catalog(root);points=cloud_points(root)
    results=[{'id':v['id'],'name':v['name'],**alignment(v,load_depth(root,v),points)} for v in views]
    report={'ok':any(v['passed'] for v in results),'views':results,'evidence_sha256':evidence_digest(root,views),
            'coordinates':'COLMAP world coordinates retained as Blender coordinates, no axis or scale inference',
            'depth_convention':'assumes axial camera Z, same units as cloud; acceptance requires sampled agreement',
            'limitations':'No automatic registration. Passing checks does not prove all pixels correct.'}
    (Path(root)/'work/geometry-check.json').write_text(json.dumps(report,indent=2))
    return report


def reconstruct(root, ids, stride=8, bbox=None):
    if not 1<=len(ids)<=3 or len(set(ids))!=len(ids):raise ValueError('Choose 1–3 unique source reference IDs')
    views=catalog(root);report=json.loads((Path(root)/'work/geometry-check.json').read_text())
    if report['evidence_sha256']!=evidence_digest(root,views):raise ValueError('Evidence changed; rerun geometry_check')
    passed={r['id'] for r in report['views'] if r['passed']}
    if not set(ids)<=passed:raise ValueError('Selected views have not passed geometry alignment checks')
    made=[]
    for view in views:
        if view['id'] not in ids:continue
        xyz,faces,uv=surface(view,load_depth(root,view),stride=stride,bbox=bbox)
        name='MeasuredSurface_'+view['id']
        previous=bpy.data.objects.get(name)
        if previous:bpy.data.objects.remove(previous,do_unlink=True)
        mesh=bpy.data.meshes.new(name);mesh.from_pydata(xyz.tolist(),[],faces.tolist());mesh.update()
        obj=bpy.data.objects.new(name,mesh);bpy.context.scene.collection.objects.link(obj)
        uv_layer=mesh.uv_layers.new(name='ReferenceUV')
        for loop in mesh.loops:uv_layer.data[loop.index].uv=uv[loop.vertex_index]
        image=bpy.data.images.load(str(safe_path(root,view['image'])),check_existing=True);image.pack()
        material=bpy.data.materials.new(name+'_photo');material.use_nodes=True
        nodes=material.node_tree.nodes;nodes.clear();tex=nodes.new('ShaderNodeTexImage');tex.image=image
        bsdf=nodes.new('ShaderNodeEmission');bsdf.inputs['Strength'].default_value=1
        output=nodes.new('ShaderNodeOutputMaterial');material.node_tree.links.new(tex.outputs['Color'],bsdf.inputs['Color']);material.node_tree.links.new(bsdf.outputs[0],output.inputs[0]);mesh.materials.append(material)
        obj['source_reference']=view['id'];obj['evidence_backed']=True;obj['reconstruction']='depth-grid partial surface; overlapping views not fused; source photo includes baked lighting'
        made.append({'name':name,'vertices':len(xyz),'triangles':len(faces),'source':view['id']})
    reference=bpy.data.objects.get('reference')
    if reference:reference.hide_render=True
    source_ids=sorted({str(o.get('source_reference')) for o in bpy.context.scene.objects if o.get('evidence_backed') and o.get('source_reference')})
    result={'ok':True,'objects':made,'source_ids':source_ids,'stride':stride,'bbox':bbox,
            'limitations':['Partial surfaces only; holes retained at depth discontinuities.','Multi-view meshes can overlap: not a watertight fused asset.','Photo projection is baked appearance, not recovered PBR reflectance.']}
    (Path(root)/'work/reconstruction.json').write_text(json.dumps(result,indent=2));return result


def compare(root, reference_id, render_preview=True):
    views=catalog(root);view=next((v for v in views if v['id']==reference_id),None)
    if view is None:raise ValueError('Reference has no depth/calibration')
    scene=bpy.context.scene;dep=bpy.context.evaluated_depsgraph_get();vertices=[];faces=[]
    for obj in scene.objects:
        if obj.type!='MESH' or obj.hide_render:continue
        ev=obj.evaluated_get(dep);mesh=ev.to_mesh();offset=len(vertices)
        vertices.extend([ev.matrix_world@v.co for v in mesh.vertices]);faces.extend([tuple(offset+i for i in p.vertices) for p in mesh.polygons]);ev.to_mesh_clear()
    if not faces:raise ValueError('No visible surface geometry to compare')
    bvh=BVHTree.FromPolygons(vertices,faces)
    depth=load_depth(root,view);step=max(1,min(24,min(view["width"],view["height"])//30));vv,uu=np.meshgrid(np.arange(0,view['height'],step),np.arange(0,view['width'],step),indexing='ij')
    z=depth[vv,uu].ravel();valid=np.isfinite(z)&(z>0);target=backproject(view,uu.ravel(),vv.ravel(),np.ones_like(z))
    origin=np.linalg.inv(np.asarray(view['world_to_camera']))[:3,3];errors=[];misses=0;regions=[[] for _ in range(9)]
    for i in np.flatnonzero(valid):
        direction=Vector(target[i]-origin).normalized();hit,normal,index,distance=bvh.ray_cast(Vector(origin),direction)
        region=min(2,int(vv.ravel()[i]*3/view["height"]))*3+min(2,int(uu.ravel()[i]*3/view["width"]))
        if hit is None:
            misses+=1;regions[region].append(1.);continue
        _,actual=project(view,np.asarray([list(hit)]));errors.append(abs(float(actual[0])-float(z[i]))/float(z[i]));regions[region].append(min(1.,errors[-1]))
    covered=len(errors);total=int(valid.sum());errors=np.asarray(errors)
    name=None
    if render_preview:
        old_camera=scene.camera;render=scene.render
        old_view=(scene.view_settings.view_transform,scene.view_settings.look,scene.view_settings.exposure,scene.view_settings.gamma)
        attrs=('engine','resolution_x','resolution_y','resolution_percentage','pixel_aspect_x','pixel_aspect_y','filepath')
        old={a:getattr(render,a) for a in attrs};old_format=render.image_settings.file_format;old_device=scene.cycles.device;old_samples=scene.cycles.samples
        camdata=bpy.data.cameras.new('_calibrated');cam=bpy.data.objects.new('_calibrated',camdata);scene.collection.objects.link(cam)
        c2w=np.linalg.inv(np.asarray(view['world_to_camera']));cam.matrix_world=Matrix(c2w.tolist())@Matrix.Diagonal((1,-1,-1,1))
        w,h=view['width'],view['height'];fx,fy,cx,cy=view['K'];camdata.sensor_fit='HORIZONTAL';camdata.sensor_width=36;camdata.lens=36*fx/w
        camdata.shift_x=(w/2-cx)/w;camdata.shift_y=(cy-h/2)*(fx/fy)/w;camdata.clip_start=.01;camdata.clip_end=1000
        name='calibrated-'+reference_id+'.png'
        try:
            scene.view_settings.view_transform='Standard';scene.view_settings.look='None';scene.view_settings.exposure=0;scene.view_settings.gamma=1
            scene.camera=cam;render.engine='CYCLES';scene.cycles.device='CPU';scene.cycles.samples=8
            render.resolution_x=w;render.resolution_y=h;render.resolution_percentage=50;render.pixel_aspect_x=1;render.pixel_aspect_y=fx/fy;render.image_settings.file_format='PNG';render.filepath=str(Path(root)/'work'/name)
            bpy.ops.render.render(write_still=True)
        finally:
            scene.camera=old_camera
            scene.view_settings.view_transform,scene.view_settings.look,scene.view_settings.exposure,scene.view_settings.gamma=old_view
            for a,val in old.items():setattr(render,a,val)
            render.image_settings.file_format=old_format;scene.cycles.device=old_device;scene.cycles.samples=old_samples
            bpy.data.objects.remove(cam,do_unlink=True);bpy.data.cameras.remove(camdata)
    sources={str(o.get('source_reference')) for o in scene.objects if o.get('source_reference')}
    result={'ok':True,'reference_id':reference_id,'reference_image':view['image'],'render':('work/'+name if name else None),
            'regions':[{'cell':i,'samples':len(e),'loss':float(np.mean(e)) if e else None,'within_5_percent':float(np.mean(np.asarray(e)<.05)) if e else None} for i,e in enumerate(regions)],
            'evaluation':'source-view self-consistency' if reference_id in sources else 'held-out view (not used by reconstruction tool)',
            'valid_depth_samples':total,'surface_hit_fraction':covered/max(1,total),'median_relative_depth_error':float(np.median(errors)) if covered else None,
            'within_5_percent_of_valid_samples':int(np.sum(errors<.05))/max(1,total),
            'limitations':'Sampled rays; no semantic/object correctness or hidden-surface guarantee. Depth may contain prediction errors.'}
    (Path(root)/'work'/('comparison-'+reference_id+'.json')).write_text(json.dumps(result,indent=2));return result


def workflow_check(root):
    """Fresh calibrated measurements; never infer registration from bounding boxes."""
    if (Path(root)/"evidence/reconstruction/manifest.json").is_file():
        from spatial_harness.blender.vggt_geometry_blender import measure
        try:
            result=measure(root)
        except (ValueError, FileNotFoundError, KeyError) as exc:
            result={"ok":True,"verified":False,"regions":[],"source_type":"vggt_sparse_rays","reason":str(exc)}
        (Path(root)/"work/geometry-workflow.json").write_text(json.dumps(result,indent=2))
        return result
    from spatial_harness.scene.geometry_gate import summarize
    try:
        alignment_report=check(root)
        ids=sorted(v['id'] for v in alignment_report['views'] if v['passed'])
        # Fixed, reproducible sampling across the catalog, independent of model choices.
        selected=[ids[i] for i in sorted(set((0,len(ids)//2,len(ids)-1)))] if ids else []
        comparisons=[compare(root,i,render_preview=False) for i in selected]
        result=summarize(comparisons)
        result['evidence_sha256']=alignment_report['evidence_sha256']
        result['coordinate_frame']='Original calibrated world; no automatic fit or rescaling'
    except (ValueError,FileNotFoundError,KeyError) as exc:
        result={'ok':True,'verified':False,'regions':[], 'reason':str(exc)}
    (Path(root)/'work/geometry-workflow.json').write_text(json.dumps(result,indent=2))
    return result
