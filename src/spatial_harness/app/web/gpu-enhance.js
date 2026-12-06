/* GPU enhancement on import. When the server has a CUDA GPU and the model weights, a new image or
   video project can get depth, cameras and point clouds from the selected geometry model and masks from SAM 3.
   Modelling can then use that evidence. Without a GPU the
   import goes straight to modelling, as before, with no extra step or message. */
'use strict';
(()=>{
 if(window.poohGpu)return;
 const box=document.createElement('div');box.id='gpu-progress';box.hidden=true;box.setAttribute('role','status');
 ($('chat-composer')||document.body).prepend(box);
 let hideTimer=0;
 function show(text,live,tone=''){
  clearTimeout(hideTimer);box.hidden=false;box.className=tone;box.replaceChildren();
  const icon=document.createElement('span');icon.className=live?'spin':'gpu-dot';box.append(icon,el('span','',text));
 }
 const sleep=ms=>new Promise(r=>setTimeout(r,ms));
 // Returns the final run: done (evidence imported), skipped (no GPU / not applicable) or failed.
 // options.steps selects geometry (vggt), SAM 3 target planning (sam), and body analysis (body).
 // options.geometry: 'vggt_omega' or 'da3' for the depth/camera step; omitted uses the server default.
 async function enhance(pid,options={}){
  let run,resumed=!!options.resume;
  const videoId=state.project?.id===pid && state.project.videos?.length ? $('video-select')?.value : null;
  const chooseWithCodex=!options.resume && videoId && state.codex?.connected && (!options.steps || options.steps.includes('sam')) && $('backend')?.value==='codex';
  const body={...(options.steps?{steps:options.steps}:{}),...(options.geometry?{geometry:options.geometry}:{}),...(options.sampling?{sampling:options.sampling}:{}),
   ...(videoId?{video_id:videoId}:{}),...(options.resume?{resume:true}:{}),...(chooseWithCodex?window.poohCodexModels?.selection?.():{})};
  try{run=await api(`/api/projects/${pid}/perception`,{method:'POST',...(Object.keys(body).length?{headers:{'Content-Type':'application/json'},body:JSON.stringify(body)}:{})});}catch(e){return {state:'failed',message:e.message};}
  if(run.state==='skipped'){if(!run.quiet){show(run.message,false,'warn');hideTimer=setTimeout(()=>box.hidden=true,6000);}return run;}
  show(run.message||'GPU 增强中…',true);
  while(['queued','running'].includes(run.state)){
   await sleep(2000);
   try{
    run=await api(`/api/projects/${pid}/perception`);
    if(run.recoverable&&!resumed){
     resumed=true;
     run=await api(`/api/projects/${pid}/perception`,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({...body,resume:true})});
    }
    if(run.state==='none')run={state:'interrupted',message:'视频分析中断，请重新打开项目后继续。'};
   }catch(e){run={state:'interrupted',message:'视频分析连接中断，请重新打开项目后继续。'};}
   if(['queued','running'].includes(run.state))show(run.message||'GPU 增强中…',true);
  }
  if(run.state==='done'){
   show(run.message,false,'done');
   if(state.project?.id===pid){await refreshBootstrap();await openProject(pid);}
  }else show(run.message||'GPU 增强失败，直接按素材建模',false,'warn');
  hideTimer=setTimeout(()=>box.hidden=true,8000);
  return run;
 }
 // What the coding agent is told when GPU evidence is present; it reads the files through its tools.
 function promptNote(run){
  if(run?.state!=='done')return '';
  return `本项目已自动导入 GPU 空间证据（${run.message}）。`+
   '第一步先整理证据，再建模：用 load_evidence_skill、inspect_reconstructed_objects 和 prepare_scene_evidence 读取相机、点云和分割 mask，'+
   '用 read_modeling_evidence 读已有结论。用 save_modeling_evidence 按编号记录关键结论的对象、源画面、依据类型、用途和检查方法。纠正时沿用原编号。work/perception 下的 segmentation-choice.json 记录了分割选择。'+
   '每帧 evidence_maps 里有深度；尺度是重建单位，不是实测米。';
 }
 window.poohGpu={enhance,promptNote,status:()=>api('/api/gpu')};
})();
