"""Normalize ASCII Gaussian PLY for Spark without discarding Gaussian attributes."""
import numpy as np


def normalize_splat(raw: bytes, suffix: str) -> bytes:
    if suffix != '.ply': return raw
    stop=raw.find(b'end_header\n',0,65536)
    if stop<0: raise ValueError('PLY 文件缺少合法文件头')
    stop+=len(b'end_header\n');header=raw[:stop].decode('ascii');lines=header.splitlines()
    if not header.startswith('ply\n'):raise ValueError('无效 PLY')
    if 'format ascii 1.0' not in lines:return raw
    types={'float':'<f4','float32':'<f4','double':'<f8','float64':'<f8','uchar':'u1','uint8':'u1','char':'i1','int8':'i1','int':'<i4','int32':'<i4','uint':'<u4','uint32':'<u4','short':'<i2','ushort':'<u2'}
    count=0;properties=[]
    for line in lines:
        bits=line.split()
        if bits[:1]==['element']:
            if bits[1]!='vertex':raise ValueError('请导入 Gaussian PLY；带面的网格请先转为 GLB')
            count=int(bits[2])
        if bits[:1]==['property']:
            if len(bits)!=3 or bits[1] not in types:raise ValueError('不支持此 PLY 属性类型')
            properties.append((bits[2],types[bits[1]]))
    if not 0<count<=5_000_000 or not properties or len(properties)>256:raise ValueError('PLY 尺寸无效')
    if not {'scale_0','scale_1','scale_2','rot_0','opacity'}.issubset(dict(properties)):raise ValueError('这是普通点云，请从文件 → 导入点云打开')
    values=np.fromstring(raw[stop:].decode('ascii'),sep=' ')
    if len(values)!=count*len(properties) or not np.isfinite(values).all():raise ValueError('PLY 数据不完整或包含无效值')
    values=values.reshape(count,len(properties));data=np.empty(count,dtype=properties)
    for i,(name,_) in enumerate(properties):data[name]=values[:,i]
    return header.replace('format ascii 1.0','format binary_little_endian 1.0').encode()+data.tobytes()
