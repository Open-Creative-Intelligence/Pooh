"""Reusable Blender primitives. No scene-specific coordinates or existing models.
Public helpers accept Blender XYZ world coordinates; lengths use input cloud units.
"""
import bpy, math
from mathutils import Vector

def mat(name,color,roughness=.65,metallic=0):
 m=bpy.data.materials.get(name) or bpy.data.materials.new(name);m.diffuse_color=(*color,1);m.use_nodes=True
 b=m.node_tree.nodes.get('Principled BSDF');b.inputs['Base Color'].default_value=(*color,1);b.inputs['Roughness'].default_value=roughness;b.inputs['Metallic'].default_value=metallic
 return m

def box(name,xyz,size,color=(.7,.7,.7),bevel=.015):
 bpy.ops.mesh.primitive_cube_add(size=1,location=xyz);o=bpy.context.object;o.name=name;o.dimensions=size;bpy.ops.object.transform_apply(location=False,rotation=False,scale=True)
 o.data.materials.append(mat('Color '+str(color),color))
 if bevel>0:
  m=o.modifiers.new('Soft edges','BEVEL');m.width=min(bevel,min(size)/4);m.segments=3
 return o

def rod(name,a,b,r=.02,color=(.15,.15,.17)):
 a,b=Vector(a),Vector(b);d=b-a;bpy.ops.mesh.primitive_cylinder_add(vertices=16,radius=r,depth=d.length,location=(a+b)/2);o=bpy.context.object;o.name=name;o.rotation_euler=d.to_track_quat('Z','Y').to_euler();o.data.materials.append(mat('Color '+str(color),color))
 for p in o.data.polygons:p.use_smooth=True
 return o

def group(name,origin,yaw,build):
 before=set(bpy.data.objects);build();parts=set(bpy.data.objects)-before
 parent=bpy.data.objects.new(name,None);bpy.context.collection.objects.link(parent)
 for o in parts:o.parent=parent
 parent.location=origin;parent.rotation_euler.z=yaw
 return parent

def desk(name,origin,width=1.3,depth=.7,height=.75,yaw=0):
 def build():
  box(name+' top',(0,0,height-.025),(width,depth,.05),(.72,.7,.61))
  for x in [-width/2+.055,width/2-.055]:
   for y in [-depth/2+.055,depth/2-.055]:box(name+' leg',(x,y,(height-.05)/2),(.045,.045,height-.05),(.15,.17,.18),.008)
  box(name+' modesty',(0,depth/2-.055,height*.64),(width-.15,.035,height*.4),(.55,.57,.55))
  box(name+' mat',(0,-depth*.13,height+.003),(width*.45,depth*.52,.006),(.08,.13,.16),.002)
 return group(name,origin,yaw,build)

def monitor(name,origin,width=.48,height=.30,yaw=0):
 def build():
  box(name+' base',(0,0,.012),(width*.46,.19,.024),(.035,.04,.045))
  rod(name+' stand',(0,0,.02),(0,0,.19),.025)
  box(name+' housing',(0,0,.19+height/2),(width,.045,height),(.025,.03,.035))
  box(name+' screen',(0,-.024,.19+height/2),(width-.025,.003,height-.025),(.045,.06,.075),.001)
 return group(name,origin,yaw,build)

def chair(name,origin,yaw=0):
 def build():
  rod(name+' lift',(0,0,.08),(0,0,.45),.035)
  for i in range(5):
   a=i*math.tau/5;x,y=.30*math.cos(a),.30*math.sin(a);rod(name+' spoke',(0,0,.12),(x,y,.075),.018);rod(name+' caster',(x-.025,y,.035),(x+.025,y,.035),.035)
  box(name+' seat',(0,0,.46),(.47,.46,.08),(.055,.10,.16),.04)
  box(name+' back',(0,.205,.74),(.46,.08,.48),(.055,.10,.16),.04)
  for x in [-.27,.27]:
   rod(name+' arm support',(x,.12,.44),(x,.12,.65),.018);box(name+' arm',(x,0,.65),(.05,.32,.045),(.06,.065,.07))
 return group(name,origin,yaw,build)

def keyboard(name,origin,width=.42,yaw=0):
 def build():
  box(name+' base',(0,0,.01),(width,.15,.02),(.08,.085,.09),.007)
  for row in range(4):
   for col in range(12):box(name+' key',((col-5.5)*width/13,(row-1.5)*.032,.023),(width/15,.025,.008),(.16,.17,.18),.002)
 return group(name,origin,yaw,build)

def sofa(name,origin,width=1.5,yaw=0):
 def build():
  for x in [-width/2+.08,width/2-.08]:
   for y in [-.26,.26]:box(name+' foot',(x,y,.08),(.07,.07,.16),(.13,.12,.10))
  box(name+' base',(0,0,.26),(width,.70,.25),(.72,.70,.64),.06)
  box(name+' cushion',(0,-.035,.43),(width-.18,.58,.15),(.82,.8,.75),.06)
  box(name+' back',(0,.29,.66),(width,.18,.68),(.82,.8,.75),.07)
  for x in [-width/2+.06,width/2-.06]:box(name+' arm',(x,0,.57),(.15,.72,.3),(.82,.8,.75),.06)
 return group(name,origin,yaw,build)

def window_wall(name,origin,width=3,height=2.8,opening_width=1.25,sill=.8,opening_height=1.8,yaw=0):
 """Wall in local XZ plane; real opening centered in width; origin at floor center."""
 def build():
  side=(width-opening_width)/2
  for x in [-(opening_width+side)/2,(opening_width+side)/2]:box(name+' pier',(x,0,height/2),(side,.10,height),(.72,.71,.66))
  if sill>0:box(name+' below',(0,0,sill/2),(opening_width,.10,sill),(.72,.71,.66))
  top=height-sill-opening_height
  if top>0:box(name+' lintel',(0,0,height-top/2),(opening_width,.10,top),(.72,.71,.66))
  for x in [-opening_width/2,0,opening_width/2]:box(name+' mullion',(x,-.065,sill+opening_height/2),(.045,.065,opening_height),(.6,.58,.49),.005)
  for z in [sill,sill+opening_height*.55,sill+opening_height]:box(name+' rail',(0,-.065,z),(opening_width,.065,.045),(.6,.58,.49),.005)
  glass=box(name+' glass',(0,0,sill+opening_height/2),(opening_width-.05,.008,opening_height-.05),(.20,.23,.21),0)
  for i in range(16):box(name+' radiator fin',((i-7.5)*opening_width/18,-.18,sill*.45),(.04,.10,max(.1,sill*.65)),(.75,.74,.69),.01)
 return group(name,origin,yaw,build)

def whiteboard(name,origin,width=1.4,height=.8,yaw=0):
 def build():
  box(name+' frame',(0,0,0),(width,.04,height),(.18,.20,.20),.005);box(name+' white',(0,-.024,0),(width-.035,.008,height-.035),(.8,.8,.76),.002)
 return group(name,origin,yaw,build)
