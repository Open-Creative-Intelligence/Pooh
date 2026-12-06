"""Sample primary-photo colors onto editable Blender material slots."""

from collections import defaultdict
import colorsys
import json
import uuid

import numpy as np


REPORT = 'reference-materials.json'
MATERIAL_TAG = 'pooh_reference_material'
SURFACES = {'MESH', 'CURVE', 'SURFACE', 'FONT'}


def representative(samples):
    """Prefer the dominant hue in the middle of the observed brightness range."""
    colors = np.asarray(samples, dtype=float).reshape(-1, 3) / 255
    if len(colors) >= 8:
        hsv = np.array([colorsys.rgb_to_hsv(*rgb) for rgb in colors])
        bins = np.where(hsv[:, 1] < .13, 12, np.floor(hsv[:, 0] * 12 + .5) % 12).astype(int)
        mode = np.bincount(bins, minlength=13).argmax()
        close = bins == mode
        if mode < 12:
            close |= (bins < 12) & (np.minimum(abs(bins - mode), 12 - abs(bins - mode)) == 1)
        if close.sum() >= 5:
            colors = colors[close]
        brightness = colors @ [.2126, .7152, .0722]
        low, high = np.quantile(brightness, [.3, .85])
        colors = colors[(brightness >= low) & (brightness <= high)]
    return tuple(np.median(colors, axis=0))


def distinguish(color, background):
    if background is None or np.linalg.norm(np.subtract(color, background)) > .16:
        return color
    hue, saturation, value = colorsys.rgb_to_hsv(*color)
    nearby = max(background)
    offset = .08 if value >= nearby else -.08
    if not 0 <= value + offset <= 1:
        offset = -offset
    return colorsys.hsv_to_rgb(hue, saturation, value + offset)


def linear(value):
    return value / 12.92 if value <= .04045 else ((value + .055) / 1.055) ** 2.4


def srgb(value):
    return 12.92 * value if value <= .0031308 else 1.055 * value ** (1 / 2.4) - .055


def interior(box):
    if hasattr(box, 'to_list'):
        box = box.to_list()
    if not isinstance(box, (list, tuple)) or len(box) != 4:
        return None
    if not all(isinstance(v, (int, float)) and np.isfinite(v) and 0 <= v <= 1 for v in box):
        return None
    return tuple(box) if box[0] < box[2] and box[1] < box[3] else None


def image_patch(image, box):
    height, width, _ = image.shape
    x0, y0, x1, y1 = box
    left, top = int(x0 * width), int(y0 * height)
    right, bottom = min(width, int(np.ceil(x1 * width))), min(height, int(np.ceil(y1 * height)))
    step = max(1, int(np.sqrt((right - left) * (bottom - top) / 4096)))
    crop = image[top:bottom:step, left:right:step]
    return crop[crop[..., 3] > 240, :3]


def surrounding(image, box):
    x0, y0, x1, y1 = box
    dx, dy = (x1 - x0) * .2, (y1 - y0) * .2
    edges = [(max(0, x0 - dx), y0, x0, y1), (x1, y0, min(1, x1 + dx), y1),
             (x0, max(0, y0 - dy), x1, y0), (x0, y1, x1, min(1, y1 + dy))]
    colors = [image_patch(image, edge) for edge in edges if interior(edge)]
    if colors and any(len(part) for part in colors):
        return representative(np.concatenate(colors))
    return None


def ignored(obj):
    return (obj.hide_render or obj.name == 'reference' or
            obj.get('pooh_previs_part') in {'head_bar', 'chest_bar'})


def source_camera(scene, settings):
    paths = [settings['photo'], *settings.get('registered_images', [])]
    cameras = {obj.get('pooh_source_image'): obj for obj in scene.objects
               if obj.type == 'CAMERA' and obj.data.type == 'PERSP' and obj.get('pooh_source') == 'image'}
    return next((cameras[path] for path in paths if path in cameras), None)


def projected_samples(scene, camera, objects, image):
    """Associate visible pixels with the first surface hit, refining tiny projected parts."""
    import bpy
    from mathutils import Vector
    from spatial_harness.blender.source_cameras import _intrinsics

    size = _intrinsics(camera)
    width, height = size['width'], size['height']
    fx, fy = size['fx'] / width, size['fy'] / height
    cx, cy = size['cx'] / width, size['cy'] / height
    h, w, _ = image.shape
    if (not fx or not fy) or abs((w / h) / (width / height) - 1) > .04:
        return {}, {}
    graph = bpy.context.evaluated_depsgraph_get()
    frame = camera.matrix_world.to_quaternion()
    origin = camera.matrix_world.translation
    world_to_camera = frame.inverted()
    objects = set(objects)
    matrices = {obj: obj.evaluated_get(graph) for obj in objects}
    slots = {obj: obj.data.polygons for obj in matrices.values() if obj.type == 'MESH'}
    seen = defaultdict(set)
    hits = {}

    def surface_at(x, y):
        if image[y, x, 3] <= 240:
            return None
        direction = frame @ Vector((((x + .5) / w - cx) / fx, (cy - (y + .5) / h) / fy, -1)).normalized()
        start = origin
        for _ in range(6):
            hit, position, _, polygon, obj, _ = scene.ray_cast(graph, start, direction, distance=camera.data.clip_end)
            if not hit:
                return None
            if not ignored(obj):
                break
            start = position + direction * max(1e-5, (position - origin).length * 1e-5)
        else:
            return None
        if obj not in objects:
            return None
        polygons = slots.get(matrices[obj])
        if len(obj.material_slots) <= 1:
            slot = 0
        elif polygons is not None and 0 <= polygon < len(polygons):
            slot = polygons[polygon].material_index
        else:
            return None
        return obj, slot

    def probe(x, y, expected=None):
        pixel = (x, y)
        if pixel not in hits:
            hits[pixel] = surface_at(x, y)
        surface = hits[pixel]
        if surface and (expected is None or surface[0] == expected):
            seen[surface].add(pixel)

    stride = max(1, int(np.ceil(max(w, h) / 144)))
    for y in range(stride // 2, h, stride):
        for x in range(stride // 2, w, stride):
            probe(x, y)

    bounds = {}
    for obj, evaluated in matrices.items():
        points = [world_to_camera @ (evaluated.matrix_world @ Vector(corner) - origin)
                  for corner in evaluated.bound_box]
        if any(p.z >= -camera.data.clip_start for p in points):
            continue
        xs = [max(0, min(1, cx - fx * p.x / p.z)) for p in points]
        ys = [max(0, min(1, cy + fy * p.y / p.z)) for p in points]
        box = interior((min(xs), min(ys), max(xs), max(ys)))
        if not box:
            continue
        bounds[obj] = box
        if all(len(seen.get((obj, slot), ())) >= 12 for slot in range(max(1, len(obj.material_slots)))):
            continue
        x0, y0, x1, y1 = box
        xs = {min(w - 1, int((x0 + (x1-x0) * (i+.5)/9) * w)) for i in range(9)}
        ys = {min(h - 1, int((y0 + (y1-y0) * (i+.5)/9) * h)) for i in range(9)}
        for y in ys:
            for x in xs:
                probe(x, y, obj)
    return {key: np.array([image[y, x, :3] for x, y in sorted(coords)]) for key, coords in seen.items()}, bounds


def principled(material):
    if material and material.use_nodes:
        return next((node for node in material.node_tree.nodes if node.type == 'BSDF_PRINCIPLED'), None)
    return None


def write_color(obj, slot, color, *, sampled=True):
    import bpy

    previous = obj.material_slots[slot].material if slot < len(obj.material_slots) else None
    material = previous.copy() if previous else bpy.data.materials.new('Reference Material')
    if previous:
        material.name = 'Reference Material'
    material.use_nodes = True
    node = principled(material)
    if node is None:
        node = material.node_tree.nodes.new('ShaderNodeBsdfPrincipled')
        output = next((n for n in material.node_tree.nodes if n.type == 'OUTPUT_MATERIAL'), None)
        if output is None:
            output = material.node_tree.nodes.new('ShaderNodeOutputMaterial')
        material.node_tree.links.new(node.outputs['BSDF'], output.inputs['Surface'])
    base = node.inputs['Base Color']
    for link in tuple(base.links):
        material.node_tree.links.remove(link)
    base.default_value = (*map(linear, color), base.default_value[3])
    material.diffuse_color = base.default_value
    material[MATERIAL_TAG] = 'sampled' if sampled else 'override'
    if not obj.material_slots:
        if obj.data.users > 1:
            obj.data = obj.data.copy()
        obj.data.materials.append(material)
    obj.material_slots[slot].link = 'OBJECT'
    obj.material_slots[slot].material = material


def describe(obj, slot, material, source, **fields):
    if not obj.get('spatial_id'):
        obj['spatial_id'] = uuid.uuid4().hex
    node = principled(material)
    base = node.inputs['Base Color'].default_value if node else material.diffuse_color
    return {'object_id': obj['spatial_id'], 'object': obj.name, 'slot': slot,
            'base_color_srgb': [round(float(srgb(v)), 6) for v in base[:3]], 'source': source, **fields}


def apply(root, settings, *, allowed=None, override=None):
    import bpy

    report = root / 'work' / REPORT
    previous = json.loads(report.read_text()) if report.is_file() else {}
    saved = {(row['object_id'], row['slot']): row for row in previous.get('materials', [])}
    scene = bpy.context.scene
    meshes = [obj for obj in scene.objects if obj.type in SURFACES and not ignored(obj)]
    original_ids = {row['object']: row['object_id'] for row in saved.values()}
    meshes.sort(key=lambda obj: obj.name not in original_ids)
    used_ids = set()
    for obj in meshes:
        object_id = obj.get('spatial_id')
        if object_id and object_id in used_ids:
            object_id = obj['spatial_id'] = uuid.uuid4().hex
        if object_id:
            used_ids.add(object_id)
    rows, missing, pending = [], [], []
    for obj in meshes:
        for slot in range(max(1, len(obj.material_slots))):
            material = obj.material_slots[slot].material if obj.material_slots else None
            last = saved.get((obj.get('spatial_id'), slot))
            can_edit = allowed is None or obj.name in allowed
            if override and obj.get('spatial_id') == override['object_id'] and slot == override['slot']:
                write_color(obj, slot, override['color'], sampled=False)
                material = obj.material_slots[slot].material
                rows.append(describe(obj, slot, material, 'override'))
            elif material and (last or material.get(MATERIAL_TAG)):
                metadata = {key: last[key] for key in ('primary_id', 'samples', 'contrast_adjusted') if last and key in last}
                row = describe(obj, slot, material, last['source'] if last else 'inherited', **metadata)
                if last and row['base_color_srgb'] != last['base_color_srgb']:
                    row = describe(obj, slot, material, 'override')
                rows.append(row)
            elif settings and can_edit and not override:
                pending.append((obj, slot))
    if override and not any(row['object_id'] == override['object_id'] and row['slot'] == override['slot']
                            and row['source'] == 'override' for row in rows):
        raise ValueError('The selected object or material slot is unavailable.')

    if pending:
        with np.load(root / settings['pixels'], allow_pickle=False) as source:
            image = source['pixels']
        sampled, bounds = {}, {}
        camera = source_camera(scene, settings)
        if camera:
            frame, subframe = scene.frame_current, scene.frame_subframe
            try:
                scene.frame_set(scene.frame_start)
                sampled, bounds = projected_samples(scene, camera, {obj for obj, _ in pending}, image)
            finally:
                scene.frame_set(frame, subframe=subframe)
        for obj, slot in pending:
            material = obj.material_slots[slot].material if obj.material_slots else None
            node = principled(material)
            if node and node.inputs['Base Color'].is_linked:
                missing.append({'object': obj.name, 'slot': slot, 'reason': 'authored_texture'})
                continue
            regions = obj.get('pooh_reference_regions') or {}
            region = interior(regions.get(str(slot))) if hasattr(regions, 'get') else None
            colors = image_patch(image, region) if region else sampled.get((obj, slot), ())
            if not len(colors):
                missing.append({'object': obj.name, 'slot': slot, 'reason': 'no_visible_evidence'})
                continue
            color = representative(colors)
            box = bounds.get(obj)
            small = box and (box[2] - box[0]) * (box[3] - box[1]) < .012
            adjusted = distinguish(color, surrounding(image, box)) if small else color
            write_color(obj, slot, adjusted)
            rows.append(describe(obj, slot, obj.material_slots[slot].material, 'region' if region else 'projection',
                                 primary_id=settings['primary_id'], samples=len(colors), contrast_adjusted=color != adjusted))

    result = {'materials': rows, 'unmatched': missing}
    if rows or missing or previous:
        report.write_text(json.dumps(result, ensure_ascii=False, indent=2))
    return result
