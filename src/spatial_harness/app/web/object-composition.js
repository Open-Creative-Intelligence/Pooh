/* Reversible geometry preview driven by the existing animated skeleton. */
(function(root){
 'use strict';
 const modes={original:'保留原结构',proxy:'整块代理 · 1 块',head_body:'头身组合 · 2 块',simple:'头身＋四肢 · 6 块'};
 function create(THREE,model){
  const actors=[],owned=new THREE.Group();owned.name='composition_preview';owned.userData.referenceHelper=true;model.add(owned);
  const sanitized=s=>THREE.PropertyBinding.sanitizeNodeName(s);
  const all=[];model.traverse(o=>all.push(o));
  for(const rig of all.filter(o=>/ body skeleton$|_body_skeleton$/.test(o.name))){
   const id=rig.name.replace(/ body skeleton$|_body_skeleton$/,''),descendants=[];rig.traverse(o=>descendants.push(o));
   const bone=(name)=>descendants.find(o=>o.isBone&&(o.name===name||new RegExp('^'+name+'_[0-9]+$').test(o.name)));
   const body=bone('body'),head=all.find(o=>o.isMesh&&o.name===sanitized(id+' head')),torso=all.find(o=>o.isMesh&&o.name===sanitized(id+' torso'));
   const limbs=['arm_L','arm_R','leg_L','leg_R'].map(name=>({name,nodes:[0,1,2].map(i=>bone(name+'_segment_'+i))}));
   if(!body||!head||!torso||limbs.some(l=>l.nodes.some(n=>!n)))continue;
   const meshes=all.filter(o=>o.isMesh&&o.name.startsWith(sanitized(id+' ')));
   const group=new THREE.Group();group.visible=false;owned.add(group);
   actors.push({id,label:'动态对象 '+(actors.length+1),rig,body,head,torso,limbs,meshes,group,mode:'original',visibility:new Map(),parts:[],initialized:false});
  }
  // Baked GLB exports may flatten the parts and animated root into siblings.
  // Match explicit actor names rather than assuming a bone hierarchy.
  for(const rig of all.filter(o=>/ blocking root$|_blocking_root$/.test(o.name))){
   const id=rig.name.replace(/ blocking root$|_blocking_root$/,''),find=part=>all.find(o=>o.isMesh&&sanitized(o.name)===sanitized(id+' '+part));
   const torso=find('torso'),head=find('head'),limbs=['arm_L','arm_R','leg_L','leg_R'].map(find);
   if(!torso||actors.some(a=>a.id===id))continue;
   const meshes=[torso,head,...limbs].filter(Boolean),group=new THREE.Group();group.visible=false;owned.add(group);
   actors.push({id,label:'动态对象 '+(actors.length+1),kind:'blocking',rig,body:rig,head:head||torso,torso,meshes,group,mode:'original',visibility:new Map(),parts:[],initialized:false,
    availableModes:['original','proxy',...(head?['head_body']:[]),...(head&&limbs.every(Boolean)?['simple']:[])]});
  }
  function frameMatrix(a){
   // Flattened exports can hide the helper root while its baked meshes remain
   // visible. Use its rigid frame; visibility comes from the rendered meshes.
   if(a.kind!=='blocking')return a.body.matrixWorld.clone();
   const local=new THREE.Matrix4().compose(a.body.position,a.body.quaternion,new THREE.Vector3(1,1,1));
   return a.body.parent?a.body.parent.matrixWorld.clone().multiply(local):local;
  }
  function initializeBlocking(a){
   const inv=frameMatrix(a).invert(),box=new THREE.Box3(),bodyBox=new THREE.Box3();
   for(const ob of a.meshes){const b=bodyBounds(ob,inv);box.union(b);if(ob!==a.head||a.head===a.torso)bodyBox.union(b);}
   const size=box.getSize(new THREE.Vector3());if(Math.min(size.x,size.y,size.z)<1e-7)return false;
   a.material=new THREE.MeshStandardMaterial({color:0xd9dce0,roughness:.85});a.copies=[];
   for(const source of a.meshes){const m=new THREE.Mesh(source.geometry.clone(),a.material);m.matrixAutoUpdate=false;m.userData.referenceHelper=true;a.group.add(m);a.parts.push(m);a.copies.push({source,mesh:m});}
   function block(b){const m=new THREE.Mesh(new THREE.BoxGeometry(1,1,1),a.material);m.position.copy(b.getCenter(new THREE.Vector3()));m.scale.copy(b.getSize(new THREE.Vector3()));m.userData.referenceHelper=true;a.group.add(m);a.parts.push(m);return m;}
   a.proxy=block(box);a.bodyPart=block(bodyBox);a.initialized=true;return true;
  }
  function bodyBounds(ob,inv){
   const box=new THREE.Box3(),p=ob.geometry.attributes.position;
   for(let i=0;i<p.count;i++)box.expandByPoint(new THREE.Vector3().fromBufferAttribute(p,i).applyMatrix4(ob.matrixWorld).applyMatrix4(inv));return box;
  }
  function initialize(a){
   if(a.kind==='blocking')return initializeBlocking(a);
   const inv=frameMatrix(a).invert(),tb=bodyBounds(a.torso,inv),hb=bodyBounds(a.head,inv),ts=tb.getSize(new THREE.Vector3()),hs=hb.getSize(new THREE.Vector3());
   if(Math.min(ts.x,ts.y,ts.z,hs.x,hs.y,hs.z)<1e-7)return false;
   const material=new THREE.MeshStandardMaterial({color:0xd9dce0,roughness:.85});a.material=material;
   function part(name,geometry){const m=new THREE.Mesh(geometry,material);m.name=a.id+' '+name+' preview';m.userData.referenceHelper=true;a.group.add(m);a.parts.push(m);return m;}
   a.headPart=part('head',new THREE.SphereGeometry(.5,16,12));a.headPart.position.copy(hb.getCenter(new THREE.Vector3()));a.headPart.scale.copy(hs);
   a.torsoPart=part('torso',new THREE.BoxGeometry(1,1,1));a.torsoPart.position.copy(tb.getCenter(new THREE.Vector3()));a.torsoPart.scale.copy(ts);
   const worldToBody=node=>node.getWorldPosition(new THREE.Vector3()).applyMatrix4(inv);
   let legLength=0,armReach=0;
   for(const l of a.limbs){const p=l.nodes.map(worldToBody);l.length=p[0].distanceTo(p[1])+p[1].distanceTo(p[2]);if(l.name.startsWith('leg'))legLength=Math.max(legLength,l.length);else armReach=Math.max(armReach,l.length);l.mesh=part(l.name,new THREE.CylinderGeometry(1,1,1,16));l.radius=ts.x*(l.name.startsWith('leg')?.16:.12);l.mesh.scale.set(l.radius,l.length,l.radius);}
   const low=tb.min.y-legLength,top=hb.max.y,center=(low+top)/2;
   a.proxy=part('proxy',new THREE.BoxGeometry(1,1,1));a.proxy.position.set(tb.getCenter(new THREE.Vector3()).x,center,tb.getCenter(new THREE.Vector3()).z);a.proxy.scale.set(ts.x+Math.min(armReach*.3,ts.x),top-low,Math.max(ts.z,hs.z));
   a.bodyPart=part('body',new THREE.BoxGeometry(1,1,1));a.bodyPart.position.set(a.proxy.position.x,(low+tb.max.y)/2,a.proxy.position.z);a.bodyPart.scale.set(a.proxy.scale.x,tb.max.y-low,a.proxy.scale.z);
   a.initialized=true;return true;
  }
  function restore(a){for(const [o,v] of a.visibility)o.visible=v;a.visibility.clear();a.group.visible=false;}
  function select(id,mode){const a=actors.find(x=>x.id===id);if(!a||!Object.hasOwn(modes,mode)||(a.availableModes&&!a.availableModes.includes(mode)))throw Error('Unsupported object composition');restore(a);a.mode=mode;if(mode!=='original')for(const o of a.meshes){a.visibility.set(o,o.visible);o.visible=false;}update();}
  function update(){
   if(!actors.some(a=>a.mode!=='original'))return;
   model.updateWorldMatrix(true,true);
   for(const a of actors){
    if(a.mode==='original'){a.group.visible=false;continue;}
    const sc=a.head.getWorldScale(new THREE.Vector3());const visible=Math.min(Math.abs(sc.x),Math.abs(sc.y),Math.abs(sc.z))>1e-7&&(a.visibility.get(a.head)!==false);
    if(!visible||(!a.initialized&&!initialize(a))){a.group.visible=false;continue;}
    a.group.visible=true;a.group.matrixAutoUpdate=false;a.group.matrix.copy(owned.matrixWorld.clone().invert().multiply(frameMatrix(a)));a.group.matrixWorldNeedsUpdate=true;
    a.parts.forEach(m=>{m.visible=false;});
    if(a.kind==='blocking'){
     const inv=frameMatrix(a).invert();
     for(const {source,mesh} of a.copies){mesh.matrix.copy(inv).multiply(source.matrixWorld);mesh.matrixWorldNeedsUpdate=true;mesh.visible=(a.mode==='simple'||(a.mode==='head_body'&&source===a.head))&&a.visibility.get(source)!==false;}
     a.proxy.visible=a.mode==='proxy';a.bodyPart.visible=a.mode==='head_body';continue;
    }

    if(a.mode==='proxy')a.proxy.visible=true;
    if(a.mode==='head_body'){a.headPart.visible=true;a.bodyPart.visible=true;}
    if(a.mode==='simple'){
     a.headPart.visible=true;a.torsoPart.visible=true;const inv=frameMatrix(a).invert();
     for(const l of a.limbs){const start=l.nodes[0].getWorldPosition(new THREE.Vector3()).applyMatrix4(inv),end=l.nodes[2].getWorldPosition(new THREE.Vector3()).applyMatrix4(inv),dir=end.sub(start);if(dir.lengthSq()<1e-12)continue;dir.normalize();l.mesh.visible=true;l.mesh.position.copy(start).addScaledVector(dir,l.length*.5);l.mesh.quaternion.setFromUnitVectors(new THREE.Vector3(0,1,0),dir);}
    }
   }
   owned.updateWorldMatrix(true,true);
  }
  function settings(){return actors.map(a=>({object_id:a.id,mode:a.mode,label:modes[a.mode]}));}
  function instructions(){const chosen=settings().filter(a=>a.mode!=='original');return chosen.length?'\n动态物体组合要求：'+chosen.map(a=>a.object_id+' 使用“'+a.label+'”').join('；')+'。这是用户选择的建模结构，不是姿态证据。保留原视频时间轴、对象身份、相机和场景位置；非人物按所选块数建模。人物一律生成完整关节人偶并保留四肢动作；选整块或头身两块时只把 carrier 的 pooh_representation 设为 one 或 two，作为导演台默认显示。部件简化不等于动作缩幅：保留可表达的主要动作发生时刻、方向、接触关系和整体位移，不自动套用克制动作系数。采用同一套固定尺寸模型连续运动，对对应视频帧检查投影，关键帧用可靠点云检查空间；缺失证据需标注。按对象实际类别处理，不套用人体解剖。生成可编辑的新候选并检查，不能把浏览器预览当成已修改 Blender 文件。':'';}
  return {actors,select,update,settings,instructions,dispose(){for(const a of actors){restore(a);for(const p of a.parts)p.geometry.dispose();a.material?.dispose();}model.remove(owned);}};
 }
 root.SpatialObjectComposition={create,modes};if(typeof module!=='undefined')module.exports={create,modes};
 if(typeof document==='undefined')return;
 let preview=null,storage='';
 const panel=document.createElement('details');panel.className='object-composition';panel.hidden=true;panel.open=true;
 const summary=document.createElement('summary');summary.textContent='动态物体组合';panel.append(summary);
 const object=document.createElement('select');object.setAttribute('aria-label','选择动态物体');panel.append(object);
 const choice=document.createElement('select');choice.setAttribute('aria-label','选择组合方式');for(const [value,label] of Object.entries(modes)){const o=document.createElement('option');o.value=value;o.textContent=label;choice.append(o);}panel.append(choice);
 const note=document.createElement('p');note.textContent='当前为组合预览，选择会随下一次生成请求提交。少部件会省略动作细节，不能修正错误姿态。模型文件仍保留原结构。';panel.append(note);
 const reset=document.createElement('button');reset.textContent='全部恢复原结构';panel.append(reset);
 const exportSettings=document.createElement('button');exportSettings.textContent='下载组合设置';panel.append(exportSettings);
 document.getElementById('viewport').append(panel);
 function persist(){try{localStorage.setItem(storage,JSON.stringify(preview.settings()));}catch{note.textContent='本地保存失败，请下载组合设置。';}}
 object.onchange=()=>{const actor=preview?.actors.find(a=>a.id===object.value);for(const option of choice.options)option.disabled=!!actor?.availableModes&&!actor.availableModes.includes(option.value);choice.value=preview?.settings().find(a=>a.object_id===object.value)?.mode||'original';};
 choice.onchange=()=>{if(!preview)return;preview.select(object.value,choice.value);persist();if(typeof draw==='function')draw();};
 reset.onclick=()=>{preview?.actors.forEach(a=>preview.select(a.id,'original'));choice.value='original';persist();if(typeof draw==='function')draw();};
 exportSettings.onclick=()=>{if(!preview)return;const url=URL.createObjectURL(new Blob([JSON.stringify({schema:'spatial-object-composition-v1',project_id:state.project.id,model_version:state.project.version,objects:preview.settings(),preview_only:true},null,2)],{type:'application/json'}));const a=document.createElement('a');a.href=url;a.download='object-composition.json';a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);};
 root.spatialObjectComposition={update(){preview?.update();},instructions(){return preview?.instructions()||'';},state(){return preview?.settings()||[];},dispose(){preview?.dispose();preview=null;panel.hidden=true;},loadedScene(){this.dispose();if(!model)return;preview=create(THREE,model);storage='spatial-composition:'+state.project.id+':'+state.project.version;object.replaceChildren();for(const a of preview.actors){const o=document.createElement('option');o.value=a.id;o.textContent=a.label;object.append(o);}panel.hidden=!preview.actors.length;try{for(const s of JSON.parse(localStorage.getItem(storage)||'[]'))if(preview.actors.some(a=>a.id===s.object_id)&&Object.hasOwn(modes,s.mode)&&(!preview.actors.find(a=>a.id===s.object_id).availableModes||preview.actors.find(a=>a.id===s.object_id).availableModes.includes(s.mode)))preview.select(s.object_id,s.mode);}catch{}object.onchange();}};
})(typeof window!=='undefined'?window:globalThis);
