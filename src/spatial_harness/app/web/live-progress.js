/* Disposable branch previews while a job runs; never accepts a candidate. The old floating progress box is no longer added to the page. */
(()=>{
 const box=document.createElement('section');box.setAttribute('aria-label','Agent 执行进度');
 box.style.cssText='position:absolute;left:20px;bottom:16px;width:28%;max-height:25%;overflow:auto;background:#17191deF;border:1px solid #45474d;border-radius:10px;padding:10px;z-index:9;font-size:12px;pointer-events:auto';
 const title=document.createElement('strong'),status=document.createElement('div'),events=document.createElement('div'),changes=document.createElement('div');
 const cost=document.createElement('div'),costNote=document.createElement('div');
 cost.style.cssText='margin:6px 0;color:#e6e6e6;font-weight:600';
 costNote.style.cssText='color:#a4a8ad;margin-bottom:6px';
 costNote.textContent='仅已返回用量的模型费，不含 GPU / Blender 算力';
 title.textContent='Agent 执行进度';box.append(title,cost,costNote,status,changes,events);   // not shown: the chat panel already reports progress; this file only keeps the live preview
 let busy=false,projectID=null,observed='',shown='',liveJob=null,lastSignature='';
 const stage={step_start:'正在请求模型规划或编写代码',step_finish:'本次模型响应完成',tool_use:'工具执行已返回',planning:'准备场景',editing:'开始建模',review:'候选完成，等待验收',failed:'执行失败',waiting_input:'等待你的回答'};
 const active=j=>['running','queued'].includes(j.status);
 async function tick(){
  if(document.hidden)return;
  const comparison=document.getElementById('source-video-comparison');
  if(comparison&&!comparison.hidden){
   const view=viewport.getBoundingClientRect(),video=comparison.getBoundingClientRect();
   const top=video.bottom-view.top+38;
   box.style.top=top+'px';box.style.bottom='auto';
   box.style.maxHeight=Math.max(80,view.height-top-12)+'px';
  }else{box.style.top='auto';box.style.bottom='0px';box.style.maxHeight='25%';}
  if(busy||!state.project)return;
  const pid=state.project.id;
  if(projectID!==pid){projectID=pid;observed=shown=lastSignature='';liveJob=null;changes.textContent='';}
  const job=[...state.jobs].sort((a,b)=>b.created_at-a.created_at)[0];
  box.hidden=!job;if(!job)return;
  status.textContent=({running:'执行中',queued:'排队中',review:'待验收',accepted:'已接受',failed:'失败',interrupted:'已停止',rejected:'已舍弃',no_change:'没有新修改'}[job.status]||job.status)+' · '+(job.usage?.call_count??'—')+' 次模型调用';
  cost.textContent=liveCostSummary(job.usage,active(job));
  const sig=JSON.stringify([job.id,job.events?.length,job.message]);
  if(sig!==lastSignature){
   lastSignature=sig;events.replaceChildren();
   for(const event of (job.events||[]).slice(-5)){
    const row=document.createElement('div');row.style.cssText='margin-top:6px;color:#bfc3ca';
    row.textContent=new Date(event.time*1000).toLocaleTimeString()+' · '+(stage[event.stage]||'进度')+' · '+(event.message||'');events.append(row);
   }
  }
  if(!active(job)){
   if(liveJob&& !state.preview){busy=true;try{await loadAssets({reset:false});}finally{busy=false;}}
   liveJob=null;return;
  }
  if(state.preview||job.base_version!==state.project.version)return;
  busy=true;
  const path='jobs/'+job.id+'/branch/work/scene.glb';
  const url='/api/projects/'+pid+'/files/'+path;
  try{
   const head=await fetch(url,{method:'HEAD',cache:'no-store'});if(!head.ok)return;
   const stamp=job.id+':'+head.headers.get('etag')+':'+head.headers.get('content-length');
   if(stamp===shown)return;
   if(stamp!==observed){observed=stamp;return;} // require a stable export across polls
   const resultResponse=await fetch('/api/projects/'+pid+'/files/jobs/'+job.id+'/branch/work/last-execution.json',{cache:'no-store'});
   if(!resultResponse.ok)return;
   const execution=await resultResponse.json();if(execution.ok!==true)return;
   const next=await loadGLB(url+'?live='+encodeURIComponent(stamp));
   const check=await fetch(url,{method:'HEAD',cache:'no-store'});
   if(state.project?.id!==pid||!active(state.jobs.find(j=>j.id===job.id)||{})||state.preview||check.headers.get('etag')!==head.headers.get('etag')){dispose(next);return;}
   const oldNames=new Set(meshList.map(m=>m.name).filter(Boolean)),newNames=new Set();
   next.traverse(o=>{if(o.isMesh&&o.name)newNames.add(o.name);});
   const added=[...newNames].filter(n=>!oldNames.has(n)),removed=[...oldNames].filter(n=>!newNames.has(n));
   await loadAssets({reset:false,candidate:path,preparedModel:next});
   if(state.project?.id!==pid)return;
   shown=stamp;liveJob=job.id;
   $('view-badge').textContent='生成中 · 临时预览';
   const changed=execution.changes?.changed||[];
   changes.textContent=(changed.length?'修改 '+changed.slice(0,5).join('、')+' · ':'')+'预览更新 '+new Date().toLocaleTimeString()+' · '+newNames.size+' 个命名网格'+(added.length?' · 新增 '+added.slice(0,5).join('、'):' · 更新现有场景')+(removed.length?' · 移除 '+removed.length+' 个':'');
  }catch(error){changes.textContent='等待完整场景导出，保留上一版预览';}
  finally{busy=false;}
 }
 setInterval(tick,1800);tick();
})();
