"""Check the saved Blender timeline for closed-body penetration between distinct previs people."""
from itertools import groupby
import json
from pathlib import Path
import sys

import bpy

sys.path.insert(0, str(Path(__file__).resolve().parent))
from previs_intersections import FrameMesh, check


def audit(scene):
    roots = {obj.name: obj for obj in scene.objects if obj.get('pooh_actor')}
    parts = []
    for obj in scene.objects:
        if obj.type != 'MESH':
            continue
        part = obj.get('pooh_previs_part') or obj.name.rsplit('__', 1)[-1]
        if part not in ('chest', 'hips', 'head'):
            continue
        parent = obj
        while parent and parent.name not in roots:
            parent = parent.parent
        if parent:
            parts.append((obj, parent.name, part))
    labels = {name: root.get('asset_label') or name for name, root in roots.items()}
    supported = {owner for _, owner, _ in parts}
    result = {'unverified': [labels[n] for n in sorted(roots.keys() - supported)], 'issues': []}
    if len(supported) < 2:
        return result
    hits = {}
    for frame in range(scene.frame_start, scene.frame_end + 1):
        scene.frame_set(frame)
        deps = bpy.context.evaluated_depsgraph_get()
        meshes = [FrameMesh(obj, deps, owner, True, part) for obj, owner, part in parts
                  if not obj.hide_render]
        for flag in check(meshes)['flags']:
            if flag['kind'] != 'between_subjects':
                continue
            pair = tuple(sorted((flag['owner_a'], flag['owner_b'])))
            frames = hits.setdefault(pair, {})
            if frame not in frames or flag['depth_over_extent'] > frames[frame]['depth_over_extent']:
                frames[frame] = flag
    fps = scene.render.fps / scene.render.fps_base
    for pair, frames in hits.items():
        worst = max(frames, key=lambda f: frames[f]['depth_over_extent'])
        ranges = []
        for _, group in groupby(enumerate(frames), lambda item: item[1] - item[0]):
            interval = [frame for _, frame in group]
            ranges.append([interval[0], interval[-1]])
        names = [labels[n] for n in pair]
        seconds = (worst - scene.frame_start) / fps
        witness = frames[worst]
        result['issues'].append({'type': 'actor_core_penetration', 'objects': names, 'roots': pair,
            'frame_ranges': ranges, 'count_frames': len(frames), 'worst_frame': worst,
            'timeline_seconds': seconds, 'witness': witness,
            'text': f'「{names[0]}」和「{names[1]}」头部或躯干穿模，共 {len(frames)} 帧，最深处在白模时间轴 {seconds:.2f} 秒（第 {worst} 帧）。'})
    result['issues'].sort(key=lambda row: -row['witness']['depth_over_extent'])
    return result


if __name__ == '__main__':
    Path(sys.argv[-1]).write_text(json.dumps(audit(bpy.context.scene), ensure_ascii=False))
