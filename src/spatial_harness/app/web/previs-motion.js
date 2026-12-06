/* Source rigs retain their bindings while a chosen representation is drawn. */
'use strict';
window.poohMotion=(()=>{
 const legacy=new WeakMap();
 const sourceName=o=>o.userData?.name||o.name;
 // The GLB may store a character's skinned limbs beside its armature.
 const tracks=new WeakMap();
 function splitIndex(){
  if(tracks.has(model))return tracks.get(model);
  const groups=new Map(),index=new Map();
  model.traverse(o=>{const m=/^(p\d+-o\d+)(?:[ _]|$)/i.exec(o.userData?.track_id||sourceName(o)||'');if(!m)return;
   if(!groups.has(m[1]))groups.set(m[1],[]);groups.get(m[1]).push(o);});
  for(const nodes of groups.values()){
   const named=re=>nodes.find(o=>re.test(sourceName(o)));
   const carrier=named(/body[ _]skeleton$/i);
   if(!carrier||!named(/[ _]torso$/i)||!named(/[ _]head$/i))continue;
   const all=new Set(nodes),tops=nodes.filter(o=>{for(let p=o.parent;p;p=p.parent)if(all.has(p))return false;return true;});
   for(const o of nodes)index.set(o,{carrier,tops});
  }
  tracks.set(model,index);return index;
 }
 function person(o){
  if(o?.userData?.pooh_actor)return true;
  if(splitIndex().get(o)?.carrier===o)return true;
  if(!o?.userData?.asset_label)return false;
  if(!legacy.has(o)){
   let morph=false;
   if(/\b(person|human|actor|runner|student)\b|人物|演员|行人/i.test(o.userData.asset_label+' '+sourceName(o)))
    o.traverse(n=>{if(n.morphTargetInfluences?.length)morph=true;});
   legacy.set(o,morph);
  }
  return legacy.get(o);
 }
 function root(o){for(let n=o;n&&n!==model;n=n.parent){const track=splitIndex().get(n);if(track)return track.carrier;if(person(n))return n;}return null;}
 function personBounds(o){
  const b=new THREE.Box3(),v=new THREE.Vector3(),base=v.clone(),delta=v.clone();
  o.updateWorldMatrix(true,true);
  o.traverse(n=>{
   if(!n.isMesh)return;
   const g=n.geometry,pos=g.attributes.position,morph=g.morphAttributes.position;
   if(!morph?.length){if(!g.boundingBox)g.computeBoundingBox();b.union(g.boundingBox.clone().applyMatrix4(n.matrixWorld));return;}
   for(let i=0;i<pos.count;i++){
    base.fromBufferAttribute(pos,i);v.copy(base);
    morph.forEach((attr,k)=>{const weight=n.morphTargetInfluences?.[k];if(!weight)return;delta.fromBufferAttribute(attr,i);if(!g.morphTargetsRelative)delta.sub(base);v.addScaledVector(delta,weight);});
    b.expandByPoint(v.applyMatrix4(n.matrixWorld));
   }
  });return b;
 }
 function describe(o){
  const track=splitIndex().get(o),parts=track?.tops||[o];
  const b=new THREE.Box3();for(const part of parts){
   if(window.PoohHealth){part.traverse(n=>{if(n.isMesh)b.union(window.PoohHealth.box(THREE,n));});}
   else b.union(personBounds(part));
  }
  const p=o.getWorldPosition(new THREE.Vector3()),f=new THREE.Vector3(0,0,-1).transformDirection(o.matrixWorld);
  let chest,bar,shin,paint,any;
  o.traverse(n=>{const k=n.userData.pooh_previs_part||n.name.split('__').pop();if(k==='chest')chest=n;if(k==='chest_bar')bar=n;if(k==='shin_L')shin=n;
   if(n.isMesh){const m=Array.isArray(n.material)?n.material[0]:n.material;any||=m?.color;if(k==='chest'||/jacket/i.test(n.name))paint=m?.color;}});
  if(chest&&bar)f.copy(bar.getWorldPosition(new THREE.Vector3())).sub(chest.getWorldPosition(new THREE.Vector3()));
  if(!o.userData.pooh_actor){if(track)b.getCenter(p);p.y=b.min.y;}
  if(track)for(const part of parts)part.traverse(n=>{if(n.isMesh&&/torso$/i.test(sourceName(n)))paint=n.material?.color;});
  const original=paint||any;
  if(!o.userData.pooh_actor&&(!original||Math.max(original.r,original.g,original.b)-Math.min(original.r,original.g,original.b)<.04))paint=new THREE.Color(.04,.30,.92);
  let height=o.userData.motion_height||(o.userData.pooh_person_height?o.userData.pooh_person_height*o.getWorldScale(new THREE.Vector3()).y:0);
  if(!height&&shin?.geometry){
   if(!shin.geometry.boundingBox)shin.geometry.computeBoundingBox();
   const span=shin.geometry.boundingBox.getSize(new THREE.Vector3()).multiply(shin.getWorldScale(new THREE.Vector3()));
   height=Math.max(...span.toArray().map(Math.abs))/.247;
  }
  return {node:sourceName(o),position:p.toArray(),height:height||b.max.y-b.min.y,
   yaw:Math.atan2(f.x,f.z)*180/Math.PI,color:'#'+(paint||any||new THREE.Color(.5,.5,.5)).getHexString()};
 }
 // Draw source proxies for the duration of a render. Original animation bindings keep sampling the original nodes.
 const sourceCache=new WeakMap(),shown=new Map(),hiddenSurface=new THREE.MeshBasicMaterial({visible:false});
 function sourceInfo(group){
  const carrier=group.root,desc=describe(carrier),data=carrier.userData;
  const named=new Set(),parts={};
  for(const m of group.meshes){
   for(let n=m;n&&n!==model;n=n.parent){named.add(n.name);if(n===carrier)break;}
   if(m.isSkinnedMesh)for(const bone of m.skeleton.bones)named.add(bone.name);
   const part=m.userData.pooh_previs_part||m.name.split('__').pop();parts[part]=m;
   if(!data.pooh_actor){
    if(/(?:^|[ _-])torso$/i.test(sourceName(m)))parts.chest=m;
    if(/(?:^|[ _-])head$/i.test(sourceName(m)))parts.head=m;
   }
  }
  const keyed=(model.animations||[]).some(clip=>clip.tracks.some(track=>{
   const binding=THREE.PropertyBinding.parseTrackName(track.name);
   return named.has(binding.nodeName)&&(binding.nodeName!==carrier.name||binding.propertyName==='morphTargetInfluences')&&SpatialAnimation.changesDuringClip(track);
  }));
  const action=data.pooh_action||(keyed?'performance':'stand');
  const origin=carrier.worldToLocal(new THREE.Vector3(...desc.position));
  const f=desc.yaw*Math.PI/180,orientation=carrier.getWorldQuaternion(new THREE.Quaternion()).invert();
  const forward=new THREE.Vector3(Math.sin(f),0,Math.cos(f)).applyQuaternion(orientation);
  const anchor=!data.pooh_actor&&(parts.chest||group.meshes.find(m=>m.morphTargetInfluences?.length));
  const center=o=>window.PoohHealth.box(THREE,o).getCenter(new THREE.Vector3());
  const offset=anchor?new THREE.Vector3(...desc.position).sub(center(anchor)):null;
  return {height:desc.height,origin,forward,color:desc.color,action,parts,variants:new Map(),
   position:()=>anchor?center(anchor).add(offset):carrier.localToWorld(origin.clone()),
   native:data.pooh_geometry_tier||(keyed||parts.upper_arm_L||group.meshes.some(m=>m.isSkinnedMesh||m.morphTargetInfluences)?'full':null)};
 }
 // Older skinned performances keep their actual joints. Fit any missing front bars to the posed head and chest.
 function facingMarks(item,pos,yaw){
  let marks=item.variants.get('marks');
  if(!marks){
   marks=new THREE.Group();
   for(const name of ['chest','head']){
    if(item.parts[name+'_bar'])continue;
    const bar=new THREE.Mesh(new THREE.BoxGeometry(1,1,1),new THREE.MeshStandardMaterial({color:0xf0f0f0,roughness:.85}));
    bar.name=name+'_bar';marks.add(bar);
   }
   item.variants.set('marks',marks);
  }
  const h=item.height,forward=new THREE.Vector3(Math.sin(yaw),0,Math.cos(yaw));
  for(const bar of marks.children){
   const isHead=bar.name==='head_bar',part=item.parts[isHead?'head':'chest'];
   const bounds=part&&window.PoohHealth.box(THREE,part);
   const center=bounds?bounds.getCenter(new THREE.Vector3()):pos.clone().add(new THREE.Vector3(0,h*(isHead?.925:.72),0));
   const size=bounds?.getSize(new THREE.Vector3());
   const depth=size?(Math.abs(forward.x)*size.x+Math.abs(forward.z)*size.z)/2:(isHead?.068:.078)*h;
   bar.position.copy(center).addScaledVector(forward,depth+.004*h);bar.rotation.y=yaw;
   bar.scale.set((isHead?.10:.19)*h,(isHead?.021:.031)*h,.010*h);
  }
  return marks;
 }
 function release(oldModel){
  oldModel?.traverse(o=>{const item=sourceCache.get(o);if(!item)return;
   for(const variant of item.variants.values())variant.traverse(n=>{n.geometry?.dispose();n.material?.dispose?.();});
   sourceCache.delete(o);
  });
 }
 function withFigures(groups,edits,pose,work,locked){
  const restore=[],active=[];
  try{
   for(const group of groups.values()){
    const carrier=group.root,data=carrier.userData;
    if(!group.meshes.some(m=>{for(let n=m;n;n=n.parent)if(!n.visible)return false;return true;}))continue;
    const edit=edits.find(e=>e.representation&&e.nodes.includes(carrier.name));
    const request=edit?.representation||data.pooh_representation;
    if(state.project?.reference_materials?.enabled&&!['one','two'].includes(request))continue;
    let item=sourceCache.get(carrier);if(!item){item=sourceInfo(group);sourceCache.set(carrier,item);}
    if(!(item.height>0))continue;
    const pos=item.position();
    const choice=PoohPrevisStage.representation(request,item.action,!!data.pooh_crowd_member,PoohPrevisStage.frameFraction(pos.toArray(),item.height,pose));
    const tier=PoohPrevisStage.exportTier(locked,carrier,choice);
    const direction=item.forward.clone().applyQuaternion(carrier.getWorldQuaternion(new THREE.Quaternion()));
    const facing=(part,bar,otherwise)=>{
     if(!part||!bar)return otherwise;
     const v=bar.getWorldPosition(new THREE.Vector3()).sub(part.getWorldPosition(new THREE.Vector3()));
     return Math.hypot(v.x,v.z)>1e-8?Math.atan2(v.x,v.z):otherwise;
    };
    const yaw=facing(item.parts.chest,item.parts.chest_bar,Math.atan2(direction.x,direction.z));
    let proxy;
    if(tier===item.native){
     if(item.parts.chest_bar&&(tier==='one'||item.parts.head_bar))continue;
     proxy=facingMarks(item,pos,yaw);
    }else{
     proxy=item.variants.get(tier);
     if(!proxy){proxy=PoohFigure.build(THREE,'man',item.color,tier);item.variants.set(tier,proxy);}
     proxy.position.copy(pos);proxy.scale.setScalar(item.height/PoohPrevisStage.PERSON);proxy.rotation.y=yaw;
     PoohFigure.apply(THREE,proxy.userData.parts,{time:0,look:facing(item.parts.head,item.parts.head_bar,yaw)-yaw},PoohPrevisStage.reach);
     for(const m of group.meshes){if(m.userData.pooh_previs_part==='prop')continue;restore.push([m,m.material]);m.material=hiddenSurface;}
    }
    proxy.userData.stageActors=true;
    scene.add(proxy);proxy.updateMatrixWorld(true);shown.set(carrier,proxy);active.push([carrier,proxy]);
   }
   return work();
  }finally{
   for(const [carrier,proxy] of active){scene.remove(proxy);shown.delete(carrier);}
   for(const [m,material] of restore)m.material=material;
  }
 }
 function resolve(ref,marks){
  if(ref?.here===true)return {here:true};
  if(ref?.ground===true)return {ground:true};
  if(Array.isArray(ref)&&ref.length===3&&ref.every(Number.isFinite))return ref;
  const mark=ref&&typeof ref==='object'&&marks.find(m=>m.n===ref.mark);
  const group=mark?.group||window.poohStage.thing(typeof ref==='string'?ref:ref?.object);
  const obj=group&&model.getObjectByName(group.nodes[0]);
  if(obj)return {node:sourceName(obj),...(mark&&!mark.selected&&mark.points?.length?{point:mark.points[0]}:{})};
  if(mark?.points?.length)return mark.stand?.[0]||mark.points[0];
  throw Error('动作目标没有对应画面标记或场景物体');
 }
 function make(op,marks,doc){
  const group=marks.find(m=>m.selected&&m.group?.person&&(m.group.person.node===op.actor||m.group.id===op.actor))?.group;
  if(!group)throw Error('动作必须绑定本次选中的白模人物');
  if(!Array.isArray(op.beats)||!op.beats.length||op.beats.length>40)throw Error('动作需要 1 到 40 个节拍');
  const source=model.getObjectByName(group.nodes[0]);
  const actor=source?describe(source):group.person;
  const cameraAt=t=>{
   const shot=window.poohShotMode,cam=PoohPrevisStage.program(doc,t)||shot.activeCamera();
   const pose=cam&&shot.poseOf(cam,t);
   const aspect=doc.portrait?9/16:16/9,pov=doc.cameras.find(c=>c.id===cam)?.follow?.mode==='pov';
   if(pose?.target)return {position:pose.position,target:pose.target,fov:pose.fov,aspect,pov};
   // A camera new in this reply is not on the stage yet; the bake must still know the shot is through the actor's eyes.
   return {position:camera.position.toArray(),target:target.toArray(),fov:camera.fov,aspect:camera.aspect,...(pov?{pov}:{})};
  };
  const beats=op.beats.map(b=>({...b,...(b.poses?.length?{template:'poses'}:{}),target:resolve(b.target,marks),contacts:(b.contacts||[]).map(c=>({...c,at:resolve(c.at,marks)})),camera:cameraAt(b.start+.52*(b.end-b.start))}));
  return {actor:actor.node,representation:doc.set?.find(e=>e.nodes.includes(group.nodes[0]))?.representation||source?.userData.pooh_representation||'auto',initial:{position:actor.position,yaw:actor.yaw,height:actor.height},camera:cameraAt(0),beats};
 }
 let rough=null;
 function stop(plan){
  if(!rough||(plan&&rough.plan!==plan))return;
  const {group,hidden}=rough;
  for(const [part,visible] of hidden)part.visible=visible;scene.remove(group);
  group.traverse(n=>{n.geometry?.dispose();n.material?.dispose?.();});rough=null;requestDraw();
 }
 function displayPoint(ref,arrival,last,height){
  if(Array.isArray(ref))return ref;
  let obj;model.traverse(n=>{if(sourceName(n)===ref.node)obj=n;});
  if(!obj)throw Error('动作目标已经改变');
  const box=new THREE.Box3().setFromObject(obj),center=box.getCenter(new THREE.Vector3());
  const p=ref.point?new THREE.Vector3(...ref.point):center.clone(),floor=ref.point?p.y:box.min.y;
  const start=new THREE.Vector3(last[0],p.y,last[2]),along=p.clone().sub(start);
  if(along.lengthSq()&&['near','through'].includes(arrival)){
   const direction=along.clone().normalize(),hit=new THREE.Vector3();
   if(arrival==='near'){
    if(!ref.point&&new THREE.Ray(start,direction).intersectBox(box,hit))p.copy(hit);
    const distance=start.distanceTo(p);
    p.copy(start).addScaledVector(direction,Math.max(0,distance-.28*height));
   }else{
    const beyond=p.clone().addScaledVector(direction,box.getSize(new THREE.Vector3()).length()+height);
    if(new THREE.Ray(beyond,direction.clone().negate()).intersectBox(box,hit))p.copy(hit);
    p.addScaledVector(direction,.55*height);
   }
  }
  p.y=floor;return p.toArray();
 }
 function preview(plan){
  stop();let source;model.traverse(n=>{if(sourceName(n)===plan.actor&&person(n))source=n;});
  if(!source)throw Error('人物已经改变');
  const a=describe(source),g=new THREE.Group(),stage=PoohPrevisStage;
  const active=plan.beats.find(b=>!['stand','walk'].includes(b.template))||plan.beats[0];
  const tier=stage.representation(plan.representation,active.template,false,stage.frameFraction(a.position,a.height,active.camera||plan.camera));
  const figure=PoohFigure.build(THREE,'man',a.color,tier);
  figure.scale.setScalar(a.height/PoohPrevisStage.PERSON);figure.rotation.y=a.yaw*Math.PI/180;g.add(figure);
  let yaw=figure.rotation.y;
  const pts=[a.position],keys=[{t:0,p:a.position,yaw}];
  for(const b of plan.beats){
   const last=pts[pts.length-1],p=b.target.here||b.target.ground?last:displayPoint(b.target,b.arrival,last,a.height),moves=['walk','run','jump','vault','climb','sit'].includes(b.template)||(b.template==='poses'&&b.speed>0);
   const end=moves?p:last,dx=p[0]-last[0],dz=p[2]-last[2];
   const heading=Number.isFinite(b.body)?b.body*Math.PI/180:Math.hypot(dx,dz)>1e-8?Math.atan2(dx,dz):yaw;
   const span={beat:b,yaw,heading,distance:Math.hypot(end[0]-last[0],end[2]-last[2])/a.height};
   keys.push({t:b.start,p:last,...span},{t:b.end,p:end,...span});pts.push(end);yaw=heading;
  }
  const line=new THREE.Line(new THREE.BufferGeometry().setFromPoints(pts.map(p=>new THREE.Vector3(...p))),new THREE.LineBasicMaterial({color:0xffb933}));
  g.add(line);scene.add(g);const hidden=(splitIndex().get(source)?.tops||[source]).map(n=>[n,n.visible]);
  rough={plan,hidden,group:g,figure,keys,height:a.height};for(const [n] of hidden)n.visible=false;tick(0);requestDraw();
 }
 const limit=x=>Math.max(0,Math.min(1,x)),ease=x=>{x=limit(x);return x*x*(3-2*x);};
 function keyedPose(keys,u){
  const right=keys.findIndex(k=>k.at>=u),i=right<0?keys.length-1:right;
  const b=keys[i],a=keys[Math.max(0,i-1)],w=ease((u-a.at)/(b.at-a.at||1)),mix=(a,b)=>a+(b-a)*w;
  const h=PoohPrevisStage.PERSON,hip=mix(a.hip,b.hip)*h;
  const p={hip,lean:mix(a.lean,b.lean)*Math.PI/180};
  for(const [side,s] of [['L',1],['R',-1]]){
   const xyz=name=>a[name+'_'+side].map((v,i)=>mix(v,b[name+'_'+side][i])*h);
   const [hx,hz,hy]=xyz('hand'),[fx,fz,fy]=xyz('foot'),n=side.toLowerCase();
   p[n]=[-hx,hy-hip,hz];p['f'+n]=[-fx-.09*s,fy-.029*h,fz];
  }
  return p;
 }
 function tick(t){
  if(!rough)return;
  const {keys,figure,height}=rough;let i=0;while(i+1<keys.length&&keys[i+1].t<=t)i++;
  const a=keys[i],b=keys[i+1]||a,beat=a.beat;
  figure.position.fromArray(a.p).lerp(new THREE.Vector3(...b.p),b.t>a.t?limit((t-a.t)/(b.t-a.t)):0);
  if(!beat){PoohFigure.apply(THREE,figure.userData.parts,{time:0},PoohPrevisStage.reach);figure.rotation.y=a.yaw;return;}
  const duration=beat.end-beat.start,u=limit((t-beat.start)/duration),kind=beat.template;
  const angle=(x,y)=>Math.atan2(Math.sin(y-x),Math.cos(y-x));
  figure.rotation.y=a.yaw+angle(a.yaw,a.heading)*ease(kind==='turn'?u:6*u);
  const opts={time:u*duration,mix:[],look:Number.isFinite(beat.head)?angle(figure.rotation.y,beat.head*Math.PI/180):0};
  if(kind==='walk'||kind==='run'){
   const run=kind==='run',speed=beat.speed||a.distance/duration;
   const stride=(run?.83:.58)+.08*Math.min(run?4:2,speed);
   const cycles=a.distance>.01?Math.max(.5,Math.round(a.distance/stride*2)/2):Math.max(.5,duration*(run?1.7:1));
   const phase=cycles*u,duty=run?.38:.60;
   opts.walk=1;opts.speed=speed;opts.swing=-Math.cos(phase*2*Math.PI)* (run?.80:.48);opts.feet={};
   for(const [n,shift] of [['l',0],['r',.5]]){
    const at=(phase+shift)%1,swing=limit((at-duty)/(1-duty));
    const forward=(duty*.5-at+ease(swing))*stride*PoohPrevisStage.PERSON;
    opts.feet[n]={forward,y:Math.sin(Math.PI*swing)*(run?.23:.12)};
   }
  }else if(['jump','climb','vault'].includes(kind)){
   const arc=Math.sin(Math.PI*limit((u-.18)/.66)),wall=kind!=='jump';
   figure.position.y+=height*(wall?.25:.34)*arc;
   opts.mix=[[{hip:.82-.23*arc,lean:(wall?.52:.20)*arc,
    l:[.22,.16+.43*arc,.10+.32*arc],r:[-.22,.16+.40*arc,.10+.30*arc],
    fl:[0,.22*arc,.14*arc],fr:[0,.16*arc,-.16*arc]},1]];
  }else if(kind==='sit'||kind==='rise'){
   opts.seat=.51;opts.mix=[['sit',ease(kind==='sit'?u:1-u)]];
  }else if(kind==='fall'||kind==='get_up')opts.mix=[['lie',ease(kind==='fall'?u:1-u)]];
  else if(kind==='poses'&&beat.poses?.length)opts.mix=[[keyedPose(beat.poses,u),1]];
  else if(['wave','point','push','take'].includes(kind))opts.mix=[[kind==='take'?'hold':kind,ease(u*5)]];
  PoohFigure.apply(THREE,figure.userData.parts,opts,PoohPrevisStage.reach);
 }
 let loading=null;
 function sync(take){
  if(!state.project||state.preview||!model)return Promise.resolve();
  const project=state.project,path=take?.version===project.version?'evidence/motion/'+take.id+'/work/'+(take.editable?'editable.glb':'scene.glb'):project.model,key=project.id+'/'+path;
  if(loading?.key===key)return loading.promise;
  if(model.userData.loadedPath===path&&!loading)return Promise.resolve();
  const promise=loadAssets({reset:false,candidate:path}).finally(()=>{if(loading?.key===key)loading=null;});
  loading={key,promise};return promise;
 }
 const aliasMaps=new WeakMap();
 function oldPart(name){
  if(!model)return null;
  if(!aliasMaps.has(model)){const map=new Map();model.traverse(o=>{if(typeof o.userData.motion_old_parts==='string')try{
   for(const n of JSON.parse(o.userData.motion_old_parts))map.set(THREE.PropertyBinding.sanitizeNodeName(n),o);
  }catch{} });aliasMaps.set(model,map);}
  return aliasMaps.get(model).get(name);
 }
 return {person,root,release,withFigures,displayFor:carrier=>shown.get(carrier),parts:o=>splitIndex().get(o)?.tops||[o],describe,make,preview,stop,tick,sync,oldPart};
})();
