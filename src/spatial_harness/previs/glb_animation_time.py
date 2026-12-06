"""Keep exported animation seconds on the saved Blender scene's frame clock."""
import json
import math
import stat
import struct
import sys
import tempfile
from pathlib import Path

import numpy as np


def exporter_time_factor(scene):
    """Probe the installed glTF exporter's conversion without changing scene/physics FPS."""
    base=scene.render.fps_base
    if base==1.:
        return 1.
    expected=base/scene.render.fps
    for name,module in tuple(sys.modules.items()):
        if 'io_scene_gltf2.' not in name or not name.endswith('keyframes'):
            continue
        cls=getattr(module,'Keyframe',None)
        if not cls or cls.__module__!=name:
            continue
        try:
            actual=cls((),1.,'location').seconds
        except (TypeError,AttributeError):
            continue
        if math.isfinite(actual) and actual>0:
            return expected/actual
    return None


def align_seconds(path, factor):
    """Create clock-correct animation accessors. Shared mesh/skin buffers stay unchanged."""
    if not math.isfinite(factor) or factor<=0:
        raise ValueError('Invalid animation time multiplier')
    if math.isclose(factor,1.,abs_tol=1e-8):
        return False
    path=Path(path)
    raw=path.read_bytes()
    if raw[:4]!=b'glTF' or struct.unpack_from('<II',raw,4)!=(2,len(raw)):
        raise ValueError('Expected a complete glTF 2.0 binary')
    length,kind=struct.unpack_from('<II',raw,12)
    if kind!=0x4e4f534a:
        raise ValueError('Missing glTF JSON chunk')
    doc=json.loads(raw[20:20+length])
    extras=doc['asset'].get('extras',{})
    clock=extras.get('pooh_animation_clock',{}) if isinstance(extras,dict) else {}
    if isinstance(clock,dict) and clock.get('basis')=='blender_frames_per_second' and clock.get('seconds_factor')==factor:
        return False
    samples=[s for a in doc.get('animations',[]) for s in a['samplers']]
    if not samples:
        return False
    bin_start=20+length
    blen,kind=struct.unpack_from('<II',raw,bin_start)
    if kind!=0x004e4942 or len(doc['buffers'])!=1 or blen+8+bin_start!=len(raw):
        raise ValueError('Expected one embedded animation buffer from Blender')
    data=bytearray(raw[bin_start+8:bin_start+8+doc['buffers'][0]['byteLength']])
    views,accessors=doc['bufferViews'],doc['accessors']
    components={'SCALAR':1,'VEC2':2,'VEC3':3,'VEC4':4}

    def read_array(view_id, offset, count, dims, dtype):
        view=views[view_id]
        size=np.dtype(dtype).itemsize
        stride=view.get('byteStride',size*dims)
        if view['buffer']!=0 or offset+(count-1)*stride+size*dims>view['byteLength']:
            raise ValueError('Invalid animation buffer bounds')
        return np.ndarray((count,dims),dtype,buffer=data,offset=view.get('byteOffset',0)+offset,
                          strides=(stride,size)).copy()

    def replace_accessor(index, mode, keys):
        ref=accessors[index]
        if ref['componentType']!=5126 or ref['type'] not in components:
            raise ValueError('Expected floating-point animation samples')
        dims=components[ref['type']]
        value=(read_array(ref['bufferView'],ref.get('byteOffset',0),ref['count'],dims,'<f4')
               if 'bufferView' in ref else np.zeros((ref['count'],dims),dtype='<f4'))
        if 'sparse' in ref:
            sparse=ref['sparse'];i=sparse['indices'];v=sparse['values']
            dtype={5121:'u1',5123:'<u2',5125:'<u4'}[i['componentType']]
            locations=read_array(i['bufferView'],i.get('byteOffset',0),sparse['count'],1,dtype).ravel()
            value[locations]=read_array(v['bufferView'],v.get('byteOffset',0),sparse['count'],dims,'<f4')
        if mode=='seconds':
            if dims!=1:raise ValueError('Animation input times must be scalar')
            value*=factor
        else:
            # Morph target weights may store multiple scalars per key and tangent.
            triples=value.reshape(keys,3,-1)
            triples[:,0,:]/=factor
            triples[:,2,:]/=factor
        data.extend(b'\0'*(-len(data)%4))
        new_view={'buffer':0,'byteOffset':len(data),'byteLength':value.nbytes}
        data.extend(value.tobytes())
        new={k:v for k,v in ref.items() if k not in ('bufferView','byteOffset','sparse','min','max')}
        new['bufferView']=len(views)
        for key,fn in [('min',np.min),('max',np.max)]:
            if key in ref or mode=='seconds':new[key]=fn(value,axis=0).tolist()
        views.append(new_view)
        accessors.append(new)
        return len(accessors)-1

    cache={}
    for sampler in samples:
        original_input=sampler['input']
        keys=accessors[original_input]['count']
        for field,mode in [('input','seconds'),('output','tangents')]:
            if mode=='tangents' and sampler.get('interpolation')!='CUBICSPLINE':continue
            index=sampler[field]
            signature=(index,mode,keys)
            if signature not in cache:cache[signature]=replace_accessor(index,mode,keys)
            sampler[field]=cache[signature]
    doc['buffers'][0]['byteLength']=len(data)
    if isinstance(extras,dict):
        doc['asset'].setdefault('extras',extras)['pooh_animation_clock']={'basis':'blender_frames_per_second','seconds_factor':factor}
    data.extend(b'\0'*(-len(data)%4))
    encoded=json.dumps(doc,ensure_ascii=False,separators=(',',':')).encode('utf-8')
    encoded+=b' '*(-len(encoded)%4)
    size=12+8+len(encoded)+8+len(data)
    f=tempfile.NamedTemporaryFile(dir=path.parent,prefix='animation-clock-',delete=False)
    temp=Path(f.name)
    try:
        with f:
            f.write(struct.pack('<4sIIII',b'glTF',2,size,len(encoded),0x4e4f534a))
            f.write(encoded)
            f.write(struct.pack('<II',len(data),0x004e4942))
            f.write(data)
        temp.chmod(stat.S_IMODE(path.stat().st_mode))
        temp.replace(path)
    finally:
        temp.unlink(missing_ok=True)
    return True
