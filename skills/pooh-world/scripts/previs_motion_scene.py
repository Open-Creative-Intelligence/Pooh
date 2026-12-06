"""World-space measurements for beat targets, walkable surfaces and clearance (Blender Z up)."""
import math
import re

import bpy
from mathutils import Vector
from mathutils.bvhtree import BVHTree

UP = Vector((0, 0, 1))
DOWN = -UP


def world(v):
    return Vector((v[0], -v[2], v[1]))


def flat(v):
    return Vector((v.x, v.y, 0))


def bounds(objects):
    corners = [o.matrix_world @ Vector(v) for o in objects if o.type == 'MESH' for v in o.bound_box]
    if not corners:
        raise ValueError('对象没有可测量的网格')
    return [Vector(f(p[i] for p in corners) for i in range(3)) for f in (min, max)]


def meshes(o):
    return [n for n in [o, *o.children_recursive] if n.type == 'MESH']


def legacy(o):
    return (bool(o.get('asset_label')) and re.search(r'\b(person|human|actor|runner|student)\b|人物|演员|行人', o.name + ' ' + str(o['asset_label']), re.I)
            and any(n.data.shape_keys for n in meshes(o)))


def is_ground(label):
    return bool(re.search(r'ground|floor|terrain|field surface|rolling fields|path|lane|road|stair|step|pavement|roof[ _-]*(?:apron|deck)|rooftop|地面|台阶|路面|地板|屋顶平台', label, re.I))


class Surface:
    def __init__(self, o, deps):
        self.obj = o
        self.lo, self.hi = bounds([o])
        self.inverse = o.matrix_world.inverted_safe()
        self.matrix = o.matrix_world.copy()
        self.tree = BVHTree.FromObject(o, deps)
        self.label = ' '.join(n.name for n in (o, o.parent) if n).lower()
        self.doorway = bool(re.search(r'gate|door|portal|entryway|doorway|门|入口', self.label))
        self.ground = is_ground(self.label)
        self.decor = bool(re.search(r'grass|flower|bush|tree|hedge|grass|foliage|树|草|花', self.label))

    def top(self, p, ceiling, support=False):
        if any(p[i] < self.lo[i]-1e-6 or p[i] > self.hi[i]+1e-6 for i in (0, 1)):
            return None
        origin = Vector((p.x, p.y, ceiling))
        point, norm, _, _ = self.tree.ray_cast(self.inverse @ origin, self.inverse.to_3x3() @ DOWN)
        if point is not None:
            normal = self.inverse.to_3x3().transposed() @ norm
            if support and normal.normalized().z < .55:
                return None
            return (self.matrix @ point).z
        return None

    def inside(self, p, tol):
        if any(p[i] <= self.lo[i]+tol or p[i] >= self.hi[i]-tol for i in range(3)):
            return False
        near, norm, _, _ = self.tree.find_nearest(self.inverse @ p)
        if near is None:
            return False
        q = self.matrix @ near
        if (p-q).length <= tol:
            return False
        # A single back-facing triangle on an open rooftop sheet has no interior.
        direction = self.inverse.to_3x3() @ Vector((.91, .217, .354))
        direction.normalize()
        def crossings(ray):
            origin = self.inverse @ p
            count = 0
            while count < 128:
                hit, _, _, _ = self.tree.ray_cast(origin, ray)
                if hit is None:
                    break
                count += 1
                origin = hit + ray * max(1.e-6, tol * .001)
            return count % 2 == 1
        return crossings(direction) and crossings(-direction)


class Set:
    def __init__(self, actor, h):
        self.h = h
        skip = set(meshes(actor))
        deps = bpy.context.evaluated_depsgraph_get()
        self.surfaces = [Surface(o, deps) for o in bpy.context.view_layer.objects
                         if o.type == 'MESH' and o not in skip and o.visible_get() and len(o.data.polygons)]
        self.by_obj = {s.obj:s for s in self.surfaces}
        self.ceiling = max((s.hi.z for s in self.surfaces), default=0)+2*h
        self.grounds = [s for s in self.surfaces if s.ground]
        # A set with no ground at all (a lone character from one picture): stand on a flat floor at the actor's soles.
        feet = [o for o in skip if (o.get('pooh_previs_part') or o.name.rsplit('__', 1)[-1]) in ('foot_L', 'foot_R')]
        low = [(o.matrix_world @ v.co).z for o in (feet or skip) for v in o.data.vertices]
        self.base = min(low) if low else 0.0
        self.solids = [s for s in self.surfaces if not s.ground and not s.decor]

    def floor(self, p, guess):
        # Restrict stairs/untagged supports to surfaces reachable from the preceding level.
        if not self.surfaces:
            return self.base
        ceiling = min(self.ceiling, guess+self.h*.48)
        z = [level for s in self.grounds if (level := s.top(p, ceiling, support=True)) is not None]
        if not z:
            z = [level for s in self.surfaces if not s.decor
                 and (level := s.top(p, ceiling, support=True)) is not None]
        return max(z) if z else None

    def target(self, ref, origin):
        if isinstance(ref, list):
            return world(ref), []
        if ref.get('here') or ref.get('ground'):
            return origin.copy(), []
        o = bpy.data.objects.get(ref['node'])
        if not o:
            raise ValueError('找不到动作目标 '+ref['node'])
        nodes = [self.by_obj[n] for n in meshes(o) if n in self.by_obj]
        lo, hi = bounds(meshes(o))
        return (world(ref['point']) if 'point' in ref else (lo+hi)*.5), nodes

    def obstacle(self, origin, target, nodes, beyond):
        h = self.h
        direction = flat(target-origin).normalized()
        if not direction.length: direction = flat(beyond-origin).normalized()
        if not direction.length: direction = Vector((0,1,0))
        distance = max(flat(target-origin).length, flat(beyond-origin).length, h)
        side = Vector((-direction.y,direction.x,0))
        # Search the actual coping nearest the route. A curved wall's box centre is often empty.
        best = None
        for offset in [0, .15, -.15, .35, -.35, .7, -.7, 1.2, -1.2]:
            count = min(480, max(32, math.ceil(distance/(.045*h))))
            hits = []
            for i in range(count+1):
                p = origin + direction*(distance+h)*i/count + side*offset*h
                top = max((z for s in nodes if (z:=s.top(p,self.ceiling)) is not None),default=None)
                if top is not None: hits.append((p,top))
                elif hits: break
            if hits:
                score = (abs(offset), (hits[len(hits)//2][0]-target).length)
                if best is None or score < best[0]: best = (score,hits)
        if best is None:
            raise ValueError('指定路线没有穿过可测量的障碍顶面')
        hits = best[1]
        near, far = hits[0][0],hits[-1][0]
        center=(near+far)*.5
        center.z=max(z for _,z in hits)
        return near-direction*.40*h,center,far+direction*.43*h,direction

    def grip(self, point, surfaces):
        best=None
        for s in surfaces:
            near,normal,_,_=s.tree.find_nearest(s.inverse @ point)
            if near is None:continue
            near=s.matrix @ near
            distance=(near-point).length
            if best is None or distance<best[0]:best=(distance,near)
        return best

    def approach(self, origin, surfaces, point=None):
        """Stop on the actor's side within arm's reach of the actual geometry."""
        nearest = self.grip(point if point is not None else origin + UP * (.55 * self.h), surfaces)
        if nearest is None:
            raise ValueError('目标没有可接近的表面')
        toward = flat(nearest[1] - origin)
        reach = .28 * self.h
        if toward.length <= reach:
            return origin.copy()
        return origin + toward.normalized() * (toward.length - reach)

    def clear_reach(self, shoulder, goal):
        """Keep a free hand on the near side of surfaces along its reach."""
        delta = goal - shoulder
        reach = delta.length
        if reach < self.h * 1e-5:
            return goal
        direction = delta / reach
        margin = .04 * self.h
        far = goal + direction * margin
        for surface in self.solids:
            if any(max(shoulder[k], far[k]) < surface.lo[k] or
                   min(shoulder[k], far[k]) > surface.hi[k] for k in range(3)):
                continue
            start = surface.inverse @ shoulder
            ray = surface.inverse @ far - start
            hit, _, _, _ = surface.tree.ray_cast(start, ray.normalized(), ray.length)
            if hit is not None:
                distance = (surface.matrix @ hit - shoulder).dot(direction)
                reach = min(reach, max(0, distance - margin))
        return shoulder + direction * reach

    def walking_path(self, start, end):
        """Find a clear route for the second take, sampling the width of the person."""
        h=self.h
        def clear(a,b):
            direction=flat(b-a)
            n=max(1,min(400,math.ceil(direction.length/(h*.12))))
            side=Vector((direction.y,-direction.x,0)).normalized()
            for i in range(n+1):
                p=a.lerp(b,i/n)
                for w in (-.12,0,.12):
                    q=p+side*w*h;floor=self.floor(q,p.z)
                    if floor is None:return False
                    for s in self.solids:
                        top=s.top(q,self.ceiling)
                        if top is not None and s.lo.z < floor+h*.95 and top>floor+h*.12:return False
            return True
        if clear(start,end):return [start,end]
        delta=flat(end-start);side=Vector((delta.y,-delta.x,0)).normalized()
        for distance in (.35,.60,1,1.5,2,3):
            for sign in (-1,1):
                offset=side*distance*sign*h
                dogleg=[start,start+offset,end+offset,end]
                if all(clear(a,b) for a,b in zip(dogleg,dogleg[1:])):return dogleg
                for fraction in (.5,.7,.3):
                    via=start.lerp(end,fraction)+offset
                    if clear(start,via) and clear(via,end):return [start,via,end]
        return [start,end]

    def passage(self, origin, target, nodes):
        if not nodes: return target
        lo,hi = bounds([s.obj for s in nodes])
        axis = Vector((1,0,0)) if hi.x-lo.x >= hi.y-lo.y else Vector((0,1,0))
        forward=Vector((-axis.y,axis.x,0))
        if forward.dot(target-origin)<0: forward.negate()
        # A closed gate may leave a walkable gap beside the leaf, between the piers.
        piers=[s for s in self.solids if re.search(r'pier|gatepost|门柱',s.label) and (flat((s.lo+s.hi)*.5-target)).length<3*self.h]
        left=max((s.hi.dot(axis) for s in piers if s.hi.dot(axis)<target.dot(axis)),default=lo.dot(axis))
        right=min((s.lo.dot(axis) for s in piers if s.lo.dot(axis)>target.dot(axis)),default=hi.dot(axis))
        def openings():
            for steps in range(18):
                for sign in ((-1,1) if steps else (0,)):
                    p=target+axis*sign*steps*.14*self.h
                    if left+.12*self.h<p.dot(axis)<right-.12*self.h:yield p

        def columns(p):
            return [p+axis*w*self.h+forward*d*self.h for w in (-.12,0,.12) for d in (-.12,0,.12)]

        for p in openings():
            if all(s.top(q,self.ceiling) is None for q in columns(p) for s in self.solids):
                return p+forward*.55*self.h

        # A lintel or arch covers the doorway in a top-down ray. Check just the
        # runner's swept height before declaring this opening impassable.
        for p in openings():
            clear=True
            for q in columns(p):
                floor=self.floor(q,origin.z)
                if floor is None:
                    clear=False
                    break
                q.z=floor+.035*self.h
                for s in self.solids:
                    if q.x<s.lo.x or q.x>s.hi.x or q.y<s.lo.y or q.y>s.hi.y:continue
                    hit,_,_,_=s.tree.ray_cast(s.inverse@q,s.inverse.to_3x3()@UP)
                    if s.inside(q,.003*self.h) or (hit is not None and (s.matrix@hit).z<floor+1.04*self.h):
                        clear=False
                        break
                if not clear:break
            if clear:return p+forward*.55*self.h
        raise ValueError('门口没有足够宽的通道')


