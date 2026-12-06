"""Audit explicit construction lists against mesh-bearing names in the active GLB scene."""
import re


# Request vocabulary, affirmative object names, and inconclusive names (e.g. a mounting frame).
# Keep words bounded in English so that a door attendant or a desktop screenshot cannot count as scenery.
VOCAB = {
    'screen': (r'大屏|显示屏|屏幕|投影幕|\b(?:screens?|displays?)\b',
               r'大屏|显示屏|屏幕|投影幕|\b(?:screens?|displays?)\b',
               r'投影墙|幕框|\b(?:projection wall|screen housing|screen frame|screen stand|display panel mount)\b'),
    'door': (r'门(?!边|口|框)|\bdoors?\b', r'门扇|门板|[左右侧大入]门|^门(?:$|[. |])|\bdoors?\b',
             r'门框|门把|\b(?:jamb|handle|lintel|frame)\b'),
    'table': (r'桌|\b(?:tables?|desks?)\b', r'桌|\b(?:tables?|desks?|tabletop)\b', r'桌腿|\b(?:leg|support)\b'),
    'chair': (r'椅|\b(?:chairs?|seats?)\b', r'椅|\b(?:chairs?|seats?)\b', r'椅脚|\b(?:leg|support)\b'),
    'aisle': (r'通道|走廊|\b(?:aisle|corridor|passageway)s?\b',
              r'通道|走廊|\b(?:aisle|corridor|passageway)s?\b', r'地面|\bfloor\b'),
    'attendant': (r'门边工作人员|\battendants?\b', r'门边工作人员|门卫|\battendants?\b', r'人员|\bstaff\b'),
    'attendee': (r'与会者|\battendees?\b', r'与会者|\b(?:attendee|delegate)s?\b', r'人物|\bperson\b'),
}

COMMAND = re.compile(
    r'(?:^|[，,:：])\s*(?:场景(?:中|里)?|the scene\s+)?(?:请|要|需要|必须|并|must\s+|should\s+)?\s*'
    r'(新建|建造|建模|搭建|建出|建(?!议|筑)|创建|加上|添加|(?:应|要)?有|包括|包含|保留|'
    r'(?:要求清单|物体清单|要建的物体)\s*[:：]|'
    r'(?:please\s+)?(?:build|model|create|add|include|keep|retain)\b)\s*[:：]?\s*', re.I)
PREFIX = re.compile(r'^(?:可单选的|可编辑的|以下(?:物体|对象|布景)?[：:]?|场景中的|'
                    r'the following(?: objects)?[: ]*|an?\s+|the\s+)', re.I)


def requested_phrases(text):
    result = []
    # Accept a standalone noun list as well as imperative clauses in a longer instruction.
    if ('、' in text and not COMMAND.search(text) and not re.search(r'[。；;！？!?\n，,:：]', text)
            and not re.search(r'不要|检查|核对|建议|注意|比较|观察', text)):
        text = '物体清单：' + text
    for sentence in re.split(r'[。；;！？!?\n]|\.(?=\s|$)', text):
        commands = list(COMMAND.finditer(sentence))
        for n, command in enumerate(commands):
            end = commands[n + 1].start() if n + 1 < len(commands) else len(sentence)
            clause = sentence[command.end():end].strip()
            # "Keep the camera height/occlusion/animation" describes a performance, not an asset list.
            if command[1].casefold() in ('保留', 'keep', 'retain') and re.search(
                    r'^(?:前景遮挡|被遮挡|身份色|各人|镜头|朝向|动画|原片|the (?:motion|framing))', clause, re.I):
                continue
            if re.search(r'调用|按.*规范|\b(?:call|import)\b', re.split(r'[,，、]', clause)[0], re.I):
                continue
            clause = re.split(r'\bbut\b|\b(?:without|except)\b|但是|但不要', clause, maxsplit=1, flags=re.I)[0]
            for phrase in re.split(r'[,，、]|\s*\band\b\s+|\s+as well as\s+|[和与及](?!会者)', clause, flags=re.I):
                phrase = PREFIX.sub('', phrase.strip()).strip(' 「」“”"\'：:')
                if not phrase:
                    continue
                if re.search(r'^(?:请|不要|不能|人物按|便于|将|用|使用|要求|注意|保持|'
                             r'with (?:the )?camera|then\b)', phrase, re.I):
                    break
                if len(phrase) > 64 or re.search(r'白模|\.blend|导演台规范|规范使用|身份材质|朝向条', phrase):
                    continue
                if phrase not in result:
                    result.append(phrase)
    return result


def inventory(doc):
    """Each searchable mesh or populated group, with its ancestors for counting assemblies once."""
    rows = {}

    def visit(i, parents, actor):
        node = doc['nodes'][i]
        extras = node.get('extras', {})
        actor = actor or bool(extras.get('pooh_actor'))
        populated = 'mesh' in node
        for child in node.get('children', []):
            populated |= visit(child, (*parents, i), actor)
        if populated:
            labels = [x for x in (extras.get('asset_label'), node.get('name')) if isinstance(x, str) and x]
            # Split Blender copy suffixes, CamelCase and identifier separators before English word matching.
            words = ' | '.join(re.sub(r'(?<=[a-z])(?=[A-Z])', ' ', label).replace('_', ' ') for label in labels)
            rows[i] = (labels, words.casefold(), parents, actor)
        return populated

    for root in doc['scenes'][doc.get('scene', 0)]['nodes']:
        visit(root, (), False)
    return rows


def audit(doc, text):
    rows = inventory(doc)
    checklist = []
    for phrase in requested_phrases(text):
        families = [key for key, (pattern, _, _) in VOCAB.items() if re.search(pattern, phrase, re.I)]
        if 'attendant' in families and 'door' in families:
            families.remove('door')
        hits, status = [], 'matched'
        for family in families or [None]:
            strong, weak = set(), set()
            literal = re.sub(r'^(?:一|两|\d+)[个件座扇把张块]\s*', '', phrase).casefold()
            for i, (labels, words, _, actor) in rows.items():
                if family is None:
                    if literal and any(literal in label.casefold() for label in labels):
                        strong.add(i)
                    continue
                if actor and family not in ('attendant', 'attendee'):
                    continue
                _, alias, ambiguous = VOCAB[family]
                if re.search(alias, words):
                    (weak if re.search(ambiguous, words) else strong).add(i)
                elif re.search(ambiguous, words) and family in ('aisle', 'screen'):
                    weak.add(i)
            # A leaf, its handle, and its named parent do not make three doors.
            assemblies = [i for i in sorted(strong) if not strong.intersection(rows[i][2])]
            if not assemblies:
                verdict = 'needs_review' if weak or family is None else 'missing'
            else:
                verdict = 'matched'
                count = 1
                quantity = re.search(r'(\d+|两|二|三|一)\s*(?:扇|把|张|块|个)|\b(two|three|\d+)\s+', phrase, re.I)
                if quantity:
                    token = (quantity[1] or quantity[2]).lower()
                    count = int(token) if token.isdigit() else {'一': 1, '两': 2, '二': 2, '三': 3, 'two': 2, 'three': 3}[token]
                    if len(assemblies) < count:
                        verdict = 'needs_review'
                if family == 'door' and re.search(r'门轴|铰链|hinge', phrase, re.I):
                    hinged = [i for i in assemblies if any(re.search(r'门轴|铰链|\bhinge', row[1])
                              for j, row in rows.items() if i == j or i in row[2] or j in rows[i][2])]
                    if len(hinged) >= count:
                        assemblies = hinged
                    else:
                        verdict = 'needs_review'
                if re.search(r'成排|\brows?\b', phrase, re.I):
                    verdict = 'needs_review'  # names establish presence; layout requires inspection
            hits.extend(rows[i][0][0] for i in assemblies or sorted(weak)[:3])
            if verdict == 'missing' or (verdict == 'needs_review' and status == 'matched'):
                status = verdict
        checklist.append({'requested': phrase, 'status': status, 'matches': list(dict.fromkeys(hits))})
        if status == 'needs_review':
            checklist[-1]['note'] = '需人工确认'
    return checklist
