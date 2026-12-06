/* Import media. Drop or choose several files at once (video,
   photos, a point cloud, a GLB scene or a spatial evidence ZIP). The user picks which GPU
   analyses run (VGGT-Ω depth, cameras and points, SAM 3 masks) and whether Codex starts
   modelling right away. The video, image and 3D import buttons and page drop target open this dialog.
   Uploads reuse the existing endpoints (projects, videos, references, reconstruction) plus /cloud for a user
   point cloud. A user point cloud is kept as given: nothing aligns it to the photo or video cameras. */
'use strict';
(function(root){
 const MB=1e6;
 const KINDS={
  video:{label:'视频',ext:['mp4','mov','m4v','webm'],max:2000*MB},
  image:{label:'照片',ext:['png','jpg','jpeg','webp'],max:10*MB},
  cloud:{label:'点云',ext:['ply'],max:256*MB},
  scene:{label:'三维场景',ext:['glb'],max:80*MB},
  evidence:{label:'空间证据',ext:['zip'],max:256*MB},
 };
 function classify(name,size){
  const ext=String(name).split('.').pop().toLowerCase();
  for(const [kind,k] of Object.entries(KINDS))if(k.ext.includes(ext))
   return {kind,label:k.label,error:size>k.max?`${k.label}最大支持 ${Math.round(k.max/MB)} MB`:null};
  return {kind:null,label:'不支持',error:'不支持这种文件'};
 }
 // GPU steps the user can choose, given what was imported. Every kind (one photo, several, a video) needs VGGT-Ω,
 // which also runs SAM 3. No analysis when the user
 // brings a point cloud or spatial evidence (it would replace that data).
 // The geometry model for this import: the user's pick when the server can run it, else the server default.
 function geometryChoice(gpu={},picked){
  const usable=(gpu.geometry_models||[]).filter(m=>m.available).map(m=>m.id);
  return usable.includes(picked)?picked:usable.includes(gpu.default_geometry)?gpu.default_geometry:(usable[0]||null);
 }
 function plan(items,gpu={},geometry=null){
  const count=k=>items.filter(i=>i.kind===k).length,errors=[];
  for(const i of items)if(i.error)errors.push(`${i.name}：${i.error}`);
  const n={video:count('video'),image:count('image'),cloud:count('cloud'),scene:count('scene'),evidence:count('evidence')};
  if(n.video>8)errors.push('每个项目最多 8 段视频');
  if(n.image>32)errors.push('最多 32 张照片');
  for(const k of ['cloud','scene','evidence'])if(n[k]>1)errors.push(`只能导入一个${KINDS[k].label}`);
  if(n.cloud&&n.evidence)errors.push('点云和空间证据只能选一个（空间证据里已经带点云）');
  const media=n.video?'video':n.image>1?'multiview':n.image?'image':null,spatial=!!(n.cloud||n.evidence);
  let reason='',steps=[];
  if(!media)reason='';
  else if(spatial)reason='已提供空间数据，不再自动分析';
  else if(gpu.state==='checking')reason='正在检查 GPU，稍等几秒…';
  else if(gpu.state!=='ready')reason=gpu.reason||'这台服务器不运行 GPU 模型';
  else{
   const caps=gpu.capabilities||{};
   // Every kind runs a geometry model (depth, cameras, points; VGGT-Ω unless another is chosen) and SAM 3 alongside.
   const choices=(gpu.geometry_models||[]).filter(m=>m.available),chosen=geometryChoice(gpu,geometry);
   const model=(choices.find(m=>m.id===chosen)||{}).label||'VGGT-Ω';
   steps=[{id:'vggt',label:media==='image'?'深度与相机':'相机与点云',model,available:!!caps[media],core:true,choices,chosen},{id:'sam',label:media==='video'?'物体跟踪':'物体分割',model:'SAM 3',available:!!caps[media],locked:'vggt',note:'随几何模型一起运行'}];
   // Optional, after SAM 3: chest facing for each tracked person. Only offered when the server has it configured.
   if(caps.body)steps.push({id:'body',label:'人体朝向',model:'SAM 3D Body',available:!!caps[media],needs:'vggt',note:'给每个跟踪到的人估计胸口朝向，作为摆姿势的候选值'});
   if(!steps.some(s=>s.core&&s.available)){reason='这台服务器缺少几何模型或 SAM 3';steps=[];}
  }
  return {errors,counts:n,media,spatial,gpu:{reason,steps}};
 }
 // Steps to send for the chosen boxes: dependencies follow their core step; nothing when the core step is off.
 function chosenSteps(p,checked){
  const core=p.gpu.steps.find(s=>s.core);if(!core||!checked[core.id])return [];
  return p.gpu.steps.filter(s=>s.available&&(s.core||s.locked||checked[s.id])).map(s=>s.id);
 }
 const api_={KINDS,classify,plan,chosenSteps,geometryChoice};
 if(typeof module!=='undefined')module.exports=api_;
 root.PoohImport=api_;
 if(typeof document==='undefined'||root.poohImportDialog)return;

 // ---------------------------------------------------------------- window
 const $=id=>document.getElementById(id);
 const dialog=document.createElement('dialog');dialog.id='import-dialog';dialog.setAttribute('aria-labelledby','import-title');
 dialog.innerHTML=`<header><h2 id="import-title">导入素材</h2><button type="button" class="imp-x" aria-label="关闭">×</button></header>
 <div class="imp-drop" tabindex="0" role="button" aria-label="选择或拖入文件"><strong>把文件拖到这里</strong><span>视频、照片、点云（PLY）、三维场景（GLB）、空间证据（ZIP），可以一起放</span><button type="button" class="imp-btn">选择文件</button></div>
 <input type="file" id="import-files" multiple hidden accept=".mp4,.mov,.m4v,.webm,.png,.jpg,.jpeg,.webp,.ply,.glb,.zip">
 <ul class="imp-list" aria-label="待导入的文件"></ul>
 <div class="imp-errors" role="alert" hidden></div>
 <section class="imp-gpu" hidden><h3>自动分析</h3><div class="imp-steps"></div><p class="imp-note"></p></section>
 <section class="imp-mode" hidden><h3>视频要做成</h3><div class="imp-seg" role="radiogroup" aria-label="视频要做成"><button type="button" role="radio" data-mode="static">静态白模</button><button type="button" role="radio" data-mode="dynamic">动态白模 · 4D</button></div></section>
 <label class="imp-gen" hidden><input type="checkbox" id="import-generate"><span>导入后直接开始建模（不补充要求）<small>会用你的模型额度</small></span></label>
 <footer><button type="button" class="imp-btn" data-act="inspection-settings">长视频检查设置</button><span class="imp-status" role="status"></span><button type="button" class="imp-btn" data-act="cancel">取消</button><button type="button" class="imp-btn imp-primary" data-act="import" disabled>导入</button></footer>`;
 document.body.append(dialog);
 const input=dialog.querySelector('#import-files'),list=dialog.querySelector('.imp-list'),status=dialog.querySelector('.imp-status');
 const tr=text=>window.poohI18n?.t(text)??text;
 const photoSetting=document.createElement('label'),photoLabel=document.createElement('span');
 const photoSelect=document.createElement('select'),photoHint=document.createElement('small');
 photoSetting.className='imp-gen';photoSelect.id='import-primary-photo';
 photoSetting.append(photoLabel,photoSelect,photoHint);
 dialog.querySelector('.imp-gpu').before(photoSetting);
 photoSelect.onchange=()=>{primaryPhoto=items[Number(photoSelect.value)]?.file??null;};
 const photoProject=media=>media==='image'||media==='multiview';
 let primaryPhoto=null;
 let items=[],gpu={},checked={},videoMode='static',busy=false,lastPlan=null,geometry=null;
 try{geometry=localStorage.getItem('pooh-geometry-model');}catch{}
 // How densely the GPU analysis samples a video (one choice; remembered in this browser).
 const SAMPLING=[['all','全部帧（最准，最慢）'],['auto','自动 · 约每秒 12 帧'],['every:2','每 2 帧取 1 帧'],['every:4','每 4 帧取 1 帧'],['fps:5','每秒 5 帧'],['fps:1','每秒 1 帧（只要布景）']];
 let sampling='all';try{const v=localStorage.getItem('pooh-video-sampling');if(SAMPLING.some(([k])=>k===v))sampling=v;}catch{}
 try{videoMode=localStorage.getItem('pooh-video-mode')==='dynamic'?'dynamic':'static';}catch{}
 const size=b=>b>=MB?(b/MB).toFixed(b>=10*MB?0:1)+' MB':Math.max(1,Math.round(b/1e3))+' KB';

 function add(files){
  for(const file of files){if(items.some(i=>i.file.name===file.name&&i.file.size===file.size))continue;items.push({file,name:file.name,...classify(file.name,file.size)});}
  render();
 }
 function render(){
  const p=lastPlan=plan(items,gpu,geometry);
  dialog.querySelector('[data-act=inspection-settings]').hidden=!state.boot?.video_breakdown_enabled;
  list.replaceChildren(...items.map((it,index)=>{
   const li=document.createElement('li');li.className=it.error?'imp-bad':'';
   li.innerHTML='<b></b><span></span><small></small><button type="button" class="imp-remove" aria-label="移除">×</button>';
   li.children[0].textContent=it.label;li.children[0].dataset.kind=it.kind||'none';li.children[1].textContent=it.name;li.children[2].textContent=size(it.file.size);
   li.children[1].dataset.noI18n='';
   li.querySelector('button').onclick=()=>{items.splice(index,1);render();};return li;}));
  photoSetting.hidden=!photoProject(p.media);
  photoLabel.textContent=tr('Primary reference photo');
  photoHint.textContent=tr('New scenes use colors from the primary photo.');
  photoSelect.disabled=busy;
  const photos=items.map((item,index)=>({item,index})).filter(({item})=>item.kind==='image');
  if(!photos.some(({item})=>item.file===primaryPhoto))primaryPhoto=photos[0]?.item.file??null;
  photoSelect.replaceChildren(...photos.map(({item,index})=>{
   const option=new Option(item.name,String(index));option.dataset.user='';
   option.selected=item.file===primaryPhoto;
   return option;
  }));
  const errors=dialog.querySelector('.imp-errors');errors.hidden=!p.errors.length;errors.textContent=p.errors.join('；');
  // analysis
  const box=dialog.querySelector('.imp-gpu');box.hidden=!p.media;const stepsBox=box.querySelector('.imp-steps');stepsBox.replaceChildren();
  for(const s of p.gpu.steps){if(!(s.id in checked))checked[s.id]=s.available;}
  const coreOn=p.gpu.steps.some(s=>s.core&&s.available&&checked[s.id]);
  for(const s of p.gpu.steps){
   const row=document.createElement('label');row.className='imp-step';
   const box_=document.createElement('input');box_.type='checkbox';
   const follows=s.locked||s.needs;box_.disabled=!s.available||busy||(!!follows&&!coreOn)||!!s.locked;
   box_.checked=s.available&&(s.core?!!checked[s.id]:s.locked?coreOn:coreOn&&!!checked[s.id]);
   box_.onchange=()=>{checked[s.id]=box_.checked;render();};
   const text=document.createElement('span');text.innerHTML='<strong></strong><small></small>';text.children[0].textContent=s.label+' · '+s.model;
   text.children[1].textContent=!s.available?'这台服务器不能运行':s.note||(s.core?'必需步骤；关掉则不做 GPU 分析':'可选');
   row.append(box_,text);
   if(s.core&&s.choices&&s.choices.length>1){
    // Several depth/camera models on this server: pick one; the licence shows under it.
    const pick=document.createElement('select');pick.className='imp-geometry';pick.setAttribute('aria-label','几何模型');pick.disabled=busy||!box_.checked;
    for(const m of s.choices){const o=document.createElement('option');o.value=m.id;o.textContent=m.label;o.selected=m.id===s.chosen;pick.append(o);}
    pick.onchange=()=>{geometry=pick.value;try{localStorage.setItem('pooh-geometry-model',geometry);}catch{}render();};
    const lic=(s.choices.find(m=>m.id===s.chosen)||{});text.children[1].textContent=`许可：${lic.licence||'未知'}${lic.commercial?'（可商用）':'（非商业）'}`;
    row.append(pick);
   }
   if(s.core&&p.media==='video'){
    const rate=document.createElement('select');rate.className='imp-sampling';rate.setAttribute('aria-label','采样');rate.title='采样越密，人物动作越准，但分析更慢、占用空间更大';rate.disabled=busy||!box_.checked;
    for(const [k,label] of SAMPLING){const o=document.createElement('option');o.value=k;o.textContent='采样：'+label;o.selected=k===sampling;rate.append(o);}
    rate.onchange=()=>{sampling=rate.value;try{localStorage.setItem('pooh-video-sampling',sampling);}catch{}};
    row.append(rate);
   }
   stepsBox.append(row);
  }
  box.querySelector('.imp-note').textContent=p.gpu.reason||(p.gpu.steps.length?'不勾的步骤不会运行；建模时只用你提供的素材。':'');
  // video mode and modelling
  dialog.querySelector('.imp-mode').hidden=p.media!=='video';
  for(const b of dialog.querySelectorAll('.imp-seg [data-mode]'))b.setAttribute('aria-checked',String(b.dataset.mode===videoMode));
  const gen=dialog.querySelector('.imp-gen'),allowed=!!state.boot?.execution_enabled;gen.hidden=!p.media;
  const genBox=$('import-generate');genBox.disabled=!allowed||busy;if(!allowed)genBox.checked=false;
  gen.querySelector('small').textContent=allowed?'会用你的模型额度':'只读工作台不能建模，只导入素材';
  dialog.querySelector('[data-act=import]').disabled=busy||!items.length||!!p.errors.length;
  for(const el of dialog.querySelectorAll('.imp-remove,.imp-seg button,.imp-drop button'))el.disabled=busy;
 }
 dialog.querySelector('.imp-seg').addEventListener('click',e=>{const b=e.target.closest('[data-mode]');if(b&&!busy){videoMode=b.dataset.mode;render();}});
 const pick=()=>{if(!busy)input.click();};
 dialog.querySelector('.imp-drop button').onclick=e=>{e.stopPropagation();pick();};
 dialog.querySelector('.imp-drop').onclick=pick;
 dialog.querySelector('.imp-drop').onkeydown=e=>{if(e.key==='Enter'||e.key===' '){e.preventDefault();pick();}};
 input.onchange=()=>{add([...input.files]);input.value='';};
 dialog.addEventListener('dragover',e=>{if([...e.dataTransfer.types].includes('Files')){e.preventDefault();dialog.classList.add('imp-over');}});
 dialog.addEventListener('dragleave',e=>{if(e.target===dialog||!dialog.contains(e.relatedTarget))dialog.classList.remove('imp-over');});
 dialog.querySelector('.imp-x').onclick=()=>close();
 dialog.querySelector('[data-act=cancel]').onclick=()=>close();
 dialog.addEventListener('cancel',e=>{if(busy)e.preventDefault();});
 dialog.querySelector('[data-act=inspection-settings]').onclick=()=>window.poohVideoBreakdown.settings();
 dialog.querySelector('[data-act=import]').onclick=()=>run().catch(()=>{});
 window.addEventListener('pooh-language',()=>{if(dialog.open)render();});

 async function open(files=[],{choose=false}={}){
  if(busy){dialog.open||dialog.showModal();return;}
  items=[];checked={};primaryPhoto=null;status.textContent='';
  if(!dialog.open)dialog.showModal();
  add(files);if(choose)pick();
  await readGpu();
 }
 // Right after the server starts it is still checking the GPU (10–30 s) or not answering yet: say so and ask again.
 async function readGpu(tries=0){
  try{gpu=(await window.poohGpu?.status?.())||{};}catch{gpu={state:'checking'};}
  if(dialog.open)render();
  if(gpu.state==='checking'&&tries<20&&dialog.open)setTimeout(()=>readGpu(tries+1),3000);
 }
 function close(){if(busy)return;dialog.close();}

 // ---------------------------------------------------------------- import
 async function upload(path,file,name=file.name){return api(path,{method:'POST',headers:{'Content-Type':'application/octet-stream','x-filename':encodeURIComponent(name)},body:file});}
 async function run(){
  const p=plan(items,gpu,geometry);if(p.errors.length||!items.length||busy)return;
  if(state.busy)return toast('请等待当前操作完成');
  const by=k=>items.filter(i=>i.kind===k).map(i=>i.file),videos=by('video'),images=by('image'),[cloud]=by('cloud'),[scene]=by('scene'),[evidence]=by('evidence');
  const steps=chosenSteps(p,checked),generate=!!$('import-generate').checked&&!!state.boot?.execution_enabled&&!!p.media;
  try{localStorage.setItem('pooh-video-mode',videoMode);}catch{}
  busy=true;state.busy=true;render();const say=t=>{status.textContent=t;};let created=null;
  try{
   // A point cloud or a scene on its own keeps the original import (the project is that file).
   if(!p.media&&!evidence&&(cloud?!scene:!!scene)){busy=false;state.busy=false;dialog.close();await importScene(cloud||scene);return;}
   const first=(videos[0]||images[0]||scene||evidence||cloud).name.replace(/\.[^.]+$/,'');
   say('创建项目…');
   const projectType=p.media==='video'?'Video':p.media?'Image':'Import';
   const fromPhotos=photoProject(p.media);
   created=await api('/api/projects',{method:'POST',headers:{'Content-Type':'application/octet-stream',
    'x-filename':scene?encodeURIComponent(scene.name):'import-start.glb',
    'x-title':encodeURIComponent(tr(projectType)+' · '+first),...(fromPhotos&&{'x-source-kind':'image'})},
    body:scene?await scene.arrayBuffer():emptySceneGLB()});
   let video=null,ref=null,i=0;const createdVideos=[];
   for(const f of videos){say(`上传视频 ${++i}/${videos.length}…`);const v=await upload(`/api/projects/${created.id}/videos`,f);video=video||v;createdVideos.push(v);}
   let primary=null;
   i=0;
   for(const f of images){
    say(`${tr('Uploading photos')} ${++i}/${images.length}`);
    ref=await upload(`/api/projects/${created.id}/references`,f);
    if(f===primaryPhoto)primary=ref;
   }
   if(fromPhotos&&primary){
    if(primaryPhoto!==images[0])await api(`/api/projects/${created.id}/reference-materials`,{method:'POST',
     body:JSON.stringify({action:'primary',version:created.version,reference_id:primary.id})});
    ref=primary;
   }
   if(evidence){say('导入空间证据…');await upload(`/api/projects/${created.id}/reconstruction`,evidence);}
   if(cloud){say('添加点云…');await upload(`/api/projects/${created.id}/cloud`,cloud);}
   const options={steps,generate,ref,evidence,cloud,scene,videoMode,sampling,media:p.media,
     geometry:p.gpu.steps.find(s=>s.core)?.chosen,images:images.length};
   for(const media of state.boot?.video_breakdown_enabled ? createdVideos : []){
    say('正在检查视频剪切点和场地…');
    const check=await window.poohVideoBreakdown.inspect(created.id,media);
    if(!check.recommended)continue;
    const choice=await window.poohVideoBreakdown.choose(created.id,media,check,createdVideos.length);
    if(choice?.type==='full')continue;
    await refreshBootstrap();await openProject(created.id);busy=false;dialog.close();
    if(choice?.type==='split') {
     await window.poohVideoBreakdown.show(created.id,media,check,{agent:choice.agent,
       onSegment:result=>continueSegment(result,options)});
    } else if(choice?.type==='range') {
     await continueSegment(await window.poohVideoBreakdown.extract(created.id,media,choice),options);
    }
    return;
   }
   busy=false;dialog.close();await finishImport(created.id,video,options);
  }catch(error){
   say('');toast('导入失败：'+error.message);
   if(created&&state.project?.id!==created.id){try{await refreshBootstrap();await openProject(created.id);}catch{}}
  }finally{busy=false;state.busy=false;if(dialog.open)render();}
 }

 async function finishImport(pid,video,o){
  await refreshBootstrap();await openProject(pid);
  if(video){$('reference-panel').hidden=false;$('input-videos').open=true;await window.poohVideoTools?.sample(video);}
  else if(o.ref){renderReferences(o.ref.id);$('reference-attached').checked=true;setHistoryOpen(false);}
  const gpuRun=o.steps.length?await window.poohGpu?.enhance(pid,{steps:o.steps,
    ...(o.geometry?{geometry:o.geometry}:{}),...(video?{sampling:o.sampling}:{})}):null;
  if(gpuRun?.state==='done'&&o.ref&&!video){renderReferences(o.ref.id);$('reference-attached').checked=true;setHistoryOpen(false);}
  const evidenceRun=o.evidence?{state:'done',message:'用户导入的空间证据'}:gpuRun;
  window.poohStart?.gpu(pid,evidenceRun);
  if(!o.generate){toast(o.media?'素材已导入。在右边选择做法，可以补充要求，再发送。':'素材已导入');return;}
  const extra=(o.cloud?'本项目附带用户导入的点云 evidence/reference.ply：坐标和单位未知，没有和照片或视频的相机配准，只作形状参考，不要假定它与画面对齐。':'')+
   (o.scene?'本项目以用户导入的 GLB 场景为起点，在它上面修改，保留未要求改动的部分。':'');
  if(video)await window.poohVideoTools?.prompt(evidenceRun,o.videoMode,extra);
  else await autoGenerate(extra+photoModelingPrompt(evidenceRun,o.images),tr('Build a scene from the imported photos'));
 }
 async function continueSegment(result,original){
  const options=original?{...original,ref:null,evidence:null,cloud:null,scene:null}:
    {steps:[],generate:false,videoMode,sampling,media:'video'};
  await finishImport(result.project.id,result.video,options);
 }

 // ---------------------------------------------------------------- entry points
 for(const id of ['video-create','image-create','import-direct'])
  document.getElementById(id)?.addEventListener('click',e=>{e.stopImmediatePropagation();e.preventDefault();open([],{choose:true});},true);
 document.addEventListener('drop',e=>{
  const files=[...(e.dataTransfer?.files||[])];if(!files.length)return;
  e.preventDefault();e.stopImmediatePropagation();dialog.classList.remove('imp-over');
  try{dragDepth=0;}catch{}const hint=$('drop-hint');if(hint)hint.hidden=true;
  open(files);
 },true);
 root.poohImportDialog={open,close,continueSegment,items:()=>items.map(i=>({name:i.name,kind:i.kind,error:i.error})),plan:()=>lastPlan};
})(typeof window==='undefined'?globalThis:window);
