"""Replace one scene subtree with Blender's world-space animated take; leave other clips and assets intact."""
import json
import struct
from pathlib import Path


def unpack(path):
    raw=Path(path).read_bytes()
    size,=struct.unpack_from('<I',raw,12)
    return json.loads(raw[20:20+size]),raw[28+size:]


def replace_actor(source, baked, output, actor, moved=(), adopted=()):
    doc,buf=unpack(source);rig,extra=unpack(baked)
    names={actor,*moved}
    old={i for i,n in enumerate(doc['nodes']) if n.get('name') in names}
    if len(old)!=len(names):raise ValueError('源模型的动作目标不唯一')
    retired=set()
    def visit(i):
        retired.add(i)
        for j in doc['nodes'][i].get('children',[]):visit(j)
    for i in old:visit(i)
    # External wardrobe can sit on a mesh node that also positions scenery.
    # Retain such a transform (and its animation) for the children left in the set.
    adopted = set(adopted)
    wearing = {i for i,n in enumerate(doc['nodes']) if n.get('name') in adopted}
    if len(wearing) != len(adopted):
        raise ValueError('源模型的服饰零件名不唯一')
    def fully_worn(i):
        return i in wearing and all(fully_worn(j) for j in doc['nodes'][i].get('children', []))
    for i in wearing - retired:
        if fully_worn(i):
            old.add(i)
            retired.add(i)
        else:
            pivot = doc['nodes'][i]
            pivot.pop('mesh', None)
            pivot.pop('skin', None)
            pivot.pop('extras', None)
            pivot['name'] = '_attachment_parent_' + str(i)
    targets=[]
    for s in doc['scenes']:
        def contains(i):
            return i in old or any(contains(j) for j in doc['nodes'][i].get('children',[]))
        if any(contains(i) for i in s['nodes']):targets.append(s)
        s['nodes']=[n for n in s['nodes'] if n not in old]
    for n in doc['nodes']:
        if 'children' in n:n['children']=[i for i in n['children'] if i not in old]
    for a in doc.get('animations',[]):
        a['channels']=[c for c in a['channels'] if c['target'].get('node') not in retired]
    doc['animations']=[a for a in doc.get('animations',[]) if a['channels']]
    # Unreachable nodes with the same names can still steal animation bindings in Three's loader.
    for i in retired:
        doc['nodes'][i]['name']='_retired_'+str(i)
        doc['nodes'][i].pop('extras',None)
    tables=('bufferViews','accessors','samplers','images','textures','materials','meshes','nodes','animations')
    off={k:len(doc.get(k,[])) for k in tables}
    def move(obj,key,table):
        if key in obj:obj[key]+=off[table]
    for v in rig['bufferViews']:v['byteOffset']=v.get('byteOffset',0)+len(buf)
    for a in rig['accessors']:
        move(a,'bufferView','bufferViews')
        for v in a.get('sparse',{}).values():
            if isinstance(v,dict):move(v,'bufferView','bufferViews')
    for i in rig.get('images',[]):move(i,'bufferView','bufferViews')
    for t in rig.get('textures',[]):
        move(t,'source','images');move(t,'sampler','samplers')
        for ext in t.get('extensions',{}).values():move(ext,'source','images')
    def textures(v):
        if isinstance(v,dict):
            for k,x in v.items():
                if k.endswith('Texture') and isinstance(x,dict):move(x,'index','textures')
                else:textures(x)
    for m in rig.get('materials',[]):textures(m)
    for m in rig['meshes']:
        for p in m['primitives']:
            move(p,'indices','accessors');move(p,'material','materials')
            for attrs in [p['attributes'],*p.get('targets',[])]:
                for k in attrs:attrs[k]+=off['accessors']
    for n in rig['nodes']:
        move(n,'mesh','meshes')
        if 'children' in n:n['children']=[i+off['nodes'] for i in n['children']]
    for a in rig.get('animations',[]):
        for c in a['channels']:move(c['target'],'node','nodes')
        for s in a['samplers']:move(s,'input','accessors');move(s,'output','accessors')
    for scene in targets:scene['nodes'].extend(i+off['nodes'] for i in rig['scenes'][rig.get('scene',0)]['nodes'])
    for k in tables:
        if rig.get(k):doc.setdefault(k,[]).extend(rig[k])
    for k in ('extensionsUsed','extensionsRequired'):
        if k in rig:doc[k]=sorted(set(doc.get(k,[]))|set(rig[k]))
    binary=buf+extra;doc['buffers'][0]['byteLength']=len(binary)
    raw=json.dumps(doc,separators=(',',':'),ensure_ascii=False).encode();raw+=b' '*(-len(raw)%4)
    with Path(output).open('wb') as f:
        f.write(struct.pack('<4sIIII',b'glTF',2,28+len(raw)+len(binary),len(raw),0x4E4F534A));f.write(raw)
        f.write(struct.pack('<II',len(binary),0x004E4942));f.write(binary)
