/* Small vertex-only PLY reader: ASCII and binary LE/BE. Faces are intentionally ignored. */
window.readPLY = function(buffer) {
  const bytes = new Uint8Array(buffer), decoder = new TextDecoder();
  let end = -1;
  for (let i=0; i<Math.min(bytes.length,100000); i++) {
    if (bytes[i]===10 && decoder.decode(bytes.subarray(Math.max(0,i-11),i+1)).endsWith('end_header\n')) { end=i+1;break; }
    if (bytes[i]===10 && decoder.decode(bytes.subarray(Math.max(0,i-12),i+1)).endsWith('end_header\r\n')) { end=i+1;break; }
  }
  if(end<0) throw Error('PLY 缺少文件头');
  const header=decoder.decode(bytes.subarray(0,end));
  const format=header.match(/format\s+(\S+)/)?.[1];
  if(!['ascii','binary_little_endian','binary_big_endian'].includes(format))throw Error('不支持的 PLY 格式');
  let count=0,vertex=false,props=[];
  for(const line of header.split(/\r?\n/)){
    const p=line.trim().split(/\s+/);
    if(p[0]==='element'){vertex=p[1]==='vertex';if(vertex)count=Number(p[2]);else if(!count && Number(p[2])>0)throw Error('PLY 顶点必须位于首个数据段');}
    if(vertex && p[0]==='property'){if(p[1]==='list')throw Error('不支持顶点列表属性');props.push({type:p[1],name:p[2]});}
  }
  if(!Number.isInteger(count)||count<1||count>2000000)throw Error('点云需包含 1–2,000,000 个顶点');
  const idx=['x','y','z'].map(n=>props.findIndex(p=>p.name===n));
  if(idx.includes(-1))throw Error('PLY 缺少 XYZ 坐标');
  const colors=['red','green','blue'].map(n=>props.findIndex(p=>p.name===n));
  const positions=new Float32Array(count*3),rgb=new Float32Array(count*3);
  const types={char:['getInt8',1],int8:['getInt8',1],uchar:['getUint8',1],uint8:['getUint8',1],short:['getInt16',2],int16:['getInt16',2],ushort:['getUint16',2],uint16:['getUint16',2],int:['getInt32',4],int32:['getInt32',4],uint:['getUint32',4],uint32:['getUint32',4],float:['getFloat32',4],float32:['getFloat32',4],double:['getFloat64',8],float64:['getFloat64',8]};
  let offset=end; const view=new DataView(buffer);const little=format!=='binary_big_endian';
  const lines=format==='ascii'?decoder.decode(bytes.subarray(end)).trim().split(/\r?\n/):null;
  const linear=c=>c<=.04045?c/12.92:((c+.055)/1.055)**2.4;
  for(let i=0;i<count;i++){
    let vals;
    if(lines){if(!lines[i])throw Error('PLY 数据不完整');vals=lines[i].trim().split(/\s+/).map(Number);}
    else{vals=props.map(p=>{const t=types[p.type];if(!t||offset+t[1]>bytes.length)throw Error('PLY 数据类型不支持或文件不完整');const v=view[t[0]](offset,little);offset+=t[1];return v;});}
    for(let j=0;j<3;j++){const value=vals[idx[j]];if(!Number.isFinite(value))throw Error('PLY 包含无效坐标');positions[i*3+j]=value;
      rgb[i*3+j]=colors.includes(-1)?.65:linear(Math.max(0,Math.min(1,vals[colors[j]]/255)));}
  }
  const geo=new THREE.BufferGeometry();geo.setAttribute('position',new THREE.BufferAttribute(positions,3));geo.setAttribute('color',new THREE.BufferAttribute(rgb,3));geo.computeBoundingBox();geo.computeBoundingSphere();return geo;
};
