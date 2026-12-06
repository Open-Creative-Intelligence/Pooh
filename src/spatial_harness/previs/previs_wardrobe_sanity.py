"""Detect overlapping meshes with no moving transform, morph or weighted joint in a person's clip."""
from functools import lru_cache

import numpy as np


BODY = {'head', 'chest', 'hips', *(f'{part}_{side}' for side in 'LR'
        for part in ('upper_arm', 'forearm', 'hand', 'thigh', 'shin', 'foot'))}


def varying_paths(clip, accessor):
    moving = set()
    for channel in clip['channels']:
        target = channel['target']
        if 'node' not in target:
            continue
        sampler = clip['samplers'][channel['sampler']]
        times = accessor(sampler['input'])
        if len(times) < 2:
            continue
        values = accessor(sampler['output']).reshape(len(times), -1)
        cubic = sampler.get('interpolation') == 'CUBICSPLINE'
        if cubic:
            incoming, values, outgoing = np.split(values, 3, axis=1)
            if np.any(np.abs(incoming[1:]) > 1e-7) or np.any(np.abs(outgoing[:-1]) > 1e-7):
                moving.add((target['node'], target['path']))
                continue
        if target['path'] == 'rotation':
            values = np.where((values @ values[0])[:, None] < 0, -values, values)
        if np.any(np.abs(values - values[0]) > 1e-7):
            moving.add((target['node'], target['path']))
    return moving


def stationary_wardrobe(doc, accessor, matrix):
    nodes = doc['nodes']
    if not doc.get('animations') or not any(n.get('extras', {}).get('pooh_actor') for n in nodes):
        return []
    chains, boxes, actors, anatomy = {}, {}, set(), {}
    def walk(i, ancestors, world):
        n = nodes[i]
        world = world @ matrix(n)
        chain = chains[i] = (i, *ancestors)
        if n.get('extras', {}).get('pooh_actor'):
            actors.add(i)
        # Only an actor hierarchy or a detached part explicitly tagged by the modeller
        # can supply wardrobe. A nearby mesh under a separate set asset belongs to that asset.
        owner = next((p for p in chain if p in actors), None)
        tagged = n.get('extras', {}).get('pooh_previs_part')
        between = chain[:chain.index(owner)] if owner is not None else chain
        set_asset = any(nodes[p].get('extras', {}).get('asset_label') or
                        nodes[p].get('extras', {}).get('asset_id') for p in between
                        if p != i and not nodes[p].get('extras', {}).get('pooh_previs_part'))
        if 'mesh' in n and not set_asset and (owner is not None or tagged):
            bounds = []
            for prim in doc['meshes'][n['mesh']]['primitives']:
                index = prim['attributes'].get('POSITION')
                if index is None:
                    continue
                acc = doc['accessors'][index]
                if 'min' in acc and 'max' in acc:
                    lo, hi = np.array(acc['min']), np.array(acc['max'])
                else:
                    positions = accessor(index)
                    lo, hi = positions.min(0), positions.max(0)
                centre = world[:3, :3] @ ((lo + hi) / 2) + world[:3, 3]
                radius = np.abs(world[:3, :3]) @ ((hi - lo) / 2)
                bounds.append((centre - radius, centre + radius))
            if bounds:
                boxes[i] = (np.min([b[0] for b in bounds], 0), np.max([b[1] for b in bounds], 0))
            part = n.get('extras', {}).get('pooh_previs_part') or n.get('name', '').rsplit('__', 1)[-1]
            if owner is not None and (part in BODY or part in ('head_bar', 'chest_bar')):
                anatomy[i] = part
        for child in n.get('children', []):
            walk(child, chain, world)
    for root in doc['scenes'][doc.get('scene', 0)]['nodes']:
        walk(root, (), np.eye(4))

    @lru_cache(None)
    def drivers(i):
        n = nodes[i]
        if 'skin' not in n:
            return set(chains[i])
        # A skinned mesh can have a static object origin throughout a good performance.
        joints = doc['skins'][n['skin']]['joints']
        result = set()
        for prim in doc['meshes'][n['mesh']]['primitives']:
            attrs = prim['attributes']
            for key in attrs:
                if key.startswith('WEIGHTS_'):
                    weights = accessor(attrs[key])
                    indices = accessor(attrs[key.replace('WEIGHTS_', 'JOINTS_')])
                    for index in np.unique(indices[weights > 0]).astype(int):
                        result.update(chains.get(joints[index], (joints[index],)))
        return result

    stuck = {}
    for clip in doc['animations']:
        paths = varying_paths(clip, accessor)
        transforms = {i for i, path in paths if path in ('translation', 'rotation', 'scale')}
        def moves(i):
            return bool(drivers(i) & transforms) or (i, 'weights') in paths
        for actor in sorted(actors):
            body = {i for i in anatomy if actor in chains[i] and i in boxes}
            if not any(moves(i) for i in body):
                continue
            lo = np.min([boxes[i][0] for i in body], 0)
            hi = np.max([boxes[i][1] for i in body], 0)
            height = max(hi[1] - lo[1], 1e-6)
            for i, (low, high) in boxes.items():
                chain = chains[i]
                if i in anatomy or any(other in actors and other != actor for other in chain) or moves(i):
                    continue
                # An accessory mounted on a planted body part is stationary by design.
                if any(parent in body for parent in chain):
                    continue
                if actor not in chain:
                    if np.any(high < lo) or np.any(low > hi) or max(high-low) > 2*height:
                        continue
                    if high[1] <= lo[1]+.025*height and high[1]-low[1] < .08*height:
                        continue
                actor_ids, clips = stuck.setdefault(i, (set(), set()))
                actor_ids.add(actor)
                if clip.get('name'):
                    clips.add(clip['name'])
    issues = []
    for i, (actor_ids, clips) in stuck.items():
        name = nodes[i].get('name', f'node {i}')
        owners = [nodes[a].get('name', f'node {a}') for a in sorted(actor_ids)]
        issues.append({'type': 'stationary_parts', 'objects': [name], 'actors': owners, 'clips': sorted(clips),
                       'actor': owners[0] if len(owners) == 1 else None,
                       'clip': next(iter(clips)) if len(clips) == 1 else None,
                       'text': '人物动作中留在原地的零件：' + name})
    return issues
