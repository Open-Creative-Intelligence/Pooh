/* Pure canvas graph, immutable camera frames and sequential confirmation queue. */
(function(root){
 'use strict';
 const clone=v=>JSON.parse(JSON.stringify(v)),id=()=>globalThis.crypto?.randomUUID?.()||Date.now().toString(36)+Math.random().toString(36).slice(2);
 function referenceKey(r){return JSON.stringify([r.look_key||null,r.purpose,r.person||r.object_id||'',r.original_source||r.source_path||r.source,r.time_seconds??null,r.crop_fraction||null,r.note||'']);}
 function mergeReferences(groups){
  const out=[],seen=new Map();
  for(const [frame,refs] of groups)for(const r of refs){const key=referenceKey(r);let item=seen.get(key);if(!item){item={...clone(r),id:r.id||id(),frames:[],connected:r.connected!==false};seen.set(key,item);out.push(item);}if(!item.frames.includes(frame))item.frames.push(frame);}
  return out;
 }
 function forFrame(refs,frame){return refs.filter(r=>r.connected!==false&&(!r.frames?.length||r.frames.includes(frame))).map(clone);}
 function reorder(refs,from,to){const next=refs.slice(),i=next.findIndex(r=>r.id===from),j=next.findIndex(r=>r.id===to);if(i<0||j<0)return next;next.splice(j,0,next.splice(i,1)[0]);return next;}
 function freeze(camera,time,aspect,name='Current view',cameraId=null){
  if(!camera||!Array.isArray(camera.position)||!Array.isArray(camera.quaternion)||!Number.isFinite(time)||!Number.isFinite(aspect)||aspect<=0)throw Error('Invalid frozen camera');
  return {id:id(),name,cameraId,time,aspect,pose:clone(camera),frozen:true,task:null,status:'idle',direction:''};
 }
 function pin(doc,camera,time,version){
  if(!doc.cameras.some(c=>c.id===camera)||!Number.isFinite(time)||time<0||time>60)throw Error('Invalid image-frame camera or time');
  doc.image_frames??=[];const at=Math.round(time*1000)/1000,old=doc.image_frames.find(f=>f.camera===camera&&Math.abs(f.t-at)<.001);
  if(old){old.selected=true;return old;}
  if(doc.image_frames.length>=200)throw Error('Too many image frames');
  const frame={id:id(),camera,t:at,selected:true,version:version||null};doc.image_frames.push(frame);return frame;
 }
 function selectedFrames(doc){const order=new Map(doc.cameras.map((c,i)=>[c.id,i]));return (doc.image_frames||[]).filter(f=>f.selected!==false&&order.has(f.camera)).slice().sort((a,b)=>order.get(a.camera)-order.get(b.camera)||a.t-b.t);}
 function movePin(doc,frame,time){if(!Number.isFinite(time))throw Error('Invalid image-frame time');const f=(doc.image_frames||[]).find(f=>f.id===frame);if(f)f.t=Math.round(Math.max(0,Math.min(60,time))*1000)/1000;}
 function removePin(doc,frame){doc.image_frames=(doc.image_frames||[]).filter(f=>f.id!==frame);}
 function toggle(doc,frame,extend=false){const f=(doc.image_frames||[]).find(f=>f.id===frame);if(!f)return;if(extend)f.selected=!f.selected;else f.selected=!f.selected;}
 function graph(refs,frames,results){
  const nodes=refs.map(r=>({id:'ref:'+r.id,kind:'reference',data:r})),edges=[];
  for(const f of frames){nodes.push({id:'camera:'+f.id,kind:'camera',data:f},{id:'generation:'+f.id,kind:'generation',data:f});edges.push({from:'camera:'+f.id,to:'generation:'+f.id});for(const r of forFrame(refs,f.id))edges.push({from:'ref:'+r.id,to:'generation:'+f.id,reference:r.id});}
  for(const r of results){nodes.push({id:'result:'+r.id,kind:'result',data:r});if(r.frame)edges.push({from:'generation:'+r.frame,to:'result:'+r.id});}
  return {nodes,edges};
 }
 async function prepareBatch(frames,prepare,onchange=()=>{}){
  for(const frame of frames){frame.status='preparing';onchange(frame);try{frame.task=await prepare(frame);if(frame.task.status!=='reviewed'||!frame.task.plan_sha256)throw Error('Plan was not reviewed');frame.status='reviewed';}catch(e){frame.status='failed';frame.error=e.message;}onchange(frame);}
 }
 async function generateBatch(frames,api,onchange=()=>{},signal){
  // The caller exposes one explicit confirmation for this exact set of reviewed hashes.
  const approved=frames.filter(f=>f.status==='reviewed').map(f=>({frame:f,taskId:f.task.id,sha:f.task.plan_sha256}));
  for(let i=0;i<approved.length;i++){
   if(signal?.aborted)break;
   const {frame,taskId,sha}=approved[i];frame.status='queued';onchange(frame,i+1,approved.length);
   try{if(frame.task.id!==taskId||frame.task.plan_sha256!==sha)throw Error('Reviewed plan changed');await api.generate(taskId,sha);frame.status='running';onchange(frame,i+1,approved.length);const task=await api.wait(taskId,signal);frame.task=task;if(task.status!=='candidate_available')throw Error(task.message||task.status);frame.status='candidate_available';}
   catch(e){frame.status='failed';frame.error=e.message;}
   onchange(frame,i+1,approved.length);
  }
 }
 const api={clone,id,referenceKey,mergeReferences,forFrame,reorder,freeze,pin,selectedFrames,movePin,removePin,toggle,graph,prepareBatch,generateBatch};
 if(typeof module!=='undefined')module.exports=api;root.PoohImageCanvasCore=api;
})(typeof globalThis!=='undefined'?globalThis:this);
