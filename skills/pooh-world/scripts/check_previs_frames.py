"""Run inside Blender with a saved .blend and a JSON plan: blender -b file.blend --python this.py -- plan.json.

Plan fields: frames [{source_index, pts}], source_size [w,h], subjects [Blender root names],
and output (directory). Optional keys are grid_width, penetration_fraction, origin_seconds, frame_at_origin and beat_indices.
Writes per-frame observations and visible object/depth grids without changing the saved scene.
"""
import json
import math
from pathlib import Path
import sys

import bpy
import numpy as np
from mathutils import Vector

sys.path.insert(0,str(Path(__file__).resolve().parent))
from previs_intersections import FrameMesh, check
from previs_facing import facing_in_view, marked_parts


def sample_camera(scene, camera, deps, owners, gx, gy, source_aspect):
    rect = camera.data.view_frame(scene=scene)
    left,right=min(p.x for p in rect),max(p.x for p in rect)
    bottom,top=min(p.y for p in rect),max(p.y for p in rect)
    aspect=(right-left)/(top-bottom)
    width,height=min(1,aspect/source_aspect),min(1,source_aspect/aspect)
    u=(np.arange(gx)+.5)/gx;v=(np.arange(gy)+.5)/gy
    u=(u-(1-width)/2)/width;v=(v-(1-height)/2)/height
    origin=camera.matrix_world.translation;rotation=camera.matrix_world.to_quaternion()
    forward=rotation@Vector((0,0,-1))
    ids=np.zeros((gy,gx),dtype='uint16');depth=np.zeros((gy,gx),dtype='float32')
    for y,sy in enumerate(v):
        if not 0<=sy<=1:continue
        for x,sx in enumerate(u):
            if not 0<=sx<=1:continue
            pt=Vector((left+(right-left)*sx,top-(top-bottom)*sy,rect[0].z))
            if camera.data.type=='ORTHO':
                start=origin+(rotation@Vector((pt.x,pt.y,0)));direction=forward
            else:
                start=origin;direction=(rotation@pt).normalized()
            for _ in range(12):
                hit,point,_,_,obj,_=scene.ray_cast(deps,start,direction,distance=camera.data.clip_end)
                if not hit:break
                if obj.hide_render or obj.name=='reference':
                    start=point+direction*max(1e-7,camera.data.clip_start*.001);continue
                ids[y,x]=owners.get(obj.name,0)
                depth[y,x]=(point-origin).dot(forward)
                break
    return ids,depth


def render_beats(scene, cameras, rows, plan, output):
    beats = set(plan.get('beat_indices', []))
    if not beats:
        return
    selected = [row for row in rows if row['source_index'] in beats]
    w,h = plan['source_size']
    render = scene.render
    aspect = render.resolution_x*render.pixel_aspect_x/(render.resolution_y*render.pixel_aspect_y)
    reason = None
    if len(cameras) != 1 or cameras[0].data.type != 'PERSP':
        reason = 'requires_one_tagged_source_video_camera'
    elif abs(aspect*h-w) > 1:
        reason = 'saved_camera_aspect_differs_from_original'
    if reason:
        for row in selected:
            row['beat_render'] = {'status': reason}
        return
    folder = output/'beats'
    folder.mkdir(exist_ok=True)
    scene.camera = cameras[0]
    render.engine = 'BLENDER_WORKBENCH'
    render.use_border = False
    render.use_crop_to_border = False
    render.resolution_percentage = min(100,max(1,round(100*720/max(render.resolution_x,render.resolution_y))))
    render.image_settings.file_format = 'PNG'
    scene.display.shading.light = 'STUDIO'
    scene.display.shading.color_type = 'MATERIAL'
    for row in selected:
        if row['status'] != 'evaluated':
            row['beat_render'] = {'status': row['status']}
            continue
        t = max(scene.frame_start,row['requested_blender_frame'])
        scene.frame_set(math.floor(t),subframe=t-math.floor(t))
        relative = f"beats/candidate-{row['source_index']:06d}.png"
        render.filepath = str(output/relative)
        bpy.ops.render.render(write_still=True)
        row['beat_render'] = {'status': 'rendered', 'file': relative}


def run(plan):
    output=Path(plan['output']);output.mkdir(parents=True,exist_ok=True)
    scene=bpy.context.scene;w,h=plan['source_size'];gx=plan.get('grid_width',96);gy=max(24,round(gx*h/w))
    if not 20<=gx<=256 or min(w,h)<=0:raise ValueError('Invalid original frame size or grid')
    frames=plan['frames']
    if not frames or any(b['pts']<=a['pts'] or b['source_index']<=a['source_index'] for a,b in zip(frames,frames[1:])):
        raise ValueError('Expected original presentation times and decoded frame indices in order')
    subject_names=set(plan['subjects']);missing=subject_names-set(scene.objects.keys())
    if missing:raise ValueError(f'Unknown actor roots {sorted(missing)}')
    groups=[o for o in scene.objects if o.name in subject_names or o.get('asset_label') or o.get('pooh_actor')]
    ids={obj.name:i+1 for i,obj in enumerate(groups)}
    owners={};parts={};root_names={}
    for obj in scene.objects:
        if obj.type!='MESH' or obj.name=='reference':continue
        chain=[obj];p=obj.parent
        while p is not None:chain.append(p);p=p.parent
        group=next((p.name for p in chain if p.name in subject_names),None)
        if group is None:group=next((p.name for p in chain if p.name in ids),chain[-1].name)
        root_names[obj.name]=group;owners[obj.name]=ids.get(group,0)
        part=obj.get('pooh_previs_part')
        if not part and any(p.get('pooh_actor') for p in chain):
            part=obj.name.rsplit('__',1)[-1] if '__' in obj.name else None
        parts[obj.name]=part
    source_cameras=[c for c in scene.objects if c.type=='CAMERA' and c.get('pooh_source')=='video']
    source=next(iter(source_cameras),None)
    if source:
        scene.render.resolution_x=int(source.get('pooh_source_width') or scene.render.resolution_x)
        scene.render.resolution_y=int(source.get('pooh_source_height') or scene.render.resolution_y)
    fps=scene.render.fps/scene.render.fps_base;origin=plan.get('origin_seconds',frames[0]['pts'])
    grids=np.zeros((len(frames),gy,gx),dtype='uint16')
    depths=np.zeros_like(grids,dtype='float32');result=[];cache={}
    objects=[o for o in scene.objects if o.name in root_names]
    figures = {}
    for name in sorted(subject_names):
        markers = marked_parts(obj for obj in objects if root_names[obj.name] == name)
        if markers or scene.objects[name].get('pooh_actor'):
            figures[name] = markers
    for i,f in enumerate(frames):
        t=plan.get('frame_at_origin', 0) + (f['pts']-origin)*fps
        if abs(t-round(t))<.0001:t=round(t)
        row={'source_index':f['source_index'],'pts':f['pts'],'requested_blender_frame':float(t)}
        result.append(row)
        if t>scene.frame_end+.0001:
            row['status']='outside_timeline';continue
        if t<scene.frame_start:
            row['first_pose_hold']=True;t=scene.frame_start
        scene.frame_set(math.floor(t),subframe=t-math.floor(t))
        deps=bpy.context.evaluated_depsgraph_get();camera=source or scene.camera
        if camera:
            grids[i],depths[i]=sample_camera(scene,camera,deps,owners,gx,gy,w/h)
        row['status']='evaluated' if camera else 'no_camera'
        row['camera']=camera.name if camera else None
        row['model_facing'] = {name: facing_in_view(markers, camera, deps)
                               for name, markers in figures.items()}
        meshes=[]
        for obj in objects:
            if obj.hide_render:continue
            group=root_names[obj.name]
            mesh=FrameMesh(obj,deps,group,group in subject_names,parts[obj.name])
            rigid=not obj.modifiers and not getattr(obj.data,'shape_keys',None)
            prev=cache.get(obj.name)
            if rigid and prev is not None and prev.ready and np.array_equal(prev.matrix,mesh.matrix):
                mesh=prev
            elif rigid:cache[obj.name]=mesh
            meshes.append(mesh)
        row.update(check(meshes,plan.get('penetration_fraction',.02)))
        if (i+1)%30==0:print('previs frame audit',i+1,'/',len(frames),flush=True)
    render_beats(scene,source_cameras,result,plan,output)
    np.savez_compressed(output/'candidate-grids.npz',ids=grids,depth_camera=depths)
    doc={'schema':'pooh-previs-frames-v1','source_size':[w,h],'grid':[gx,gy],'fps':fps,'subjects':sorted(subject_names),
         'group_ids':ids,'timeline':[scene.frame_start,scene.frame_end],'camera_role':'source_video' if source else 'active_blender_camera',
         'penetration_fraction':plan.get('penetration_fraction',.02),'frames':result,
         'limitations':['Model facing measures marked head and chest planes, including off-screen poses. Compare their visibility and direction to the source.',
             'Surface-only overlap or source-image occlusion does not prove interpenetration.',
             'Depth is a sampled interior lower bound on closed meshes in the saved geometry. Small parts and open surfaces can be missed.',
             'Author-approved contact and deliberately intersecting assembly pieces require contextual review.']}
    dest=output/'candidate-frames.json';tmp=dest.with_suffix('.tmp');tmp.write_text(json.dumps(doc,ensure_ascii=False));tmp.replace(dest)
    return doc


if __name__=='__main__':
    run(json.loads(Path(sys.argv[sys.argv.index('--')+1]).read_text()))
