"""Validate user-picked image/video-frame evidence without inferring 3D identity."""
import math


def validate_placement(value, version):
    if not isinstance(version, str) or not version or not isinstance(value, dict) or value.get('scene_version') != version:
        raise ValueError('细节放置属于旧场景版本，请重新放置')
    if value.get('intent') not in ('refine', 'add') or value.get('method') not in ('surface_hit', 'screen_ray'):
        raise ValueError('细节放置方式无效')
    def vector(key, length, low=-1e9, high=1e9):
        v = value.get(key)
        if not isinstance(v, list) or len(v) != length or not all(type(x) in (int,float) and math.isfinite(x) and low <= x <= high for x in v):
            raise ValueError('细节放置坐标无效')
        return v[:]
    result = {'scene_version': version, 'intent': value['intent'], 'method': value['method'],
              'screen': vector('screen', 2, 0, 1), 'ray_origin': vector('ray_origin', 3),
              'ray_direction': vector('ray_direction', 3, -1, 1),
              'coordinate_system': 'glTF world Y-up; Blender (x, -z, y)',
              'status': 'user_placement_hint_not_reconstruction'}
    if not .99 <= sum(x*x for x in result['ray_direction']) <= 1.01:
        raise ValueError('细节放置方向无效')
    if value['method'] == 'surface_hit':
        result['point'] = vector('point', 3)
        x,y,z = result['point']; result['blender_point'] = [x,-z,y]
        obj = value.get('object')
        if not isinstance(obj, dict): raise ValueError('细节放置缺少目标对象')
        result['object'] = {}
        for key in ('id', 'name', 'blender_name'):
            text = obj.get(key)
            if not isinstance(text, str) or not text or len(text) > 500: raise ValueError('目标对象无效')
            result['object'][key] = text
    elif value['intent'] == 'refine':
        raise ValueError('修改已有物体需要命中该物体，请重新放置')
    time = value.get('scene_time_seconds')
    if time is not None:
        if type(time) not in (int,float) or not math.isfinite(time) or not 0 <= time <= 1e7:
            raise ValueError('细节放置时间无效')
        result['scene_time_seconds'] = time
    return result


def validate_regions(regions, references, *, version=None):
    if not isinstance(regions, list) or len(regions) > 8:
        raise ValueError('每次最多加入 8 个参考区域')
    clean = []
    for region in regions:
        if not isinstance(region, dict) or region.get('reference_id') not in references:
            raise ValueError('参考区域必须来自当前项目的图片')
        box = region.get('bbox')
        if not isinstance(box, list) or len(box) != 4 or not all(type(v) in (int,float) and math.isfinite(v) and 0 <= v <= 1 for v in box) or not (box[0] < box[2] and box[1] < box[3]):
            raise ValueError('参考区域坐标无效')
        text = {}
        for key in ('target', 'note'):
            value = region.get(key, '')
            if not isinstance(value, str) or len(value) > 500: raise ValueError('参考说明最多 500 字')
            text[key] = value.strip()
        ref = references[region['reference_id']]
        item = {'reference_id': ref['id'], 'bbox': box[:], **text,
                'coordinate_system': 'normalized_image_xyxy', 'association_status': 'user_provided_not_geometrically_verified'}
        if ref.get('source_video'): item['source_video'] = dict(ref['source_video'])
        if 'placement' in region:
            item['placement'] = validate_placement(region['placement'], version)
        clean.append(item)
    return clean
