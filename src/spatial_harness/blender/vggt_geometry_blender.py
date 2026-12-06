"""Sparse source-ray checks for VGGT bundles; no COLMAP files or fitted transform."""
import hashlib,json
from pathlib import Path
import bpy
import numpy as np
from mathutils import Vector
from mathutils.bvhtree import BVHTree
from spatial_harness.reconstruction.motion import read_points,TO_BLENDER
from spatial_harness.scene.geometry_gate import summarize

def measure(root):
 root=Path(root);path=root/'evidence/reconstruction/manifest.json';m=json.loads(path.read_text())
 if m.get('schema')!='spatial-perception-v1' or not m.get('coordinates','').startswith('glTF-compatible'):
  raise ValueError('Unsupported reconstruction coordinate contract')
 frames=m['frames'];selected=[frames[i] for i in sorted({0,len(frames)//2,len(frames)-1})]
 scene=bpy.context.scene;old=scene.frame_current;sub=scene.frame_subframe;digest=hashlib.sha256(path.read_bytes());comparisons=[]
 def source(name):
  p=(path.parent/name).resolve()
  if not p.is_relative_to(path.parent.resolve()) or not p.is_file():raise ValueError('Missing or unsafe reconstruction evidence')
  digest.update(name.encode());digest.update(p.read_bytes());return p
 try:
  for f in selected:
   c=f['calibration'];e=np.asarray(c['world_to_camera'],float)
   if e.shape!=(4,4) or not np.isfinite(e).all() or not np.allclose(e[3],[0,0,0,1]) or not np.allclose(e[:3,:3]@e[:3,:3].T,np.eye(3),atol=1e-3):raise ValueError('Invalid VGGT camera transform')
   if min(c['width'],c['height'],c['fx'],c['fy'])<=0:raise ValueError('Invalid VGGT intrinsics')
   paths=[f['residual']]+[o['path'] for obj in m['objects'] for o in obj['frames'] if o['frame_index']==f['index']]
   points=np.concatenate([read_points(source(p),limit=6000) for p in paths])
   seconds=f['time_seconds']-frames[0]['time_seconds'];t=1+seconds*scene.render.fps/scene.render.fps_base
   scene.frame_set(int(t),subframe=t%1);verts=[];faces=[];dg=bpy.context.evaluated_depsgraph_get()
   for obj in scene.objects:
    if obj.type!='MESH' or obj.hide_render or obj.name=='reference' or obj.name.startswith('MeasuredSurface_') or obj.get('referenceHelper'):continue
    ev=obj.evaluated_get(dg);mesh=ev.to_mesh();offset=len(verts)
    verts.extend([ev.matrix_world@v.co for v in mesh.vertices]);faces.extend([tuple(offset+i for i in face.vertices) for face in mesh.polygons]);ev.to_mesh_clear()
   if not faces:
    return {'ok':True,'verified':False,'regions':[],'reason':'VGGT evidence available; no model surface exists yet','source_type':'vggt_sparse_rays'}
   tree=BVHTree.FromPolygons(verts,faces);camera_world=np.linalg.inv(e)[:3,3];origin=camera_world@TO_BLENDER.T
   q=points@e[:3,:3].T+e[:3,3];uv=q[:,:2]/q[:,2,None]*[c['fx'],c['fy']]+[c['cx'],c['cy']]
   visible=(q[:,2]>0)&(uv[:,0]>=0)&(uv[:,0]<c['width'])&(uv[:,1]>=0)&(uv[:,1]<c['height'])
   errors=[[] for _ in range(9)]
   for cell in range(9):
    ids=np.where(visible&(np.floor(uv[:,0]*3/c['width'])==cell%3)&(np.floor(uv[:,1]*3/c['height'])==cell//3))[0]
    if len(ids)>128:ids=ids[np.linspace(0,len(ids)-1,128,dtype=int)]
    for i in ids:
     delta=points[i]@TO_BLENDER.T-origin;expected=np.linalg.norm(delta)
     hit,normal,face,distance=tree.ray_cast(Vector(origin),Vector(delta/expected))
     errors[cell].append(min(abs(distance-expected)/expected,1.) if hit is not None else 1.)
   regions=[{'cell':i,'samples':len(v),'loss':float(np.mean(v)) if v else None,'within_5_percent':float(np.mean(np.array(v)<.05)) if v else None} for i,v in enumerate(errors)]
   comparisons.append({'reference_id':'vggt-frame-'+str(f['index']),'time_seconds':f['time_seconds'],'regions':regions})
 finally:scene.frame_set(old,subframe=sub)
 report=summarize(comparisons);report.update(source_type='vggt_sparse_rays',evidence_sha256=digest.hexdigest(),coordinate_frame='shared glTF to Blender (x,-z,y); no fit',comparisons=comparisons,
  limitations='Sparse VGGT points against first visible model surface at matching time. Same-model evidence, not independent ground truth. Empty cells remain unknown; no metric-scale or unseen-geometry claim.')
 return report
