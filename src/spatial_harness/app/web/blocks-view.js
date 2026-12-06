/* Temporary render dressing; source geometry, selection and saved plays stay intact. */
'use strict';
(()=>{
 const C=PoohBlocksCore,T=THREE,$=id=>document.getElementById(id),tr=s=>window.poohI18n?.t(s)||s;
 let pid=null,source=null,wanted=false,suspended=0,preparing=null,ready=false,epoch=0,groups=[],savedMaterials=null;
 const shapeCache=new WeakMap(),proxies=new Map(),root=new T.Group(),hidden=new T.MeshBasicMaterial({visible:false});root.name='Blocks display';root.userData.stageActors=true;root.userData.blocksProxy=true;root.visible=false;scene.add(root);
 const cube=new T.BoxGeometry(1,1,1),edges=new T.EdgesGeometry(cube),triangle=new T.BufferGeometry().setAttribute('position',new T.Float32BufferAttribute([-.16,-.12,0,.16,-.12,0,0,.16,0],3));
 const active=()=>wanted&&ready&&!suspended;
 const button=document.createElement('button');button.id='blocks-toggle';button.type='button';button.textContent='体块';button.title='动态物体用方块显示';button.setAttribute('aria-pressed','false');button.style.cssText='flex:none;width:auto;padding:0 10px;min-height:28px;border-radius:8px;font:12px var(--p-font);background:var(--p-control);color:var(--p-text-2)';
 const host=$('workspace-views')||$('view-title')?.parentElement;host?.append(button);
 const message=()=>active()?'当前为体块显示，导出的预演片也是方块':'当前为正常显示，导出的预演片也是正常模型';
 function notify(){button.style.background=wanted?'var(--p-active)':'var(--p-control)';button.style.color=wanted?'var(--p-accent)':'var(--p-text-2)';button.setAttribute('aria-pressed',String(wanted));button.disabled=!!preparing;button.textContent=tr(preparing?'正在准备体块…':'体块');window.dispatchEvent(new CustomEvent('pooh-blocks-change'));window.poohLibrary?.refresh();requestDraw();}
 function clear(){for(const g of proxies.values()){g.traverse(o=>{if(o.material){o.material.map?.dispose();o.material.dispose();}});root.remove(g);}proxies.clear();}
 async function metadata(m,project){
  const paths=['work/appearance-observations.json','work/scene-index.json','work/scene-understanding.json'];
  const packets=await Promise.all(paths.map(async path=>{try{const r=await workbenchFetch(`/api/projects/${project}/files/${path}`);return r.ok?await r.json():null;}catch{return null;}}));
  return C.records(packets);
 }
 async function prepare(){
  if(ready)return;if(preparing)return preparing;const m=model,id=pid,token=++epoch;if(!m){ready=true;return;}
  const job=(async()=>{
   const records=await metadata(m,id);if(token!==epoch)return;
   const found=C.dynamicObjects(T,m,{records,person:n=>window.poohMotion?.person(n),parts:n=>window.poohMotion?.person(n)?poohMotion.parts(n):[n]});
   const snapshots=[];m.traverse(n=>snapshots.push([n,n.position.clone(),n.quaternion.clone(),n.scale.clone(),n.morphTargetInfluences?.slice()]));
   const clips=m.animations||[],duration=Math.max(0,...clips.map(c=>c.duration)),player=clips.length?SpatialAnimation.player(T,m,clips):null,samples=found.map(()=>[]);
   // Sample every 30 fps frame once per model version. This cache is never recomputed during playback.
   try{const count=Math.max(1,Math.ceil(duration*30)+1);for(let i=0;i<count;i++){player?.seek(Math.min(duration,i/30));m.updateMatrixWorld(true);found.forEach((g,j)=>{if(g.root.getWorldScale(new T.Vector3()).lengthSq()>1e-12){const s=C.sample(T,g);if(s.size.every(Number.isFinite)&&s.size.some(x=>x>0))samples[j].push(s);}});}}
   finally{player?.dispose();for(const [n,p,q,s,morph] of snapshots){n.position.copy(p);n.quaternion.copy(q);n.scale.copy(s);if(morph)n.morphTargetInfluences.splice(0,morph.length,...morph);}m.updateMatrixWorld(true);}
   if(token!==epoch)return;groups=found.map((g,i)=>{const shape=C.dimensions(samples[i],g.kind,g.height);return {...g,shape,front:C.front(T,g,shape),sampleCount:samples[i].length};});ready=true;
  })();preparing=job;notify();try{await job;}catch(e){wanted=false;window.poohShotMode?.say(e.message);}finally{if(preparing===job)preparing=null;notify();}
 }
 async function set(value){if(window.poohFilmExport?.info().busy)return;wanted=!!value;try{localStorage.setItem('pooh-blocks:'+pid,String(wanted));}catch{}if(wanted)await prepare();notify();return active();}
 button.onclick=()=>set(!wanted);
 function label(text,height){const c=document.createElement('canvas');c.width=512;c.height=80;const ink=c.getContext('2d');ink.fillStyle='#101722d9';ink.fillRect(0,0,512,80);ink.font='38px sans-serif';ink.textAlign='center';ink.fillStyle='#fff';ink.fillText(String(text).slice(0,32),256,54,490);const map=new T.CanvasTexture(c),s=new T.Sprite(new T.SpriteMaterial({map,depthTest:true,transparent:true}));s.scale.set(height*.55,height*.086,1);return s;}
 function proxy(key,shape,color,title,front){
  const signature=JSON.stringify([shape,color,title,front]);let g=proxies.get(key);if(g&&g.userData.signature===signature)return g;
  if(g){root.remove(g);g.traverse(n=>{n.material?.map?.dispose();n.material?.dispose();});}
  g=new T.Group();g.userData.signature=signature;g.userData.blocksProxy=true;
  const box=new T.Mesh(cube,new T.MeshStandardMaterial({color,roughness:.85}));box.scale.fromArray(shape.size);box.position.fromArray(shape.center);g.add(box);
  const outline=new T.LineSegments(edges,new T.LineBasicMaterial({color:0x203047,transparent:true,opacity:.6}));outline.scale.copy(box.scale);outline.position.copy(box.position);g.add(outline);
  const mark=new T.Mesh(triangle,new T.MeshBasicMaterial({color:0xffefac,side:T.DoubleSide,toneMapped:false})),dir=new T.Vector3(...front).normalize();
  const axis=Math.abs(dir.x)>.5?0:2;mark.position.copy(box.position).addScaledVector(dir,shape.size[axis]*.505);mark.quaternion.setFromUnitVectors(new T.Vector3(0,0,1),dir);mark.scale.setScalar(Math.min(shape.size[1],shape.size[axis===0?2:0])*1.7);g.add(mark);
  if(title){const s=label(title,shape.size[1]);s.userData.blockName=true;s.position.set(shape.center[0],shape.center[1]+shape.size[1]*.61,shape.center[2]);g.add(s);}
  root.add(g);proxies.set(key,g);return g;
 }
 // Crowds remain instanced: three draw calls for any number of people.
 const edgePositions=[];for(let axis=0;axis<3;axis++)for(const a of [-.5,.5])for(const b of [-.5,.5]){const size=[.009,.009,.009],offset=[0,0,0];size[axis]=1;offset[(axis+1)%3]=a;offset[(axis+2)%3]=b;const g=new T.BoxGeometry(...size).toNonIndexed(),p=g.attributes.position;for(let i=0;i<p.count;i++)edgePositions.push(p.getX(i)+offset[0],p.getY(i)+offset[1],p.getZ(i)+offset[2]);g.dispose();}
 const crowdEdges=new T.BufferGeometry().setAttribute('position',new T.Float32BufferAttribute(edgePositions,3));
 function crowdProxy(id,people,u){
  const key='crowd/'+id;let g=proxies.get(key);if(g&&g.userData.count!==people.length){root.remove(g);g.traverse(o=>o.material?.dispose());g=null;}
  if(!g){g=new T.Group();g.userData.count=people.length;const specs=[[cube,new T.MeshStandardMaterial({roughness:.85})],[crowdEdges,new T.MeshBasicMaterial({color:0x203047,transparent:true,opacity:.6})],[triangle,new T.MeshBasicMaterial({color:0xffefac,side:T.DoubleSide})]];for(const [geometry,material] of specs){const mesh=new T.InstancedMesh(geometry,material,people.length);mesh.frustumCulled=false;g.add(mesh);}root.add(g);proxies.set(key,g);}
  const matrix=new T.Matrix4(),q=new T.Quaternion(),v=new T.Vector3(),scale=new T.Vector3(),up=new T.Vector3(0,1,0),offset=new T.Vector3();
  people.forEach((p,i)=>{const h=p.height*u;q.setFromAxisAngle(up,p.yaw);v.set(p.x,p.y+h/2,p.z);scale.set(h*.28,h,h*.19);matrix.compose(v,q,scale);g.children[0].setMatrixAt(i,matrix);g.children[0].setColorAt(i,new T.Color(p.color));g.children[1].setMatrixAt(i,matrix);offset.set(0,0,h*.096).applyQuaternion(q);matrix.compose(v.add(offset),q,scale.setScalar(h*.42));g.children[2].setMatrixAt(i,matrix);});
  for(const m of g.children){m.instanceMatrix.needsUpdate=true;if(m.instanceColor)m.instanceColor.needsUpdate=true;}g.visible=true;return g;
 }
 const visible=n=>{for(;n;n=n.parent)if(!n.visible)return false;return true;};
 function tint(g){if(g.color)return g.color;if(g.kind==='prop')return '#8b929d';if(g.kind==='animal')return '#c89b61';const m=g.meshes.find(m=>/chest|torso|jacket/i.test(C.name(m)))||g.meshes[0],mat=Array.isArray(m?.material)?m.material[0]:m?.material;const color=mat?.color;return color&&Math.max(color.r,color.g,color.b)-Math.min(color.r,color.g,color.b)>.08?color:['#5899c7','#d38c52','#8ca96b','#ad80bb'][Math.max(0,groups.indexOf(g))%4];}
 function frame(work){
  if(!active()||savedMaterials)return work();const materials=[],shown=[];root.visible=true;for(const p of proxies.values())p.visible=false;
  function dress(key,shape,color,title,front,matrix,meshes){if(!meshes.some(m=>visible(m)&&m.getWorldScale(new T.Vector3()).lengthSq()>1e-12))return;const p=proxy(key,shape,color,title,front);p.matrixAutoUpdate=false;p.matrix.copy(matrix);p.visible=true;shown.push(p);for(const m of meshes){materials.push([m,m.material]);m.material=hidden;}}
  for(const g of groups)dress(g.id,g.shape,tint(g),g.kind==='actor'?g.name:null,g.front,C.objectFrame(T,g),g.meshes);
  const stage=window.poohStage,health=stage?.healthScene(),u=stage?.doc.scale.units||1;
  if(health){const staged=new Map(C.dynamicObjects(T,null,{stage:stage.doc}).map(g=>[g.id,g]));
   for(const a of stage.doc.actors){const g=health.figures.get(a.id);if(!g)continue;const h=a.height*u,meshes=[];g.traverse(m=>{if(m.isMesh&&m!==g.userData.pick)meshes.push(m);});dress('actor/'+a.id,{size:[h*.28,h,h*.19],center:[0,h/2,0]},a.color,a.name,[0,0,1],C.rigidFrame(T,g),meshes);}
   for(const p of stage.doc.props){const classified=staged.get(p.id);if(!classified)continue;const entry=health.props.get(p.id);if(!entry)continue;const g=entry.group,ms=[];g.traverse(m=>{if(m.isMesh)ms.push(m);});let shape=shapeCache.get(g);if(!shape){shape=C.dimensions([C.sample(T,{root:g,meshes:ms,kind:'prop'})],'prop');shapeCache.set(g,shape);}dress('prop/'+p.id,shape,classified.kind==='animal'?'#c89b61':'#8b929d',null,[0,0,1],C.rigidFrame(T,g),ms);}
   for(const [id,c] of health.crowds){if(!c.meshes.some(visible))continue;for(const m of c.meshes){materials.push([m,m.material]);m.material=hidden;}shown.push(crowdProxy(id,c.people,u));}
  }
  savedMaterials=materials;root.updateMatrixWorld(true);
  try{return work();}finally{for(const [m,material] of materials)m.material=material;root.visible=false;savedMaterials=null;}
 }
 function withoutNames(work){
  if(!root.visible)return work();
  const hiddenNames=[];
  for(const block of proxies.values()){
   if(!block.visible)continue;
   const name=block.children.find(child=>child.userData.blockName);
   if(name?.visible){name.visible=false;hiddenNames.push(name);}
  }
  try{return work();}finally{for(const name of hiddenNames)name.visible=true;}
 }
 function without(work){suspended++;const saved=savedMaterials,was=root.visible;if(saved){for(const [m,mat] of saved)m.material=mat;root.visible=false;}try{return work();}finally{if(saved){for(const [m] of saved)m.material=hidden;root.visible=was;}suspended--;}}
 function sync(){const project=state.project?.id||null;if(project===pid&&source===model)return;pid=project;source=model;epoch++;preparing=null;ready=false;groups=[];clear();try{wanted=localStorage.getItem('pooh-blocks:'+pid)==='true';}catch{wanted=false;}if(wanted)prepare();else notify();}
 function report(){return groups.map(g=>({name:g.name,kind:g.kind,reasons:g.reasons,nodes:g.meshes.map(C.name),size:g.shape.size,center:g.shape.center,front:g.front,frames:g.sampleCount})).concat(window.poohStage?C.dynamicObjects(T,null,{stage:poohStage.doc}).map(g=>({...g,name:[...poohStage.doc.actors,...poohStage.doc.props,...poohStage.doc.crowds].find(x=>x.id===g.id)?.name})):[]);}
 window.poohBlocks={active,set,prepare,frame,without,withoutNames,message,report,sync,info:()=>({enabled:wanted,ready,preparing:!!preparing,objects:groups.length})};
 window.addEventListener('pooh-language',notify);setInterval(sync,400);sync();
})();
