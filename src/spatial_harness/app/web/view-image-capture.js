/* Freeze both scenes at the same time and off-axis projection. Pass IDs are shared across versions. */
'use strict';
window.poohViewCapture=(()=>{
 const V=()=>new THREE.Vector3();
 function pixels(target){
  const bytes=new Uint8Array(target.width*target.height*4);
  renderer.readRenderTargetPixels(target,0,0,target.width,target.height,bytes);
  return bytes;
 }
 function png(bytes,w,h,gray=false){
  const canvas=document.createElement('canvas');canvas.width=w;canvas.height=h;
  const ctx=canvas.getContext('2d'),out=ctx.createImageData(w,h);
  for(let y=0;y<h;y++){
   const from=(h-1-y)*w,to=y*w;
   if(gray){for(let x=0;x<w;x++){const k=(to+x)*4,v=bytes[from+x];out.data[k]=out.data[k+1]=out.data[k+2]=v;out.data[k+3]=255;}}
   else out.data.set(bytes.subarray(from*4,(from+w)*4),to*4);
  }
  ctx.putImageData(out,0,0);return canvas.toDataURL('image/png');
 }
 function owner(mesh,root){
  let top=mesh;
  for(let n=mesh;n&&n!==root;n=n.parent){
   if(mesh.userData.prop&&n===mesh.parent)return n;
   if(n.userData.asset_label||n.userData.primitive||n.userData.pick?.userData.actor)return n;
   top=n;
  }
  return top;
 }
 function identity(node,root){
  const d=node.userData;
  if(d.asset_id&&!String(d.asset_id).startsWith('layout-'))return 'asset/'+d.asset_id;
  if(node.children[0]?.userData.prop)return 'prop/'+node.children[0].userData.prop;
  if(d.primitive)return 'draft/'+d.primitive.id;
  if(d.pick?.userData.actor)return 'actor/'+d.pick.userData.actor;
  let parts=[];
  for(let n=node;n&&n!==root;n=n.parent){
   const siblings=n.parent?.children.filter(k=>k.name===n.name)||[];
   parts.unshift(n.name+'#'+siblings.indexOf(n));
  }
  return parts.join('/');
 }
 function fingerprint(mesh,add){
  // Include internal mesh/rig transforms and geometry, including edits that preserve the box.
  for(const x of mesh.matrixWorld.elements)add(x);
  const g=mesh.geometry,attr=g.attributes.position;
  for(let i=0;i<attr.count;i++){add(attr.getX(i));add(attr.getY(i));add(attr.getZ(i));}
  if(mesh.isInstancedMesh)for(const x of mesh.instanceMatrix.array)add(x);
  if(g.index)for(let i=0;i<g.index.count;i++)add(g.index.getX(i));
  for(const x of mesh.morphTargetInfluences||[])add(x);
  if(mesh.isSkinnedMesh)for(const bone of mesh.skeleton.bones)for(const x of bone.matrixWorld.elements)add(x);
 }
 function renderObjects(world,roots,cam,target,small,registry,guides,prefix,time,sourceCam=null){
  const rows=new Map(),saved=[],materials=[],hidden=[];
  const health=window.PoohHealth;
  world.updateMatrixWorld(true);
  for(const root of roots)root.traverseVisible(mesh=>{
   if(!mesh.isMesh){if(mesh.isLine||mesh.isPoints||mesh.isSprite)hidden.push(mesh);return;}
   const own=Array.isArray(mesh.material)?mesh.material[0]:mesh.material;
   if(!own?.visible||own.transparent&&own.opacity<.15||own.depthWrite===false){hidden.push(mesh);return;}
   const node=owner(mesh,root),key=identity(node,root),d=node.userData;
   if(!registry.has(key))registry.set(key,registry.size+1);
   const id=registry.get(key),actorId=d.pick?.userData.actor;
   const stage=window.poohStage?.doc,actor=actorId&&stage?.actors.find(a=>a.id===actorId);
   const prop=mesh.userData.prop&&stage?.props.find(p=>p.id===mesh.userData.prop);
   const keyframe=actor?.keys?.filter(k=>k.t<=time).at(-1);
   const look=stage?.actors.find(a=>a.id===keyframe?.look)?.name||keyframe?.look;
   if(!rows.has(id))rows.set(id,{id,asset_label:d.asset_label||actor?.name||prop?.name||d.primitive?.name||node.name||key,
    person:!!(actor||d.pooh_actor||d.pooh_pose_track),animal:!!(d.animal||d.pooh_animal),prop:!!prop,held_by:d.pooh_held_by||prop?.held_by||null,track:d.pooh_pose_track||d.pooh_settle_track||d.source_track||d.source_track_id||d.track_id||d.asset_id,
    action:[keyframe?.act,keyframe?.hands].filter(Boolean).join(', ')||d.pooh_action,gaze:look||d.pooh_gaze||null,
    box:new THREE.Box3(),node,meshes:[],shape:2166136261,occluded_by:[],relations:[]});
   const row=rows.get(id);
   row.meshes.push(mesh);row.box.union(health?.box?health.box(THREE,mesh):new THREE.Box3().setFromObject(mesh));
   fingerprint(mesh,x=>{row.shape=Math.imul(row.shape^Math.round(x*10000),16777619)>>>0;});
   saved.push([mesh,mesh.material]);
  });
  function pass(kind){
   for(const row of rows.values())for(const mesh of row.meshes){
    const opts={side:THREE.DoubleSide,skinning:!!mesh.isSkinnedMesh,morphTargets:!!mesh.morphTargetInfluences,toneMapped:false};
    let mat;
    if(kind==='ids'){
     mat=new THREE.MeshBasicMaterial({...opts,color:row.id,blending:THREE.NoBlending});
     mat.onBeforeCompile=s=>{s.fragmentShader=s.fragmentShader.replace('#include <color_fragment>','');};
    }
    else if(kind==='depth')mat=new THREE.MeshDepthMaterial({...opts,depthPacking:THREE.RGBADepthPacking});
    else{
     mat=new THREE.MeshNormalMaterial(opts);
     if(kind==='render')mat.onBeforeCompile=s=>{s.fragmentShader=s.fragmentShader.replace('packNormalToRGB( normal )','vec3(0.48 + 0.44 * max(dot(normal,normalize(vec3(-0.45,0.75,0.65))),0.0))');};
    }
    materials.push(mat);mesh.material=mat;
   }
   renderer.setClearColor(kind==='ids'?0:kind==='depth'?0xffffff:0x292c30,1);
   renderer.setRenderTarget(target);renderer.clear();renderer.render(world,cam);return pixels(target);
  }
  let depth;
  function palette(bytes,k){return (bytes[k]<<16)|(bytes[k+1]<<8)|bytes[k+2];}
  try{
   hidden.forEach(m=>m.visible=false);
   guides[prefix?'before':'render']=png(pass('render'),target.width,target.height);
   if(!prefix){
    guides.normal=png(pass('normal'),target.width,target.height);
    depth=PoohStudioCore.encodeLogDepth(PoohStudioCore.decodePackedDepth(pass('depth'),cam.near,cam.far));
    guides.depth=png(depth.pixels,target.width,target.height,true);
   }
   const idBytes=pass('ids');
   guides[prefix+'ids']=png(idBytes,target.width,target.height);
   if(sourceCam){
    renderer.clear();renderer.render(world,sourceCam);
    guides[prefix+'source-ids']=png(pixels(target),target.width,target.height);
   }
   if(!prefix){
    renderer.setRenderTarget(small);renderer.render(world,cam);const all=pixels(small);
    const seen=new Set();for(let i=0;i<all.length;i+=4)seen.add(palette(all,i));
    for(const [mesh] of saved)mesh.material.visible=false;
    for(const row of rows.values()){
     if(!seen.has(row.id))continue;
     for(const m of row.meshes)m.material.visible=true;
     renderer.clear();renderer.render(world,cam);const solo=pixels(small),blocked=new Set();
     for(let i=0;i<all.length;i+=4)if(palette(solo,i)===row.id){const top=palette(all,i);if(top&&top!==row.id)blocked.add(top);}
     row.occluded_by=[...blocked];for(const m of row.meshes)m.material.visible=false;
    }
   }
   const objects=[];
   for(const row of rows.values()){
    const {box,node,meshes,...entry}=row;
    entry.anchor=node.getWorldPosition(V()).toArray();entry.center=box.getCenter(V()).toArray();entry.min=box.min.toArray();entry.max=box.max.toArray();
    entry.skeleton=[];
    const bones=new Set();
    for(const mesh of meshes)if(mesh.isSkinnedMesh)for(const bone of mesh.skeleton.bones)bones.add(bone);
    for(const bone of bones)if(bones.has(bone.parent)&&!/(eye|mouth|jaw|finger|thumb|lip|brow)/i.test(bone.name+' '+bone.parent.name))entry.skeleton.push([bone.parent.getWorldPosition(V()).toArray(),bone.getWorldPosition(V()).toArray()]);
    if(entry.person){
     const parts=new Map(meshes.map(m=>[m.userData.pooh_previs_part||m.name.split('__').at(-1),m]));
     if(!entry.skeleton.length){
      const links=[['hips','chest'],['chest','head'],['chest','upper_arm_L'],['upper_arm_L','forearm_L'],['forearm_L','hand_L'],['chest','upper_arm_R'],['upper_arm_R','forearm_R'],['forearm_R','hand_R'],['hips','thigh_L'],['thigh_L','shin_L'],['shin_L','foot_L'],['hips','thigh_R'],['thigh_R','shin_R'],['shin_R','foot_R']];
      for(const [a,b] of links)if(parts.has(a)&&parts.has(b))entry.skeleton.push([parts.get(a).getWorldPosition(V()).toArray(),parts.get(b).getWorldPosition(V()).toArray()]);
     }
     const shoulder=parts.get('chest');
     if(shoulder&&parts.has('head')){
      const chestY=shoulder.getWorldPosition(V()).y;
      const raised=['hand_L','hand_R'].filter(k=>parts.get(k)?.getWorldPosition(V()).y>chestY+.04*(entry.max[1]-entry.min[1]));
      if(raised.length)entry.action=[entry.action,'raised '+raised.join(' and ')+' (posed rig)'].filter(Boolean).join(', ');
     }
     const meta=node.userData;
     if(meta.pooh_pose_times&&meta.pooh_follow_part_evidence){
      try{const keys=Object.entries(JSON.parse(meta.pooh_pose_times)),at=keys.sort((a,b)=>Math.abs(a[1]-time)-Math.abs(b[1]-time))[0];
       if(at&&Math.abs(at[1]-time)<.06){const evidence=JSON.parse(meta.pooh_follow_part_evidence)[at[0]];
        if(evidence)entry.pose_evidence={source_index:at[0],mask_supported:evidence.mask_supported_2d||[],inferred:evidence.inferred||[]};}
      }catch{} // Older GLBs have no per-frame observation record.
     }
     const chest=meshes.find(m=>/(?:^|__)chest$/.test(m.name)),bar=meshes.find(m=>/(?:^|__)chest_bar$/.test(m.name));
     const head=meshes.find(m=>/(?:^|__)head$/.test(m.name)),hb=meshes.find(m=>/(?:^|__)head_bar$/.test(m.name));
     if(chest&&bar)entry.front=bar.getWorldPosition(V()).sub(chest.getWorldPosition(V())).normalize().toArray();
     else if(node.userData.pick?.userData.actor)entry.front=V().set(0,0,1).applyQuaternion(node.getWorldQuaternion(new THREE.Quaternion())).toArray();
     if(!entry.gaze&&head&&hb){const gaze=hb.getWorldPosition(V()).sub(head.getWorldPosition(V())).transformDirection(cam.matrixWorldInverse);
      entry.gaze='head points '+(Math.abs(gaze.x)>Math.abs(gaze.z)?gaze.x>0?'screen right':'screen left':gaze.z>0?'toward camera':'away from camera')+' (inferred gaze)';}
    }
    // Semantic part bounds are geometric guides, not inferred facial landmarks.
    const detailBoxes=new Map();
    for(const mesh of meshes){
     const name=mesh.userData.pooh_previs_part||mesh.userData.name||mesh.name;
     const head=/(?:^|[_.])(head|face|ear|eye|brow|mouth|muzzle|chin|nose)(?:[_.]|$)/i.test(name);
     const hand=/(?:^|[_.])(hand|paw)(?:[_.]|$)/i.test(name);
     if(!head&&!hand)continue;
     const kind=head?'head':'hand',key=head?'head':name;
     if(!detailBoxes.has(key))detailBoxes.set(key,{kind,box:new THREE.Box3(),screen:[Infinity,Infinity,-Infinity,-Infinity]});
     const detail=detailBoxes.get(key);detail.box.union(new THREE.Box3().setFromObject(mesh));
     // Use the deformed vertices, not the much larger world-axis box of a rotated head.
     const attr=mesh.geometry.attributes.position,morphs=mesh.geometry.morphAttributes.position||[],v=V(),baseVertex=V(),delta=V();
     for(let i=0;i<attr.count;i++){
      baseVertex.fromBufferAttribute(attr,i);v.copy(baseVertex);
      for(let k=0;k<morphs.length;k++){const weight=mesh.morphTargetInfluences?.[k]||0;if(!weight)continue;delta.fromBufferAttribute(morphs[k],i);if(!mesh.geometry.morphTargetsRelative)delta.sub(baseVertex);v.addScaledVector(delta,weight);}
      if(mesh.isSkinnedMesh)mesh.boneTransform(i,v);
      v.applyMatrix4(mesh.matrixWorld);if(v.clone().applyMatrix4(cam.matrixWorldInverse).z>=0)continue;v.project(cam);
      const px=(v.x*.5+.5)*target.width,py=(.5-v.y*.5)*target.height;
      detail.screen[0]=Math.min(detail.screen[0],px);detail.screen[1]=Math.min(detail.screen[1],py);detail.screen[2]=Math.max(detail.screen[2],px);detail.screen[3]=Math.max(detail.screen[3],py);
     }
    }
    for(const bone of bones){
     if(!/(head|hand|wrist)/i.test(bone.name)||/(finger|thumb)/i.test(bone.name))continue;
     const kind=/head/i.test(bone.name)?'head':'hand';
     if([...detailBoxes.values()].some(v=>v.kind===kind))continue;
     const radius=(entry.max[1]-entry.min[1])*(kind==='head'?.11:.045),point=bone.getWorldPosition(V());
     detailBoxes.set(bone.name,{kind,box:new THREE.Box3(point.clone().addScalar(-radius),point.clone().addScalar(radius))});
    }
    entry.detail_regions=[...detailBoxes.values()].map(v=>({kind:v.kind,min:v.box.min.toArray(),max:v.box.max.toArray(),screen_box:v.screen?.every(Number.isFinite)?v.screen:undefined}));
    const headBox=[...detailBoxes.values()].find(v=>v.kind==='head');
    if(headBox){
     const center=headBox.box.getCenter(V()),front=entry.front?V().fromArray(entry.front):null;
     // Animal face direction can be observed from nose relative to head mass.
     const nose=meshes.find(m=>/(?:^|[_.])nose(?:[_.]|$)/i.test(m.userData.name||m.name));
     if(!front&&nose){const d=new THREE.Box3().setFromObject(nose).getCenter(V()).sub(center);if(d.lengthSq()>1e-8)entry.front=d.normalize().toArray();}
     if(entry.front)entry.head_direction=[center.toArray(),center.clone().addScaledVector(V().fromArray(entry.front),headBox.box.getSize(V()).length()*.45).toArray()];
    }
    if(node.userData.pooh_held_by)entry.relations.push('held by '+node.userData.pooh_held_by+' · '+node.userData.pooh_held_hand);
    else for(let n=node.parent;n&&n!==world;n=n.parent)if(/hand/i.test(n.name)){entry.relations.push('attached to '+n.name);break;}
    objects.push(entry);
   }
   return {objects,depth};
  }finally{for(const [mesh,mat] of saved)mesh.material=mat;hidden.forEach(m=>m.visible=true);materials.forEach(m=>m.dispose());}
 }
 async function capture(basePath,shot,baseVersion){
  if(!model||state.layer!=='model')throw Error('请先打开白模场景');
  const loaded=model,base=await loadPersonScene(basePath);
  const frozen=new THREE.Scene();frozen.add(base);
  let player=null;
  try{
   if(model!==loaded)throw Error('场景版本已变化，请重新取景');
   window.spatialSceneAnimation?.pause();draw();camera.updateMatrixWorld(true);
   const cam=camera.clone(),vp=renderer.getViewport(new THREE.Vector4());
   if(shot){cam.position.fromArray(shot.pose.position);cam.quaternion.fromArray(shot.pose.quaternion);cam.aspect=shot.aspect;cam.fov=shot.pose.fov;cam.updateProjectionMatrix();if(shot.pose.projection_matrix){cam.projectionMatrix.fromArray(shot.pose.projection_matrix);cam.projectionMatrixInverse.copy(cam.projectionMatrix).invert();}}
   cam.updateMatrixWorld(true);
   const w=1024,h=Math.max(16,Math.min(2048,Math.round(w/(shot?.aspect||vp.z/vp.w))));
   const time=shot?.time??window.spatialSceneAnimation?.state()?.clip_time_seconds??0;
   const cameraData={position:cam.position.toArray(),quaternion:cam.quaternion.toArray(),projection_matrix:cam.projectionMatrix.toArray(),width:w,height:h,time_seconds:time};
   const source=await api('/api/projects/'+state.project.id+'/view-images/source-camera',{method:'POST',
    body:JSON.stringify({camera:cameraData,base_version:baseVersion,scene_scale:Math.max(.001,span)})});
   if(model!==loaded)throw Error('场景版本已变化，请重新取景');
   let sourceCam=null;
   if(source.pose){
    sourceCam=cam.clone();const mat=new THREE.Matrix4().set(...source.pose.flat());
    sourceCam.position.setFromMatrixPosition(mat);sourceCam.quaternion.setFromRotationMatrix(mat);sourceCam.updateMatrixWorld(true);
    sourceCam.projectionMatrix.copy(SpatialAnimation.projectionMatrix(THREE,source,cam.near,cam.far));
    sourceCam.projectionMatrixInverse.copy(sourceCam.projectionMatrix).invert();
   }
   player=SpatialAnimation.player(THREE,base,base.animations||[]);player.seek(time);
   const target=new THREE.WebGLRenderTarget(w,h),small=new THREE.WebGLRenderTarget(160,Math.max(16,Math.round(160*h/w)));
   const saved={target:renderer.getRenderTarget(),scissor:renderer.getScissor(new THREE.Vector4()),test:renderer.getScissorTest(),color:renderer.getClearColor(new THREE.Color()),alpha:renderer.getClearAlpha(),override:scene.overrideMaterial,background:scene.background,fog:scene.fog,tone:renderer.toneMapping,encoding:renderer.outputEncoding};
   const guides={},registry=new Map(),hidden=[],sourceProjections=[];let current,previous;
   try{
    scene.background=scene.fog=scene.overrideMaterial=null;renderer.toneMapping=THREE.NoToneMapping;renderer.outputEncoding=THREE.LinearEncoding;renderer.setScissorTest(false);
    const sourceTarget=new THREE.WebGLRenderTarget(384,384),depthMaterial=new THREE.MeshDepthMaterial({depthPacking:THREE.RGBADepthPacking,side:THREE.DoubleSide,skinning:true,morphTargets:true});
    const nonMeshes=[];base.traverse(n=>{if(n.visible&&(n.isLine||n.isPoints||n.isSprite)){nonMeshes.push(n);n.visible=false;}});
    try{
     frozen.overrideMaterial=depthMaterial;
     for(const sourceEntry of source.cameras||[]){
      const source=sourceEntry;
      const sc=cam.clone(),mat=new THREE.Matrix4().set(...source.pose.flat());
      sc.position.setFromMatrixPosition(mat);sc.quaternion.setFromRotationMatrix(mat);sc.updateMatrixWorld(true);
      sc.projectionMatrix.copy(SpatialAnimation.projectionMatrix(THREE,source,sc.near,sc.far));
      sc.projectionMatrixInverse.copy(sc.projectionMatrix).invert();
      player.seek(source.clip_time||0);frozen.updateMatrixWorld(true);
      sourceTarget.setSize(384,Math.max(16,Math.round(384*source.height/source.width)));
      renderer.setRenderTarget(sourceTarget);renderer.setClearColor(0xffffff,1);renderer.clear();renderer.render(frozen,sc);
      const values=PoohStudioCore.decodePackedDepth(pixels(sourceTarget),sc.near,sc.far);
      if(!values.some(v=>v>0))continue;
      const encoded=PoohStudioCore.encodeLogDepth(values);
      sourceProjections.push({camera_index:source.camera_index,depth:png(encoded.pixels,sourceTarget.width,sourceTarget.height,true),encoding:{z_min:encoded.zMin,z_max:encoded.zMax}});
     }
    }finally{frozen.overrideMaterial=null;nonMeshes.forEach(n=>n.visible=true);sourceTarget.dispose();depthMaterial.dispose();player.seek(time);}
    previous=renderObjects(frozen,[base],cam,target,small,registry,guides,'before-',time,sourceCam);
    const frame=()=>{
     const roots=[];
     for(const o of scene.children){
      if(o===model||o.name==='Pooh blockout'||o.userData.stageActors){if(o.visible)roots.push(o);}
      else if(o.visible){hidden.push(o);o.visible=false;}
     }
     current=renderObjects(scene,roots,cam,target,small,registry,guides,'',time,sourceCam);
    };
    if(shot&&shot.director!==false&&window.poohStage)poohStage.frame(time,()=>poohStage.without(shot.pose.pov,frame),shot.pose);else frame();
   }finally{
    hidden.forEach(o=>o.visible=true);scene.overrideMaterial=saved.override;scene.background=saved.background;scene.fog=saved.fog;renderer.toneMapping=saved.tone;renderer.outputEncoding=saved.encoding;
    renderer.setRenderTarget(saved.target);renderer.setViewport(vp);renderer.setScissor(saved.scissor);renderer.setScissorTest(saved.test);renderer.setClearColor(saved.color,saved.alpha);target.dispose();small.dispose();draw();
   }
   return {guides,camera:cameraData,annotation_source:source.source,source_projections:sourceProjections,
    objects:current.objects,before_objects:previous.objects,scene_scale:Math.max(.001,span),units_per_metre:window.poohStage?.doc.scale.calibrated?poohStage.doc.scale.units:null,
    depth_encoding:{kind:'log_camera_z_u8',z_min:current.depth.zMin,z_max:current.depth.zMax},draft:poohSceneTools.snapshot()};
  }finally{player?.dispose();dispose(base);}
 }
 return {capture};
})();

