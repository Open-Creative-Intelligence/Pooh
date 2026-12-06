"""Deterministic local mesh sculpt strokes for background Blender.
This deforms actual vertices; it is not screen-space image editing or a full UI sculpt brush engine.
"""
import math
import bpy
import bmesh
from mathutils import Vector


def apply(object_name, center, radius, strength, operation='inflate', iterations=1):
    obj=bpy.data.objects.get(object_name)
    if obj is None or obj.type!='MESH':raise ValueError('Choose an existing mesh')
    if obj.name=='reference' or obj.get('evidence_backed'):raise ValueError('Sculpt modeled assets, not the source reference layer')
    if operation not in ('inflate','smooth','crease'):raise ValueError('Choose inflate, smooth or crease')
    if len(center)!=3 or not all(math.isfinite(v) for v in center) or not math.isfinite(radius) or radius<=0 or not math.isfinite(strength) or abs(strength)>radius*.25:
        raise ValueError('Use finite world center/radius and |strength| <= radius/4')
    if not isinstance(iterations,int) or not 1<=iterations<=10:raise ValueError('Use 1–10 iterations')
    obj.data=obj.data.copy();bm=bmesh.new();bm.from_mesh(obj.data);bm.normal_update()
    world=obj.matrix_world;inv=world.inverted().to_3x3();normalmat=world.to_3x3().inverted().transposed();center=Vector(center)
    affected=0
    for _ in range(iterations):
        updates=[]
        for v in bm.verts:
            p=world@v.co;distance=(p-center).length
            if distance>=radius:continue
            weight=(1-(distance/radius)**2)**2
            if operation=='smooth':
                neighbors=[e.other_vert(v).co for e in v.link_edges]
                if not neighbors:continue
                mean=sum(neighbors,Vector())/len(neighbors)
                delta=(mean-v.co)*min(1,abs(strength)/radius)*weight
            else:
                normal=(normalmat@v.normal).normalized()
                displacement=normal*(strength*weight)
                if operation=='crease':
                    tangent=center-p; tangent-=normal*tangent.dot(normal)
                    displacement=-normal*(abs(strength)*weight)+tangent*(abs(strength)/radius*weight)
                delta=inv@displacement
            updates.append((v,v.co+delta))
        for v,co in updates:v.co=co
        affected=max(affected,len(updates));bm.normal_update()
    if not affected:bm.free();raise ValueError('Stroke hits no vertices; inspect coordinates or increase local mesh density')
    bm.to_mesh(obj.data);bm.free();obj.data.update()
    obj['last_sculpt_operation']=operation;obj['last_sculpt_affected_vertices']=affected
