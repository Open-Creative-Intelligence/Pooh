"""Blender mesh-interior witnesses for a single evaluated previs frame."""
from collections import Counter
import numpy as np
from mathutils import Vector
from mathutils.bvhtree import BVHTree


def _adjacent(a, b):
    """The wooden rig's touching joints and the two surface marks are intentional."""
    if not a or not b or a.endswith('_bar') or b.endswith('_bar'):
        return True
    neighbours = [{'hips', 'chest'}, {'head', 'chest'}]
    for side in ('L', 'R'):
        for chain in (['chest', 'upper_arm', 'forearm', 'hand'], ['hips', 'thigh', 'shin', 'foot']):
            names = [chain[0], *(x+'_'+side for x in chain[1:])]
            neighbours.extend({x, y} for x, y in zip(names, names[1:]))
    return {a, b} in neighbours


class FrameMesh:
    def __init__(self, obj, deps, owner, subject, part):
        self.obj = obj.evaluated_get(deps)
        self.name = obj.name
        self.owner, self.subject, self.part = owner, subject, part
        self.matrix = np.asarray(self.obj.matrix_world)
        corners = self.to_world(np.asarray(self.obj.bound_box))
        self.lo, self.hi = corners.min(0), corners.max(0)
        self.tree = None
        self.ready = False

    def to_world(self, points):
        return points @ self.matrix[:3,:3].T + self.matrix[:3,3]

    def build(self):
        if self.ready:
            return
        self.ready = True
        mesh = self.obj.to_mesh()
        if mesh is None:
            return
        try:
            if not mesh.polygons:
                return
            flat = np.empty(3*len(mesh.vertices), dtype='float32')
            mesh.vertices.foreach_get('co', flat)
            local = flat.reshape(-1,3)
            self.local_min,self.local_max=local.min(axis=0),local.max(axis=0)
            basis=self.matrix[:3,:3]
            self.world_to_local=np.linalg.inv(basis) if abs(np.linalg.det(basis))>1e-15 else None
            vertices = self.to_world(local)
            mesh.calc_loop_triangles()
            tri = np.empty(3*len(mesh.loop_triangles), dtype='int32')
            mesh.loop_triangles.foreach_get('vertices', tri)
            triangles = tri.reshape(-1,3)
            if not len(triangles):
                return
            self.tree = BVHTree.FromPolygons(vertices.tolist(), triangles.tolist(), all_triangles=True)
            self.solid_triangles = vertices[triangles] if len(triangles)<=2048 else None
            edges = Counter(edge for face in mesh.polygons for edge in face.edge_keys)
            self.closed = all(n == 2 for n in edges.values())
            verts = vertices[np.linspace(0,len(vertices)-1,min(24,len(vertices)),dtype=int)]
            faces = triangles[np.linspace(0,len(triangles)-1,min(16,len(triangles)),dtype=int)]
            self.samples = np.concatenate((verts,vertices[faces].mean(axis=1)))
        finally:
            self.obj.to_mesh_clear()


_RAYS = [Vector((.8731,.3473,.3431)).normalized(), Vector((-.3312,.8121,.4813)).normalized()]


def _inside(mesh, point, epsilon):
    # The signed solid angle is invariant to object rotation, including a thin inclined
    # floor. Nearly tangent float32 BVH rays can otherwise count the same surface twice.
    if mesh.solid_triangles is not None:
        vectors = mesh.solid_triangles - np.asarray(point)
        a,b,c = vectors[:,0],vectors[:,1],vectors[:,2]
        la,lb,lc = (np.linalg.norm(v,axis=1) for v in (a,b,c))
        dot = lambda x,y: np.einsum('ij,ij->i',x,y)
        divisor = la*lb*lc + dot(a,b)*lc + dot(b,c)*la + dot(c,a)*lb
        winding = np.arctan2(dot(a,np.cross(b,c)),divisor).sum()/(2*np.pi)
        return bool(abs(winding)>.75)
    # Large meshes use BVH. An interior witness must agree on both half-lines of
    # two directions. Advance off each surface by a resolvable normal distance.
    resolution=max(epsilon,float(np.abs(point).max()+1)*4*np.finfo(np.float32).eps)
    for direction in (*_RAYS,*(-v for v in _RAYS)):
        origin = point
        count = 0
        previous = -np.inf
        for _ in range(96):
            hit, normal, _, _ = mesh.tree.ray_cast(origin, direction)
            if hit is None:
                break
            distance = (hit-point).dot(direction)
            if distance>previous+resolution:
                count += 1
            previous = distance
            origin = hit + direction*(resolution/max(.05,abs(direction.dot(normal))))
        else:
            return False
        if count % 2 == 0:
            return False
    return True


def _depth(a, b, epsilon):
    if not b.closed:
        return 0.
    samples = a.samples[np.all((a.samples > b.lo+epsilon) & (a.samples < b.hi-epsilon),axis=1)]
    if b.world_to_local is not None and len(samples):
        local=(samples-b.matrix[:3,3])@b.world_to_local.T
        samples=samples[np.all((local>b.local_min)&(local<b.local_max),axis=1)]
    best = 0.
    for xyz in samples:
        p = Vector(xyz)
        near, _, _, distance = b.tree.find_nearest(p)
        if near is not None and distance > max(epsilon,best) and _inside(b,p,epsilon):
            best = distance
    return best


def interior_depth(a, b, epsilon, target):
    """Return an interior witness in world units; both evaluated BVHs must be built."""
    depth = max(_depth(a, b, epsilon), _depth(b, a, epsilon))
    if a.closed and b.closed and depth <= target:
        # Coincident or aligned boxes can share boundary vertices while their interiors overlap.
        p = Vector((np.maximum(a.lo, b.lo) + np.minimum(a.hi, b.hi)) / 2)
        da = a.tree.find_nearest(p)[3]
        db = b.tree.find_nearest(p)[3]
        if (da is not None and db is not None and min(da, db) > epsilon
                and _inside(a, p, epsilon) and _inside(b, p, epsilon)):
            depth = max(depth, min(da, db))
    return depth


def depth_in_solid(part, solid, epsilon, target):
    """Distance inside the SET from a witnessed point of the actor, in scene units."""
    depth = _depth(part, solid, epsilon)
    if depth <= target and part.closed and solid.closed:
        point = Vector((np.maximum(part.lo, solid.lo) + np.minimum(part.hi, solid.hi)) / 2)
        distance = solid.tree.find_nearest(point)[3]
        if (distance is not None and distance > max(epsilon, depth)
                and _inside(part, point, epsilon) and _inside(solid, point, epsilon)):
            depth = distance
    return depth


def check(meshes, threshold=.02):
    """Every candidate actor/set, actor/actor and nonadjacent tagged human part is considered."""
    if not meshes:
        return {'flags':[], 'surface_only':[], 'tested_bounds':0}
    lows = np.asarray([o.lo for o in meshes])
    highs = np.asarray([o.hi for o in meshes])
    size = {}
    for name in {o.owner for o in meshes if o.subject}:
        mask = np.asarray([o.owner==name for o in meshes])
        size[name] = float(np.max(highs[mask].max(0)-lows[mask].min(0)))
    flags = []
    surfaces = set()
    tested = 0
    for i, a in enumerate(meshes):
        if not a.subject or a.part in ('head_bar','chest_bar'):
            continue
        overlaps = np.flatnonzero(np.all((highs>a.lo)&(lows<a.hi),axis=1))
        for j in overlaps:
            b = meshes[j]
            if b.part in ('head_bar','chest_bar') or (b.subject and j<=i):
                continue
            if b.owner==a.owner and _adjacent(a.part,b.part):
                continue
            scale = min(size[a.owner], size[b.owner]) if b.subject else size[a.owner]
            if scale <= 1e-8:
                continue
            epsilon = max(scale*1e-6,1e-9)
            depth_bounds = np.minimum(a.hi,b.hi)-np.maximum(a.lo,b.lo)
            if np.min(depth_bounds)<=epsilon:
                continue
            tested += 1
            a.build();b.build()
            if a.tree is None or b.tree is None:
                continue
            depth = interior_depth(a,b,epsilon,threshold*scale)
            kind = 'self' if a.owner==b.owner else ('between_subjects' if b.subject else 'with_set')
            if depth/scale>=threshold:
                flags.append({'a':a.name,'b':b.name,'owner_a':a.owner,'owner_b':b.owner,
                              'kind':kind,'depth_units':round(depth,7),'subject_extent':round(scale,7),
                              'depth_over_extent':round(depth/scale,5)})
            elif not depth and a.tree.overlap(b.tree):
                surfaces.add((a.owner,b.owner,kind))
    flags.sort(key=lambda row:-row['depth_over_extent'])
    return {'flags':flags,'surface_only':[list(x) for x in sorted(surfaces)],'tested_bounds':tested}
