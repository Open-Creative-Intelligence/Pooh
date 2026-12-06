/* Display-only dynamic-object classification and local bounds. No project writes.
   Evidence order: explicit animal/person metadata and role records, existing person
   rigs, then transform tracks / animated ancestors / Child Of targets. Cameras and
   lights never qualify. Names are a fallback for legacy GLBs without extras. */
(function(global){
 const animal=/\b(cat|kitten|dog|puppy|panda|horse|pony|bear|tiger|lion|wolf|fox|rabbit|deer|cow|sheep|bird|owl|monkey|animal|garfield)\b|猫|狗|马|熊|虎|狮|狼|狐狸|兔|鹿|牛|羊|鸟|猴|动物/i;
 const human=/\b(person|human|actor|man|woman|boy|girl|runner|student)\b|人物|人偶|演员|行人|男人|女人/i;
 const prop=/(?:^|[ _-])(held|prop|staff|blade|sword|weapon|bag|box|cup)(?:[ _-]|$)|道具|武器|手杖|刀|剑/;
 const name=n=>n.userData?.name||n.name||'';
 const norm=s=>String(s||'').toLowerCase().replace(/[_ .-]+/g,' ').trim();
 const matches=(n,key)=>{const s=norm(name(n)),k=norm(key);return k&&(s===k||s.startsWith(k+' '));};
 function kind(data={},label=''){const text=norm([data.asset_label,data.segmentation_class,data.semantic_class,data.category,data.species,data.semantic_identity,data.asset_role,data.role,label].filter(x=>typeof x==='string').join(' '));return animal.test(text)?'animal':data.pooh_actor||data.kind==='actor'||human.test(text)?'actor':null;}
 function records(packets){
  const out=[];
  for(const packet of packets.filter(Boolean)){
   for(const [id,a] of Object.entries(packet.actors||{}))out.push({id,...a,kind:kind(a)||'actor',reason:'actor record'});
   for(const a of [...(Array.isArray(packet.objects)?packet.objects:[]),...(packet.components||[])])out.push({...a,kind:kind(a,a.label||a.name||a.id),reason:'object/segmentation record'});
  }return out;
 }
 function dynamicObjects(T,model,options={}){
  if(!model){
   const d=options.stage;if(!d)return [];
   return [...d.actors.map(a=>({id:a.id,kind:'actor',reasons:['director actor record']})),...d.props.flatMap(p=>{const species=kind(p,p.name);return species==='animal'||p.held||p.keys.length>1?[{id:p.id,kind:species==='animal'?'animal':'prop',reasons:[species==='animal'?'director animal record':p.held?'held by director actor':'director transform keys']}]:[];}),...d.crowds.map(c=>({id:c.id,kind:'crowd',reasons:['director crowd record']}))];
  }
  const nodes=[];model.traverse(n=>{if(n!==model)nodes.push(n);});
  const excluded=n=>n.isCamera||n.isLight||n.userData?.referenceHelper||n.userData?.blocksProxy;
  const keyed=new Set(),evidence=new Map();
  for(const clip of model.animations||[])for(const track of clip.tracks){try{const b=T.PropertyBinding.parseTrackName(track.name),n=T.PropertyBinding.findNode(model,b.nodeName);if(n&&!excluded(n)&&['position','quaternion','rotation','scale','morphTargetInfluences'].includes(b.propertyName)){keyed.add(n);evidence.set(n,'animation track: '+b.propertyName);}}catch{}}
  const meta=new Map();for(const r of options.records||[]){for(const n of nodes)if((r.id&&n.userData?.spatial_id===r.id)||matches(n,r.node||r.name||r.id))meta.set(n,r);}
  const character=new Map(),groups=[],owner=new Map();
  function add(root,meshes,type,reason,record={}){
   meshes=[...new Set(meshes)].filter(n=>n.isMesh&&!excluded(n));if(!meshes.length)return null;
   const g={id:root.uuid,root,meshes,kind:type,name:record.label||record.semantic_identity||record.name||record.id||root.userData?.asset_label||name(root),reasons:[reason],height:record.height||root.userData?.pooh_person_height,color:record.color||root.userData?.identity_color,front:record.front||root.userData?.front_axis};groups.push(g);for(const m of meshes)owner.set(m,g);return g;
  }
  const descendants=n=>{const a=[];n.traverse(m=>{if(m.isMesh)a.push(m);});return a;};
  // Role records also join legacy split armatures by their exact track prefix.
  for(const r of options.records||[]){if(!r.kind)continue;const ns=nodes.filter(n=>matches(n,r.node||r.name||r.id));if(!ns.length)continue;const carrier=ns.find(n=>keyed.has(n)&&/root|skeleton/i.test(name(n)))||ns.find(n=>/torso|chest(?:.mesh)?$/i.test(name(n)))||ns.find(n=>/root|skeleton/i.test(name(n)))||ns[0];const g=add(carrier,ns.flatMap(descendants),r.kind,r.reason||'role record',r);if(g)for(const n of ns)character.set(n,g);}
  for(const n of nodes){if(excluded(n)||character.has(n))continue;let k=kind({...meta.get(n),...n.userData});let why='asset metadata';
   if(!k&&options.person?.(n)){k='actor';why='existing person rig';}
   if(!k&&n.userData?.motion_profile==='blocking-v1'){k='actor';why='blocking actor root';}
   if(!k&&kind({},name(n))){k=kind({},name(n));why='legacy semantic node name';}
   if(!k)continue;let parent=n.parent,covered=false;while(parent&&parent!==model){if(character.has(parent)){covered=true;break;}parent=parent.parent;}if(covered)continue;
   const g=add(n,(options.parts?.(n)||[n]).flatMap(descendants),k,why,meta.get(n)||{});if(g)character.set(n,g);
  }
  function animated(n){for(let p=n;p&&p!==model;p=p.parent)if(keyed.has(p)||character.has(p))return p;return null;}
  // A held prop remains a separate object rather than being swallowed by its actor.
  for(const n of nodes){if(excluded(n))continue;const r=meta.get(n)||{},text=norm(name(n)),parent=n.parent;
   const isProp=r.asset_role==='prop'||n.userData?.asset_role==='prop'||prop.test(text);
   const constraints=r.constraints||n.userData?.constraints||[];
   const follow=constraints.find(c=>/CHILD_OF/i.test(c.type||'')&&nodes.some(p=>(name(p)===(typeof c.target==='string'?c.target:c.target?.name))&&animated(p)));
   if(!(isProp&&animated(n)||follow))continue;
   if(parent&&prop.test(norm(name(parent))))continue;
   const ms=descendants(n);if(!ms.length)continue;
   for(const g of groups)g.meshes=g.meshes.filter(m=>!ms.includes(m));
   add(n,ms,'prop',follow?'Child Of constraint on animated object':keyed.has(n)?evidence.get(n):'parented to animated character');
  }
  for(const n of nodes){if(!n.isMesh||excluded(n)||owner.has(n))continue;const a=animated(n);if(!a)continue;
   let root=a;if(root.isBone)root=n;
   let g=groups.find(g=>g.root===root&&g.kind==='prop');if(!g)g=add(root,[],'prop',evidence.get(a)||'animated parent');
   if(!g){g={id:root.uuid,root,meshes:[],kind:'prop',name:name(root),reasons:[evidence.get(a)||'animated parent']};groups.push(g);}g.meshes.push(n);owner.set(n,g);
  }
  return groups.filter(g=>g.meshes.length);
 }
 const median=values=>{const a=values.filter(Number.isFinite).sort((a,b)=>a-b);return a.length?(a[Math.floor((a.length-1)/2)]+a[Math.floor(a.length/2)])/2:0;};
 function dimensions(samples,type,height){
  const size=[0,1,2].map(i=>median(samples.map(s=>s.size[i]))),center=[0,1,2].map(i=>median(samples.map(s=>s.center[i])));
  if(type==='actor'){
   const h=height>0?height:size[1];size[1]=h;
   size[0]=Math.min(size[0]||h*.28,h*.38);size[2]=Math.min(size[2]||h*.19,h*.30);
   center[1]=median(samples.map(s=>s.center[1]-s.size[1]/2))+h/2;
  }
  return {size:size.map(x=>Math.max(1e-6,x)),center};
 }
 function rigidFrame(T,root){root.updateWorldMatrix(true,false);const p=new T.Vector3(),q=new T.Quaternion(),s=new T.Vector3();root.matrixWorld.decompose(p,q,s);return new T.Matrix4().compose(p,q,new T.Vector3(1,1,1));}
 function objectFrame(T,g){
  const frame=rigidFrame(T,g.root);if(g.kind==='prop')return frame;
  const p=new T.Vector3(),q=new T.Quaternion(),scale=new T.Vector3();frame.decompose(p,q,scale);
  if(!g.basis){
   let direction=new T.Vector3(0,0,1).applyQuaternion(q);if(Math.hypot(direction.x,direction.z)<.5)direction.set(0,1,0).applyQuaternion(q);
   const face=g.meshes.find(m=>/chest.facing|chest.bar|body.facing/i.test(name(m))),torso=g.meshes.find(m=>/chest.mesh|torso|fixed.size.body/i.test(name(m)));
   if(face&&torso){const a=localBox(T,[face],new T.Matrix4()).getCenter(new T.Vector3()),b=localBox(T,[torso],new T.Matrix4()).getCenter(new T.Vector3());if(Math.hypot(a.x-b.x,a.z-b.z)>1e-7)direction.copy(a).sub(b);}
   const upright=new T.Quaternion().setFromAxisAngle(new T.Vector3(0,1,0),Math.atan2(direction.x,direction.z));g.basis=q.clone().invert().multiply(upright);
  }
  return new T.Matrix4().compose(p,q.multiply(g.basis),new T.Vector3(1,1,1));
 }
 function localBox(T,meshes,frame){
  const b=new T.Box3(),inv=frame.clone().invert(),v=new T.Vector3(),base=v.clone(),delta=v.clone();
  for(const n of meshes){if(Math.abs(n.matrixWorld.determinant())<1e-18)continue;const g=n.geometry;if(!g?.attributes?.position)continue;const matrix=inv.clone().multiply(n.matrixWorld),pos=g.attributes.position,morph=g.morphAttributes.position;
   if(!n.isSkinnedMesh&&!morph?.length){if(!g.boundingBox)g.computeBoundingBox();const box=g.boundingBox;for(const x of [box.min.x,box.max.x])for(const y of [box.min.y,box.max.y])for(const z of [box.min.z,box.max.z])b.expandByPoint(v.set(x,y,z).applyMatrix4(matrix));}
   else for(let i=0;i<pos.count;i++){base.fromBufferAttribute(pos,i);v.copy(base);morph?.forEach((a,k)=>{const w=n.morphTargetInfluences[k];if(w){delta.fromBufferAttribute(a,i);if(!g.morphTargetsRelative)delta.sub(base);v.addScaledVector(delta,w);}});if(n.isSkinnedMesh)n.boneTransform(i,v);b.expandByPoint(v.applyMatrix4(matrix));}
  }return b;
 }
 function sample(T,g){
  const frame=objectFrame(T,g),body=g.kind==='actor'?g.meshes.filter(m=>!/(arm|hand|blade|staff|sword)/i.test(name(m))):g.meshes;
  const box=localBox(T,body.length?body:g.meshes,frame),torso=g.kind==='actor'?body.filter(m=>/chest|torso/i.test(name(m))):[];
  const size=box.getSize(new T.Vector3()).toArray(),center=box.getCenter(new T.Vector3()).toArray();
  if(torso.length){const core=localBox(T,torso,frame),s=core.getSize(new T.Vector3());size[0]=s.x;size[2]=s.z;center[0]=(core.min.x+core.max.x)/2;center[2]=(core.min.z+core.max.z)/2;}
  return {size,center};
 }
 function front(T,g,shape){
  if(Array.isArray(g.front)&&g.front.length===3)return g.front;
  const head=g.meshes.find(m=>/head|facing/i.test(name(m)));if(head){const b=localBox(T,[head],objectFrame(T,g)),v=b.getCenter(new T.Vector3()).sub(new T.Vector3(...shape.center));if(Math.hypot(v.x,v.z)>Math.max(shape.size[0],shape.size[2])*.08)return Math.abs(v.x)>Math.abs(v.z)?[Math.sign(v.x),0,0]:[0,0,Math.sign(v.z)];}
  return g.kind==='animal'&&shape.size[0]>shape.size[2]?[1,0,0]:[0,0,1];
 }
 const api={dynamicObjects,records,kind,median,dimensions,rigidFrame,objectFrame,localBox,sample,front,name};if(typeof module!=='undefined')module.exports=api;global.PoohBlocksCore=api;
})(globalThis);
