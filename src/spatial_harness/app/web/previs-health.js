/* Read the posed scene and the camera that would actually render. No video seeks, saves or model calls. */
(function(global){
 const round=x=>Math.round(x*10000)/10000;
 const trackKey=o=>{for(let n=o;n;n=n.parent){const m=/^(p\d+-o\d+)(?:[ _]|$)/i.exec(n.userData?.track_id||n.userData?.name||n.name||'');if(m)return m[1];}return null;};
 const visible=o=>{for(;o;o=o.parent)if(!o.visible)return false;return true;};
 const pathKey=(model,thing,info,set)=>JSON.stringify([model,thing.id,thing.nodes,info?.duration||0,info?.clips||0,set]);
 function systemIssue(issues,before=[]){
  const previous=new Set(before.map(i=>JSON.stringify([i.code,i.name])));
  const i=issues.find(i=>i.system)||issues.find(i=>previous.has(JSON.stringify([i.code,i.name])));
  return i?'这看起来是系统问题。'+format(i):null;
 }
 function groups(model,motion){
  const by=new Map(),owner=new Map();
  model?.traverse(o=>{if(!o.isMesh)return;const root=motion?.root(o),track=trackKey(o);
   if(!root)return;const id=track||root.userData.spatial_id||root.name||root.uuid;
   if(!by.has(id))by.set(id,{id,name:track||root.userData.asset_label||root.name,root,meshes:[]});
   const g=by.get(id);g.meshes.push(o);owner.set(o,g);
  });
  return {by,owner};
 }
 // Three r128's Box3 uses bind-pose and morph envelopes. Use the vertices actually drawn.
 function box(T,o,sole=false){
  const geom=o.geometry,morph=geom.morphAttributes.position,attr=geom.attributes.position;
  if(!sole&&!o.isSkinnedMesh&&!morph?.length){if(!geom.boundingBox)geom.computeBoundingBox();return geom.boundingBox.clone().applyMatrix4(o.matrixWorld);}
  const bounds=new T.Box3(),v=new T.Vector3(),base=v.clone(),d=v.clone(),p=v.clone(),mat=new T.Matrix4(),idx=new T.Vector4(),weights=idx.clone();
  for(let i=0;i<attr.count;i++){base.fromBufferAttribute(attr,i);v.copy(base);
   morph?.forEach((a,k)=>{const w=o.morphTargetInfluences[k];if(w){d.fromBufferAttribute(a,i);if(!geom.morphTargetsRelative)d.sub(base);v.addScaledVector(d,w);}});
   if(o.isSkinnedMesh){p.copy(v).applyMatrix4(o.bindMatrix);idx.fromBufferAttribute(geom.attributes.skinIndex,i);weights.fromBufferAttribute(geom.attributes.skinWeight,i);v.set(0,0,0);
    for(let k=0;k<4;k++){const w=weights.getComponent(k);if(w){const j=idx.getComponent(k);mat.multiplyMatrices(o.skeleton.bones[j].matrixWorld,o.skeleton.boneInverses[j]);v.addScaledVector(d.copy(p).applyMatrix4(mat),w);}}
    v.applyMatrix4(o.bindMatrixInverse);}
   v.applyMatrix4(o.matrixWorld);if(sole&&v.y<bounds.min.y)bounds.sole=v.clone();bounds.expandByPoint(v);
  }return bounds;
 }
 function body(T,meshes,headNode,footNodes){
  const all=new T.Box3(),centres=[],parts=[],feet=[];let head=null,coarse=null,low=null;
  for(const mesh of meshes){
   const tagName=mesh.userData.pooh_previs_part||mesh.userData.name||mesh.name||'';
   const isFoot=footNodes?.includes(mesh)||/(?:foot|shoe|leg)(?:[ _.-]?[LR])?$/i.test(tagName);
   const b=box(T,mesh,isFoot);if(b.isEmpty())continue;all.union(b);const mid=b.getCenter(new T.Vector3()),tag=mesh.userData.pooh_previs_part||mesh.userData.name||mesh.name||'';
   if(mesh===headNode||/^(?:.*[ _-])?(?:head|skull)$/i.test(tag))head=mid;
   if(!head&&/head/i.test(tag)){coarse=mid.clone();coarse.y=b.max.y-(b.max.y-b.min.y)*.10;}
   const sole=b.sole||mid.clone();sole.y=b.min.y;if(!low||sole.y<low.y)low=sole;
   if(isFoot)feet.push(sole);
   centres.push(mid);parts.push(tag||mesh.userData.kind||'身体');
  }
  if(all.isEmpty())return null;
  const h=all.max.y-all.min.y,c=all.getCenter(new T.Vector3());if(!(h>0))return null;
  head=head||coarse||new T.Vector3(c.x,all.max.y-.075*h,c.z);
  return {box:all,head,height:h,feet:feet.length?feet:[low],centres,parts,meshes};
 }
 function times(doc,duration){
  const t=new Set([0,round(duration)]);
  for(let i=1;i<duration*4;i++)t.add(i/4);
  for(const item of [...doc.actors,...doc.cameras,...(doc.crowds||[]),...(doc.props||[])])for(const key of item.keys||[])if(key.t>=0&&key.t<=duration)t.add(key.t);
  for(const cut of doc.cuts)if(cut.t<=duration){t.add(cut.t);t.add(Math.max(0,cut.t-.001));}
  return [...t].sort((a,b)=>a-b);
 }
 function capture(env){
  const {doc,T,duration}=env,issues=[],samples=[],prior=new Map(),sizes=new Map(),floating=new Map(),missing=new Set();
  function fail(code,name,time,value,unit,system=false){issues.push({code,name,time:round(time),value:round(value),unit,system});}
  const physics=env.solidCheck(),lastBody=new Map();
  const sourceKeys=Object.fromEntries(doc.cameras
   .filter(c=>/^(source-camera-|location-shot-)/.test(c.id)&&!c.follow&&c.keys?.length)
   .map(c=>[c.id,JSON.stringify([c.keys,c.aspect,doc.portrait,doc.scale?.units])]));
  for(const t of times(doc,duration)){
   env.sample(t,people=>{
    physics.update?.();const row={time:t,people:{},cameras:{},calibrated:[]};
    for(const [id,b] of people){const h=b.stature||b.height;
     row.people[id]=[...b.head.toArray(),b.height,...b.feet.flatMap(p=>p.toArray())].map(round);
     const offsets=b.feet.map(p=>{const y=env.floor(p,h);return y==null?null:(p.y-y)/h;}).filter(x=>x!==null);
     if(!offsets.length){if(!missing.has(id)){fail('无可测支撑面',b.name,t,0,'处');missing.add(id);}}
     else{const d=Math.min(...offsets);if(d<-.025)fail('脚底陷入支撑面',b.name,t,d,'身高');
      if(d>.05){if(!floating.has(id))floating.set(id,t);if(t-floating.get(id)>=.35||duration===0)fail('双脚持续离地',b.name,t,d,'身高');}else floating.delete(id);}
     const old=lastBody.get(id);for(const [j,p] of b.centres.entries()){const hit=physics(p,h,b)||(old?.[j]&&physics.swept?.(old[j],p,h));if(hit){fail('身体进入实体 '+hit.name,b.name,t,hit.depth/h,'身高'+(b.parts?.[j]?'（'+b.parts[j]+'）':''));break;}}
     lastBody.set(id,b.centres);
    }
    for(const cam of doc.cameras){
     const pose=env.pose(cam,t),name=cam.name||cam.id;
     if(!pose||!pose.position.every(Number.isFinite)){fail('机位无可用姿态',name,t,0,'个',true);continue;}
     row.cameras[cam.id]=[...pose.position,...pose.quaternion,pose.fov].map(round);
     if(pose.intr)row.calibrated.push(cam.id);
     const f=cam.follow;if(!f||!['pov','follow'].includes(f.mode))continue;
     const b=env.subject(f,people);if(!b){fail('找不到跟随对象',name,t,0,'个',true);continue;}
     const h=b.stature||b.height,eye=new T.Vector3(...pose.position);
     if(f.mode==='pov'){
      const dist=eye.distanceTo(b.head)/h;if(dist>.10001)fail('第一视角偏离头部',name,t,dist,'身高',true);
      const old=prior.get(cam.id);if(old){const dy=b.head.clone().sub(old.head),dc=eye.clone().sub(old.eye);if(dy.length()>.1*h&&dc.length()<dy.length()*.1)fail('人物移动但机位停住',name,t,dy.length()/h,'身高',true);}
      prior.set(cam.id,{eye,head:b.head.clone()});
      const own=env.exposed(pose,b);row.cameras[cam.id].push(round(dist),own);if(own)fail('第一视角未隐藏自身部件',name,t,own,'件',true);
     }else{
      const camera=new T.PerspectiveCamera(pose.fov,doc.portrait?9/16:16/9,.00001,1e6);camera.position.copy(eye);camera.quaternion.fromArray(pose.quaternion);camera.updateMatrixWorld();
      const center=b.box.getCenter(new T.Vector3()),ndc=center.clone().project(camera),corners=[];
      for(const x of [b.box.min.x,b.box.max.x])for(const y of [b.box.min.y,b.box.max.y])for(const z of [b.box.min.z,b.box.max.z])corners.push(new T.Vector3(x,y,z).project(camera).y);
      const size=(Math.max(...corners)-Math.min(...corners))/2;
      row.cameras[cam.id].push(round(ndc.x),round(ndc.y),round(size));
      const frustum=new T.Frustum().setFromProjectionMatrix(new T.Matrix4().multiplyMatrices(camera.projectionMatrix,camera.matrixWorldInverse));
      if(!frustum.intersectsBox(b.box))fail('跟随对象出画',name,t,Math.max(Math.abs(ndc.x),Math.abs(ndc.y),Math.abs(ndc.z)),'NDC',true);
      if(env.blocker&&frustum.intersectsBox(b.box)){
       const points=[b.head,center,...b.centres,...b.feet].filter(p=>frustum.containsPoint(p));
       if(points.length&&env.blocker){
        const blockers=points.map(p=>env.blocker(eye,p));if(blockers.every(Boolean))fail('跟随对象被遮挡 '+blockers[0],name,t,points.length,'个采样点');
       }
      }
      const s=sizes.get(cam.id)||{min:size,max:size};s.min=Math.min(s.min,size);s.max=Math.max(s.max,size);sizes.set(cam.id,s);
      if(s.max>0&&(s.max-s.min)/s.max>.5)fail('跟随画幅变化',name,t,(s.max-s.min)/s.max,'比例',true);
     }
    }
    samples.push(row);
   });
  }
  for(const fps of [24,25,30])for(const c of doc.cuts){if(!c.t||c.t>=duration)continue;const frame=Math.ceil(c.t*fps-1e-6),ranges=env.ranges(fps);
   if(frame<env.frameCount(fps)&&(!ranges.some(r=>r[0]===frame)||env.program(frame/fps)!==c.camera))fail('剪辑帧与机位切换不符',c.camera,c.t,frame,'帧@'+fps,true);
   else if(fps===24&&env.program((frame-1)/fps)===c.camera&&!env.sourceCut?.(c.t))fail('剪辑点前后仍是同一机位',c.camera,c.t,frame,'帧@'+fps);}
  return {samples,issues,duration,sourceKeys};
 }
 function compare(a,b){
  const out=[];const same=(x,y)=>JSON.stringify(x)===JSON.stringify(y);
  if(!same(a.films||[],b.films||[]))out.push({code:'加载前后导出影片变化',name:'MP4',time:0,value:(b.films||[]).length,unit:'部影片',system:true});
  for(let i=0;i<Math.max(a.samples.length,b.samples.length);i++){const x=a.samples[i],y=b.samples[i];if(!x||!y||x.time!==y.time){out.push({code:'加载前后采样时刻变化',name:'时间轴',time:x?.time??y.time,value:b.samples.length-a.samples.length,unit:'个采样',system:true});break;}
   for(const k of ['people','cameras'])for(const id of new Set([...Object.keys(x[k]),...Object.keys(y[k])]))if(!same(x[k][id],y[k][id])){
    // A source shot can gain calibrated intrinsics after its initial preview.
    // Ignore that transition only while the saved shot keys stay the same.
    if(k==='cameras'&&x.cameras[id]&&y.cameras[id]&&a.sourceKeys?.[id]&&a.sourceKeys[id]===b.sourceKeys?.[id]&&
       !x.calibrated?.includes(id)&&y.calibrated?.includes(id))continue;
    const diff=x[k][id]&&y[k][id]?Math.max(...x[k][id].map((v,j)=>Math.abs(v-y[k][id][j]))):1;
    out.push({code:'加载前后姿态变化',name:id,time:x.time,value:round(diff),unit:'最大分量差',system:true});}}
  if(!same(a.issues,b.issues)){
   const key=i=>JSON.stringify([i.name,i.time,i.code]),first=new Map(a.issues.map(i=>[key(i),i])),last=new Map(b.issues.map(i=>[key(i),i]));
   for(const k of new Set([...first.keys(),...last.keys()])){const before=first.get(k),after=last.get(k);if(same(before,after))continue;
    const i=after||before;out.push({...i,code:'加载前后检查结果变化 · '+i.code,unit:i.unit+'（初检 '+(before?.value??'无此异常')+'，复检 '+(after?.value??'无此异常')+'）',system:true});}
  }
  return out;
 }
 // Cast against closed geometry in both directions; an open reconstruction sheet has no proven interior.
 function colliders(T,objects,dynamic=[]){
  const ray=new T.Raycaster(),direction=new T.Vector3(.91,.217,.354).normalize();
  const material=new T.MeshBasicMaterial({side:T.DoubleSide});
  const moving=new Set(dynamic);
  const items=[...new Set([...objects,...dynamic])].map(object=>{
   const proxy=new T.Mesh(object.geometry,material);proxy.matrixWorld.copy(object.matrixWorld);
   return {object,proxy,name:object.userData.display_name||object.name,box:box(T,object)};
  });
  const hits=(item,p,d,h)=>{
   ray.set(p,d);return ray.intersectObject(item.proxy,false).filter((v,i,arr)=>!i||v.distance-arr[i-1].distance>h*1e-5);
  };
  function inside(p,h){
   const tolerance=h*.012;
   for(const item of items){
    if(!item.box.containsPoint(p))continue;
    const forward=hits(item,p,direction,h);
    if(!(forward.length%2)||forward[0].distance<=tolerance)continue;
    const back=hits(item,p,direction.clone().negate(),h);
    if(back.length%2&&back[0].distance>tolerance)return {name:item.name,depth:Math.min(forward[0].distance,back[0].distance)};
   }
   return null;
  }
  inside.update=()=>{for(const item of items)if(moving.has(item.object)){
   item.proxy.matrixWorld.copy(item.object.matrixWorld);item.box=box(T,item.object);
  }};
  inside.swept=(p,q,h)=>{
   const dir=q.clone().sub(p),length=dir.length(),tol=h*.012;if(length<=tol*2)return null;dir.divideScalar(length);
   const segment=new T.Box3().setFromPoints([p,q]);
   for(const item of items){
    if(!segment.intersectsBox(item.box))continue;
    const crossed=hits(item,p,dir,h).filter(v=>v.distance>tol&&v.distance<length-tol);
    if(crossed.length>=2&&crossed[1].distance-crossed[0].distance>tol){
     const mid=p.clone().addScaledVector(dir,(crossed[0].distance+crossed[1].distance)/2);
     const hit=inside(mid,h);if(hit)return hit;
    }
   }return null;
  };
  return inside;
 }
 const format=i=>i.name+' · '+i.time+' s · '+i.code+' · '+i.value+' '+i.unit;
 const api={colliders,pathKey,systemIssue,trackKey,groups,box,body,times,capture,compare,visible,format};
 if(typeof module!=='undefined'&&module.exports)module.exports=api;
 global.PoohHealth=api;
})(typeof window==='undefined'?globalThis:window);
