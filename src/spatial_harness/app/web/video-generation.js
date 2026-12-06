// Video remains local; only selected JPEG frames become model references.
(()=>{
 let extracting=false, controller;
 function waitEvent(target,event,signal,action){
  return new Promise((resolve,reject)=>{
   const cleanup=()=>{clearTimeout(timer);target.removeEventListener(event,done);target.removeEventListener('error',fail);signal.removeEventListener('abort',abort);};
   const done=()=>{cleanup();resolve();},fail=()=>{cleanup();reject(Error('视频解码失败，请使用浏览器可播放的视频'));},abort=()=>{cleanup();reject(Error('已停止抽帧，已保存的帧仍可使用'));};
   const timer=setTimeout(()=>{cleanup();reject(Error('读取视频超时'));},20000);
   target.addEventListener(event,done,{once:true});target.addEventListener('error',fail,{once:true});signal.addEventListener('abort',abort,{once:true});
   if(signal.aborted){abort();return;}action();
  });
 }
 async function sample(video){
  if(extracting)throw Error('正在抽帧，请稍候');
  const pid=state.project.id,src=assetURL(video.path),capacity=1024-(state.project.references||[]).length;
  if(capacity<8)throw Error('请至少保留 8 个参考图名额（每个项目最多 1024 张）');
  extracting=true;controller=new AbortController();const signal=controller.signal;
  $('video-cancel').hidden=false;$('video-sample').disabled=true;
  const player=document.createElement('video');player.preload='auto';player.muted=true;
  let saved=0;const candidates=[];
  try{
   await waitEvent(player,'loadeddata',signal,()=>{player.src=src;player.load();});
   if(!Number.isFinite(player.duration)||player.duration<=0)throw Error('无法读取视频时长');
   for(let i=0;i<24;i++){
    if(state.project?.id!==pid||signal.aborted)throw Error('已停止抽帧，已保存的帧仍可使用');
    const at=player.duration*(i+.5)/24;
    if(Math.abs(player.currentTime-at)>.001)await waitEvent(player,'seeked',signal,()=>{player.currentTime=at;});
    const c=document.createElement('canvas'),ratio=Math.min(1,1280/player.videoWidth);
    c.width=Math.round(player.videoWidth*ratio);c.height=Math.round(player.videoHeight*ratio);
    if(!c.width||!c.height)throw Error('视频帧没有可读取的画面');
    c.getContext('2d').drawImage(player,0,0,c.width,c.height);
    const blob=await new Promise(r=>c.toBlob(r,'image/jpeg',.9));
    if(!blob)throw Error('视频帧编码失败');
    if(signal.aborted||state.project?.id!==pid)throw Error('已停止抽帧，已保存的帧仍可使用');
    const tiny=document.createElement('canvas');tiny.width=64;tiny.height=48;
    const context=tiny.getContext('2d');context.drawImage(player,0,0,64,48);
    const quality=SpatialVideoQuality.measure(context.getImageData(0,0,64,48).data,64,48);
    candidates.push({index:i,at,blob,...quality});
    $('video-status').textContent=`正在筛选 ${i+1}/24 个候选画面（本地处理，不调用模型）`;
   }
   const selection=SpatialVideoQuality.select(candidates,8);
   for(const frame of selection.selected){
    if(signal.aborted||state.project?.id!==pid)throw Error('已停止抽帧，已保存的帧仍可使用');
    const {at,blob}=frame;
    const ref=await api(`/api/projects/${pid}/references`,{method:'POST',headers:{'x-filename':encodeURIComponent(`${video.name} @ ${at.toFixed(3)}s.jpg`),'x-video-id':video.id,'x-video-time':String(at)},body:blob});
    saved++;
    if(state.project?.id===pid){state.project.references=[...(state.project.references||[]).filter(r=>r.id!==ref.id),ref];renderReferences(ref.id);$('video-status').textContent=`已保存 ${saved}/${selection.selected.length} 帧`;}
   }
   if(state.project?.id===pid){$('reference-auto').checked=true;$('reference-attached').checked=true;$('video-status').textContent=`已选 ${saved} 帧；模糊候选 ${selection.blurred}，相似画面跳过 ${selection.duplicates}。`+(selection.fallback?'全部候选清晰度偏低，仅保留相对最清楚的一帧，请检查或重新拍摄。':'像素筛选不能保证覆盖全部物体；Agent 可按时间补帧。');}
  }finally{player.pause();player.removeAttribute('src');player.load();extracting=false;$('video-cancel').hidden=true;$('video-sample').disabled=false;}
 }
 // Static: one scene, motion ignored. Dynamic (4D): the same scene plus continuous animation of what moves.
 const STATIC='根据此项目的视频参考帧，搭建完整、连续且可编辑的静态白模。参考帧带有来源视频和时间戳；保持场景布局与比例，人物或物体运动不要重复建成多个对象。没有点云、配准或真实尺度时明确标记未知，不要声称精确 1:1。使用 Blender 代码建模、检查渲染并导出 .blend 和 .glb。';
 const MOTION='先逐镜看原帧与带编号的跟踪图，用衣着、动作、遮挡和邻近物核对每位人物或动物。分配轨迹前记录证据帧、编号及不确定身份；同一编号跨切镜也要复核。没有跟踪图时用原片帧，注明缺的证据。会动的对象一物体一个整体代理，尺寸和身份保持不变，不要按时刻复制多份。'+
  '如果项目有 3D 先验的物体跟踪：先 inspect_reconstructed_objects，再用 analyze_object_motion 估计运动，用 animate_scene_object 绑定（刚体、形变或骨骼按看到的动作选）。'+
  '没有跟踪时：用 request_motion_window 查看动作快或看不清的片段，用 begin_scene_animation(candidate_only=True) 和 execute_animation_script 写关键帧，并在 evidence_note 里写清哪些是从画面估计的。'+
  '按原片每帧的时间戳，从原片机位核对位置、动作和遮挡。逐帧复查人物之间以及人物和道具、布景的穿模；每个节拍逐人分别核对头和胸口朝向，看不清的部位单列。修改后对同一版重跑这三项。静态背景保持不动；不强制人体骨骼。没有真实尺度时标记未知。'+
  '导出可编辑关键帧的 .blend 和带动画的 .glb。';
 const DYNAMIC='把这段视频做成动态白模（4D）：先搭建完整、可编辑的静态布局并逐物体细化，再给会动的人和物体加上与视频同步的连续动画。'+MOTION;
 const ANIMATE='在当前已采用的静态白模上加动画，做成动态白模（4D）：保留现有场景和物体，不要重建或替换；对照视频找出会动的人和物体，给它们加上与视频同步的连续动画。'+
  '如果某个会动的物体需要拆成可动的部件（比如门板和门框、人物的手臂），只在这个物体内部拆分。'+MOTION;
 let mode=(()=>{try{return localStorage.getItem('pooh-video-mode')||'static';}catch{return 'static';}})();
 async function preparePrompt(gpu,chosen=mode,extra='',note=''){
  const id=$('video-select').value,frames=(state.project?.references||[]).filter(r=>r.source_video?.id===id);
  if(!frames.length)return toast('请先抽取视频帧');
  $('reference-auto').checked=true;$('reference-attached').checked=true;renderReferences(frames[0].id);
  const dynamic=chosen==='dynamic';
  if(dynamic && !gpu && !state.project.reconstruction && window.poohGpu){
   const pid=state.project.id, prior=await api(`/api/projects/${pid}/perception`);
   if(prior.recoverable){
    if(prior.options?.video_id && prior.options.video_id!==id)return toast('已保存的分析属于另一个视频，请选择对应原片。');
    gpu=await window.poohGpu.enhance(pid,{...prior.options,resume:true});
    if(gpu?.state!=='done')return toast(gpu?.message||'未恢复视频分析');
   }
  }
  if(gpu?.state==='interrupted')return toast(gpu.message);
  setHistoryOpen(false);return autoGenerate(extra+(window.poohGpu?.promptNote(gpu)||'')+(dynamic?DYNAMIC:STATIC),(dynamic?'用视频生成动态白模（4D）':'用视频关键帧生成白模')+(note?'：'+note:''));
 }
 // Ask once per import; the last choice is preselected. Resolves 'static' | 'dynamic', or null if cancelled.
 let chooser=null;
 function buildChooser(){
 chooser=document.createElement('dialog');chooser.id='video-mode-dialog';chooser.setAttribute('aria-labelledby','video-mode-title');
 chooser.innerHTML='<h2 id="video-mode-title">这段视频要做成</h2><div class="vm-options">'+
  '<button type="button" data-mode="static"><strong>静态白模</strong><span>空间、布景、家具陈设。镜头在动也没关系</span></button>'+
  '<button type="button" data-mode="dynamic"><strong>动态白模 · 4D</strong><span>人物动作、物体移动、开门关门这类要动起来的</span><em class="vm-hint" hidden></em></button>'+
  '</div><div class="vm-actions"><button type="button" data-mode="">取消</button></div>';
 document.body.append(chooser);
 }
 // A rough hint, not a decision: is something moving inside the frame (not just the camera)?
 // Sample small greyscale frames; compare 8x6 blocks between neighbours. Camera motion changes all
 // blocks alike; a person or object moving changes a few blocks much more than the rest.
 // frames: 64x48 greyscale Float32Arrays in time order. True when, in at least two neighbouring pairs,
 // the most-changed sixth of the 8x6 blocks changed much more than the typical block.
 function localMotion(frames){
  let local=0;
  for(let i=1;i<frames.length;i++){
   const blocks=[];
   for(let by=0;by<6;by++)for(let bx=0;bx<8;bx++){let sum=0;for(let y=by*8;y<by*8+8;y++)for(let x=bx*8;x<bx*8+8;x++){const k=y*64+x;sum+=Math.abs(frames[i][k]-frames[i-1][k]);}blocks.push(sum/64);}
   const sorted=[...blocks].sort((a,b)=>a-b),median=sorted[24],top=sorted.slice(-6).reduce((a,b)=>a+b,0)/6;
   if(top>12&&top>median*3)local++;
  }
  return local>=2;
 }
 async function motionHint(file){
  const url=URL.createObjectURL(file),v=document.createElement('video');v.muted=true;v.preload='auto';
  const once=(ev)=>new Promise((ok,bad)=>{const t=setTimeout(()=>bad(Error('timeout')),6000);v.addEventListener(ev,()=>{clearTimeout(t);ok();},{once:true});v.addEventListener('error',()=>{clearTimeout(t);bad(Error('decode'));},{once:true});});
  try{
   v.src=url;await once('loadeddata');
   const n=10,c=document.createElement('canvas');c.width=64;c.height=48;const g=c.getContext('2d',{willReadFrequently:true});
   const frames=[];
   for(let i=0;i<n;i++){v.currentTime=v.duration*(i+.5)/n;await once('seeked');g.drawImage(v,0,0,64,48);
    const d=g.getImageData(0,0,64,48).data,grey=new Float32Array(64*48);for(let k=0;k<grey.length;k++)grey[k]=(d[k*4]+d[k*4+1]+d[k*4+2])/3;frames.push(grey);}
   return localMotion(frames);
  }catch{return null;}
  finally{v.removeAttribute('src');v.load();URL.revokeObjectURL(url);}
 }
 function chooseMode(file){
  if(!chooser)buildChooser();
  const hint=chooser.querySelector('.vm-hint');hint.hidden=true;
  if(file)motionHint(file).then(moving=>{if(moving&&chooser.open){hint.textContent='这段视频里有明显的运动';hint.hidden=false;}});
  return new Promise(resolve=>{
   for(const b of chooser.querySelectorAll('.vm-options [data-mode]'))b.classList.toggle('last',b.dataset.mode===mode);
   const done=v=>{chooser.close();resolve(v);};
   chooser.onclick=e=>{const b=e.target.closest('[data-mode]');if(b)done(b.dataset.mode||null);else if(e.target===chooser)done(null);};
   chooser.oncancel=e=>{e.preventDefault();done(null);};
   chooser.showModal();chooser.querySelector('.last')?.focus();
  });
 }
 async function animate(){
  if(!state.project?.videos?.length)return toast('这个项目没有视频');
  const frames=(state.project.references||[]).filter(r=>r.source_video);
  if(frames.length){$('reference-auto').checked=true;$('reference-attached').checked=true;renderReferences(frames[0].id);}
  setHistoryOpen(false);await autoGenerate(ANIMATE,'让它动起来 · 4D');
 }
 window.poohVideo={animate,localMotion,STATIC_LABEL:'用视频关键帧生成白模'};
 $('video-cancel').onclick=()=>controller?.abort();
 $('video-sample').onclick=async()=>{try{const v=(state.project?.videos||[]).find(x=>x.id===$('video-select').value);if(!v)throw Error('请先添加视频');await sample(v);}catch(e){$('video-status').textContent=e.message;}};
 $('video-generate').onclick=()=>preparePrompt();
 // The import window (import-dialog.js) reuses frame sampling and the video modelling prompt.
 window.poohVideoTools={sample:video=>sample(video),prompt:(gpu,chosen,extra,note)=>preparePrompt(gpu,chosen,extra,note),get mode(){return mode;}};
 $('video-create').onclick=()=>$('video-create-file').click();
 $('video-create-file').onchange=async()=>{
  const f=$('video-create-file').files[0];if(!f)return;
  if(state.busy||extracting)return toast('请等待当前操作完成');
  const chosen=await chooseMode(f);
  if(!chosen){$('video-create-file').value='';return;}
  mode=chosen;try{localStorage.setItem('pooh-video-mode',chosen);}catch{}
  state.busy=true;let created;
  try{
   if(f.size>256000000)throw Error('视频最大支持 256 MB');
   created=await api('/api/projects',{method:'POST',headers:{'x-filename':'video-start.glb','x-title':encodeURIComponent('视频生成 · '+f.name)},body:emptySceneGLB()});
   const video=await api(`/api/projects/${created.id}/videos`,{method:'POST',headers:{'x-filename':encodeURIComponent(f.name)},body:f});
   await refreshBootstrap();await openProject(created.id);$('reference-panel').hidden=false;$('input-videos').open=true;
   await sample(video);
   const gpu=await window.poohGpu?.enhance(created.id);
   if(gpu?.state==='done'){$('reference-panel').hidden=false;$('input-videos').open=true;}
   await preparePrompt(gpu,chosen);
  }catch(e){toast(e.message);if(created&&state.project?.id!==created.id){await refreshBootstrap();await openProject(created.id);}}
  finally{state.busy=false;$('video-create-file').value='';}
 };
})();
