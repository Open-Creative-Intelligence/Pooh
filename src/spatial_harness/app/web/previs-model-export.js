/* Bake the visible person representations into a downloadable animated GLB.
   Keep the original binary, scene hierarchy, cameras, skins and unrelated animation channels intact. */
'use strict';
window.poohPersonGLB=(()=>{
 const T=THREE,S=PoohPrevisStage,stage=poohStage;
 const align=n=>Math.ceil(n/4)*4;
 function unpack(bytes){
  const view=new DataView(bytes),size=view.getUint32(12,true),end=20+size;
  if(view.getUint32(0,true)!==0x46546c67)throw Error('场景不是 GLB');
  return {doc:JSON.parse(new TextDecoder().decode(new Uint8Array(bytes,20,size))),
   bin:end<bytes.byteLength?new Uint8Array(bytes,end+8,view.getUint32(end,true)):new Uint8Array()};
 }
 function combine(original,overlay,hidden){
  const {doc,bin}=unpack(original),extra=unpack(overlay),a=extra.doc;
  const offset={};for(const k of ['nodes','meshes','materials','animations','accessors','bufferViews']){
   doc[k]??=[];offset[k]=doc[k].length;
  }
  for(const i of hidden){const n=doc.nodes[i];delete n.mesh;delete n.skin;delete n.weights;}
  for(const anim of doc.animations)anim.channels=anim.channels.filter(c=>c.target.path!=='weights'||!hidden.has(c.target.node));
  const shift=(obj,k,table)=>{if(obj[k]!==undefined)obj[k]+=offset[table];};
  const start=align(bin.length);
  for(const v of a.bufferViews)v.byteOffset=(v.byteOffset||0)+start;
  for(const acc of a.accessors)shift(acc,'bufferView','bufferViews');
  for(const m of a.meshes)for(const p of m.primitives){
   shift(p,'indices','accessors');shift(p,'material','materials');
   for(const k of Object.keys(p.attributes))shift(p.attributes,k,'accessors');
  }
  for(const n of a.nodes){shift(n,'mesh','meshes');if(n.children)n.children=n.children.map(i=>i+offset.nodes);}
  for(const anim of a.animations||[]){
   for(const sampler of anim.samplers){shift(sampler,'input','accessors');shift(sampler,'output','accessors');}
   for(const channel of anim.channels)shift(channel.target,'node','nodes');
  }
  for(const k of Object.keys(offset))doc[k].push(...(a[k]||[]));
  doc.animations=doc.animations.filter(anim=>anim.channels.length);
  if(!doc.animations.length)delete doc.animations;
  const roots=doc.scenes[doc.scene||0].nodes??=[];
  for(const i of a.scenes[0].nodes){
   const n=a.nodes[i],parent=n.extras?.sourceParent;
   if(parent===undefined){roots.push(i+offset.nodes);continue;}
   delete n.extras.sourceParent;
   const p=doc.nodes[parent];(p.children??=[]).push(i+offset.nodes);
   if(n.extras.pooh_geometry_tier){p.extras={...p.extras,pooh_geometry_tier:n.extras.pooh_geometry_tier,pooh_representation:n.extras.pooh_representation};}
  }
  if(a.extensionsUsed)doc.extensionsUsed=[...new Set([...(doc.extensionsUsed||[]),...a.extensionsUsed])];
  const size=start+extra.bin.length;doc.buffers=[{...(doc.buffers?.[0]||{}),byteLength:size},...(doc.buffers||[]).slice(1)];
  const data=new TextEncoder().encode(JSON.stringify(doc)),jsonSize=align(data.length),binSize=align(size);
  const out=new Uint8Array(28+jsonSize+binSize),header=new DataView(out.buffer);
  [0x46546c67,2,out.length,jsonSize,0x4e4f534a].forEach((v,i)=>header.setUint32(i*4,v,true));
  out.fill(32,20,20+jsonSize);out.set(data,20);header.setUint32(20+jsonSize,binSize,true);header.setUint32(24+jsonSize,0x004e4942,true);
  out.set(bin,28+jsonSize);out.set(extra.bin,28+jsonSize+start);return new Blob([out],{type:'model/gltf-binary'});
 }
 const idOf=node=>{for(let n=node;n;n=n.parent)if(gltfNodeIds.has(n))return gltfNodeIds.get(n);throw Error('找不到人物的原始 GLB 节点');};
 // Preserve the last held sample before each change without storing thousands of identical keys.
 function record(series,t,value){
  if(!series.last){series.times.push(t);series.values.push(...value);series.last=value;}
  else if(value.some((v,i)=>Math.abs(v-series.last[i])>1e-6)){
   if(series.at>series.times.at(-1)){series.times.push(series.at);series.values.push(...series.last);}
   series.times.push(t);series.values.push(...value);series.last=value;
  }
  series.at=t;
 }
 async function exportModel(){
  if(!model||!stage.ready())return null;
  const base=model,doc=stage.doc,shot=poohShotMode,inShot=shot.active(),player=window.spatialSceneAnimation,
   saved=player?.info(),at=inShot?shot.info().t:(saved?.time||0),play=inShot?shot.film():null;
  const keepSourceMaterials=state.project?.reference_materials?.enabled===true;
  if(keepSourceMaterials&&!inShot)return null;
  const pose=inShot&&shot.renderPose(at)||{position:camera.position.toArray(),quaternion:camera.quaternion.toArray(),fov:camera.fov};
  const health=stage.healthScene(),locked=new Map(),hidden=new Set(),groups=new Map(),poses=new Map(),materials=new Map();
  const sceneOut=new T.Scene(),identity=new T.Matrix4(),matrix=new T.Matrix4(),color=new T.Color();
  const initialVisibility=health.root.visible,request=(carrier)=>doc.set.find(e=>e.nodes.includes(carrier.name)&&e.representation)?.representation||carrier.userData.pooh_representation||'auto';
  const sourceEdits=state.preview?[]:doc.set;
  const frame=(t,work)=>inShot?stage.frame(t,work,pose,locked):poohMotion.withFigures(health.bodies.by,sourceEdits,pose,work,locked);
  function sample(node,world,inverse,t){
   const local=matrix.multiplyMatrices(inverse,world);
   local.decompose(node.position,node.quaternion,node.scale);
   const tracks=poses.get(node)||{};poses.set(node,tracks);
   for(const name of ['position','quaternion','scale']){
    const series=tracks[name]??={times:[],values:[]};
    const v=node[name].toArray();
    if(name==='quaternion'&&series.last&&node.quaternion.dot(new T.Quaternion(...series.last))<0)for(let i=0;i<4;i++)v[i]=-v[i];
    record(series,t,v);
   }
  }
  function owner(key,label,meta){
   if(!groups.has(key)){
    const group=new T.Group();group.name=label;group.userData=meta;sceneOut.add(group);
    groups.set(key,{group,parts:new Map()});
   }
   return groups.get(key);
  }
  function part(entry,name,source,world,inverse,t,mat=source.material){
   if(!entry.parts.has(name)){
    const mesh=new T.Mesh(source.geometry,mat);mesh.name=entry.group.name+'__'+name;
    mesh.userData.pooh_previs_part=name;entry.group.add(mesh);entry.parts.set(name,mesh);
   }
   sample(entry.parts.get(name),world,inverse,t);
  }
  function figure(entry,fig,parentWorld,t){
   const inverse=fig.matrixWorld.clone().invert();
   sample(entry.group,fig.matrixWorld,parentWorld.clone().invert(),t);
   fig.traverse(o=>{if(o.isMesh&&o.visible&&o.material.visible)part(entry,o.name,o,o.matrixWorld,inverse,t);});
  }
  function measure(t){
   if(base!==model||doc!==stage.doc)throw Error('项目或导演草稿已切换');
   for(const body of keepSourceMaterials?[]:health.bodies.by.values()){
    const proxy=poohMotion.displayFor(body.root);if(!proxy)continue;
    const tier=proxy.userData.tier;
    const entry=owner(body.root,body.root.name+' display',{sourceParent:idOf(body.root),
     ...(tier?{pooh_geometry_tier:tier,pooh_representation:request(body.root)}:{})});
    figure(entry,proxy,body.root.matrixWorld,t);
    if(tier)for(const m of body.meshes)if(m.userData.pooh_previs_part!=='prop')hidden.add(idOf(m));
   }
   if(!inShot)return;
   for(const a of doc.actors){
    const g=health.figures.get(a.id),entry=owner('actor/'+a.id,a.name,{pooh_actor:true,asset_id:a.id,asset_label:a.name,
     pooh_person_height:S.PERSON,pooh_geometry_tier:g.userData.tier,pooh_representation:a.representation||'auto'});
    figure(entry,g,identity,t);
   }
   for(const c of doc.crowds)for(const batch of health.crowds.get(c.id).groups){
    batch.list.forEach((member,i)=>{
     const id=c.id+'-'+member.ordinal,label=c.name+' '+member.ordinal,k=doc.scale.units*member.height/S.PERSON;
     const entry=owner('crowd/'+id,label,{pooh_actor:true,asset_id:id,asset_label:label,pooh_crowd_member:true,
      pooh_person_height:S.PERSON,pooh_geometry_tier:batch.rig.userData.tier,pooh_representation:c.representation||'auto',pooh_action:member.act});
     const world=new T.Matrix4().compose(new T.Vector3(member.x,member.y,member.z),
      new T.Quaternion().setFromAxisAngle(new T.Vector3(0,1,0),member.yaw),new T.Vector3(k,k,k)),inverse=world.clone().invert();
     sample(entry.group,world,identity,t);
     batch.parts.forEach((o,j)=>{
      const instance=batch.meshes[j],m=new T.Matrix4();instance.getMatrixAt(i,m);
      let mat=o.material;
      if(instance.instanceColor){
       instance.getColorAt(i,color);const key=color.getHexString();
       if(!materials.has(key)){const paint=instance.material.clone();paint.color.copy(color);materials.set(key,paint);}
       mat=materials.get(key);
      }
      part(entry,o.name,o,m,inverse,t,mat);
     });
    });
   }
  }
  try{
   frame(at,()=>{}); // choose the current geometry, including each instanced crowd member
   if(!inShot&&!health.bodies.by.size)return null;
   const duration=Math.max(play?.duration||0,saved?.duration||0),n=Math.ceil(duration*24);
   for(let i=0;i<=n;i++){
    const t=Math.min(i/24,duration);player?.sampleModel(t);base.updateMatrixWorld(true);frame(t,()=>measure(t));
    if(!i&&!groups.size)return null;
   }
   const tracks=[];
   for(const [node,keys] of poses)for(const [key,s] of Object.entries(keys)){
    node[key].fromArray(s.values);
    if(s.times.length>1){const Type=key==='quaternion'?T.QuaternionKeyframeTrack:T.VectorKeyframeTrack;
     tracks.push(new Type(node.uuid+'.'+key,s.times,s.values));}
   }
   const path=base.userData.sourceGLBPath||base.userData.loadedPath,animations=tracks.length?[new T.AnimationClip('Director people',duration,tracks)]:[];
   const overlay=await new Promise((resolve,reject)=>{try{new T.GLTFExporter().parse(sceneOut,resolve,{binary:true,animations});}catch(e){reject(e);}});
   if(base!==model)throw Error('项目已切换');
   const response=await fetch(assetURL(path));if(!response.ok)throw Error('场景文件无法读取');
   return combine(await response.arrayBuffer(),overlay,hidden);
  }finally{
   if(base===model){player?.sampleModel(saved?.time||0);base.updateMatrixWorld(true);
    if(inShot)stage.frame(at,()=>{},pose);health.root.visible=initialVisibility;requestDraw();}
   for(const mat of materials.values())mat.dispose();
  }
 }
 return {exportModel};
})();
