"""Persistent actor/environment evidence. Frames are inclusive Blender animation frames."""
from collections import defaultdict
from statistics import median

TYPES = ('actor_penetration', 'foot_floating', 'foot_sunk', 'seat_unsupported', 'prop_detached', 'settle_failed')
ADVICE = {
    'actor_penetration': '核对接触并移动布景或人物整体位置',
    'foot_floating': '核对脚下地面和人物整体高度', 'foot_sunk': '核对地面和人物整体高度',
    'seat_unsupported': '按原片补座面或调整座椅位置',
    'prop_detached': '核对持物手并修复道具绑定', 'settle_failed': '核对支撑面、剪辑点和人物路线',
}
DESCRIPTIONS = dict(zip(TYPES, ('穿入', '高于支撑面', '陷入支撑面', '坐姿缺少近处支撑', '与持物手分离', '着地修正未采用')))


def aggregate(rows, frame_count, minimum=3):
    groups = defaultdict(dict)
    for row in rows:
        key = tuple(row.get(k) for k in ('type','actor','part','object','shot','reason'))
        frame = row['frame']
        old = groups[key].get(frame)
        if old is None or (row['severity_ratio'] or 0) > (old['severity_ratio'] or 0):
            groups[key][frame] = row
    issues = []
    affected = {key:set() for key in TYPES}
    for group in groups.values():
        runs = []
        for frame, row in sorted(group.items()):
            if not runs or runs[-1][-1]['frame']+1 != frame:
                runs.append([])
            runs[-1].append(row)
        for run in runs:
            if len(run) < minimum:
                continue
            row = max(run, key=lambda r:r['severity_ratio'] or 0.)
            first, last = run[0]['frame'], run[-1]['frame']
            kind = row['type']
            affected[kind].update(range(first, last+1))
            severity = '' if row['severity_ratio'] is None else f" {row['severity_ratio']:.2f} 人高"
            target = f"「{row['object_label']}」" if row.get('object_label') else ''
            text = (f"「{row['actor_label']}」第 {first}–{last} 帧 {row['part']} "
                    f"{DESCRIPTIONS[kind]}{target}{severity}，建议{ADVICE[kind]}。")
            issues.append({**row, 'start_frame':first, 'end_frame':last, 'worst_frame':row['frame'],
                           'text':text,'suggestion':ADVICE[kind],'objects':[x for x in (row['actor'],row['object']) if x]})
    issues.sort(key=lambda r:(-(r['severity_ratio'] or 0), r['start_frame'], r['actor'],r['part']))
    summary = {k:{'count':sum(r['type']==k for r in issues),'frames':len(v),
                  'fraction':len(v)/frame_count if frame_count else 0.} for k,v in affected.items()}
    return issues, summary


def infer_binding(samples):
    """Initial close and co-moving observations. Static furniture near a still hand is ambiguous."""
    if len(samples) < 4:
        return False
    distances = [s[0] for s in samples]
    travel = sum(s[1] for s in samples)
    residual = sum(s[2] for s in samples)
    return median(distances) < .075 and max(distances) < .12 and travel > .035 and residual < .55*travel

