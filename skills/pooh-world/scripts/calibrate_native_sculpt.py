"""Run in a fresh Blender process: verifies native brush targeting and radius, not sculpt quality."""
import bpy, math,json,sys
from pathlib import Path
records=[]
from mathutils import Vector,Quaternion,Matrix
from bpy_extras.view3d_utils import location_3d_to_region_2d
bpy.ops.object.select_all(action='SELECT');bpy.ops.object.delete(use_global=False)
bpy.ops.mesh.primitive_uv_sphere_add(segments=128,ring_count=64);o=bpy.context.object
area=next(a for a in bpy.context.screen.areas if a.type=='VIEW_3D');reg=next(r for r in area.regions if r.type=='WINDOW');rv=area.spaces.active.region_3d
with bpy.context.temp_override(area=area,region=reg):
 bpy.ops.ed.undo_push(message='Initialize sculpt undo')
 o.matrix_world=rv.view_matrix.inverted().to_3x3().to_4x4() @ Matrix.Rotation(-math.pi/2,4,'X') @ Matrix.Scale(3,4)
 bpy.context.view_layer.update()
 print('REGION',reg.width,reg.height,'projection',[tuple(location_3d_to_region_2d(reg,rv,Vector(p))) for p in [(0,-1,0),(1,-1,1)]],flush=True)
 bpy.ops.object.mode_set(mode='SCULPT')

 for x in [-.5,.5]:
  before=[v.co.copy() for v in o.data.vertices]
  bpy.ops.brush.asset_activate(asset_library_type='ESSENTIALS',relative_asset_identifier='brushes/essentials_brushes-mesh_sculpt.blend/Brush/Draw')
  b=bpy.context.tool_settings.sculpt.brush;bpy.context.tool_settings.unified_paint_settings.use_unified_size=False;bpy.context.tool_settings.unified_paint_settings.use_unified_strength=False;b.size=35;b.strength=.1;b.use_locked_size='SCENE';b.unprojected_radius=.15 if x<0 else .45;b.use_frontface=True
  p=o.matrix_world @ Vector((x,-.866,0));mouse=location_3d_to_region_2d(reg,rv,p)
  strokes=[dict(name='s',location=p,mouse=mouse,mouse_event=mouse,pressure=1,size=35,time=i*.06,is_start=i==0,x_tilt=0,y_tilt=0) for i in range(3)]
  result=bpy.ops.sculpt.brush_stroke(stroke=strokes,override_location=True)
  bpy.ops.object.mode_set(mode='OBJECT')
  dd=[(v.co-p).length for v,p in zip(o.data.vertices,before)];idx=[i for i,d in enumerate(dd) if d>1e-7]
  print('Bounds',min(o.data.vertices[i].co.x for i in idx),max(o.data.vertices[i].co.x for i in idx),min(o.data.vertices[i].co.z for i in idx),max(o.data.vertices[i].co.z for i in idx))
  mean=sum((o.data.vertices[i].co for i in idx),Vector())/max(1,len(idx))
  extent=max(abs(o.data.vertices[i].co.z) for i in idx)
  assert result=={'FINISHED'} and abs(mean.x-x)<.06
  expected=.15 if x<0 else .45
  assert .65*expected<extent<1.2*expected
  records.append(dict(center_x=x,changed_vertices=len(idx),observed_center=list(mean),radius_local=expected,observed_half_extent_z=extent))
  bpy.ops.object.mode_set(mode='SCULPT')

assert records[1]['changed_vertices']>3*records[0]['changed_vertices']
report={'blender':bpy.app.version_string,'object_scale':3,'native_brush_verified':True,'quality_verified':False,'strokes':records}
if '--' in sys.argv:Path(sys.argv[sys.argv.index('--')+1]).write_text(json.dumps(report,indent=2))
print(json.dumps(report))
