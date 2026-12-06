/* First run of a project with no model yet (a scan, photos or a video): pick a method, add a note if wanted, Send.
   Picking only selects; nothing runs on import or on a pick. The built-in method text is attached here, the user's
   note goes first and wins over it, and the conversation shows only the short line.
   For scans every request, picked or typed, also gets the coordinate, Skill and delivery rules.
   - Generate a white model by separating objects, keeping cleaned free-form surfaces and rebuilding regular parts.
   - Clean up the mesh by preserving the scanned shape, repairing it and simplifying it.
   Photo and video prompts stay in app.js and video-generation.js. */
'use strict';
(root=>{
 const BASE='\n[扫描文件项目] 本项目只有用户导入的扫描 evidence/reference.ply（可能是点云，也可能已带三角面，先检查），没有照片或标定相机。'+
  '坐标：PLY 与网页都是 glTF Y 向上；Blender = (x, -z, y)，工作台载入时已转换好。保持位置、朝向和尺寸与扫描一致，不要自行旋转、缩放或居中；单位未知，不假定为米。'+
  '扫描的上方向可能不是 Y：从桌面、地面等大平面判断真正的上方向，只用于理解结构，并在回复里说明。'+
  '先按 Skill 的 references/modeling/object-method-selection.md 选每个物体的建法，再读 measure-model-compare.md。'+
  '与扫描同视角对照：先绕一圈看整体（约 4 个方向），再按风险加看，不要只看这 4 面：俯视、仰视（底面和内侧）、每个转角、物体接触处、细薄部位、新补或新建的部位；怀疑起伏或接缝时用侧光贴着表面看。每个物体至少一张近景。这样的完整检查做两次：第一版之后和交付之前；中间只复看改过的地方。没看过的方向在回复里列出，不要说已检查。报告偏差、推测部分和未完成项，不要把扫描的尖刺、破洞、碎片当成真实结构。'+
  '交付：最终场景和 GLB 里删除名为 reference 的原始扫描物体（要用的面先复制到自己的物体里；原文件仍在 evidence），只留一份模型，不要留隐藏的副本。'+
  '先尽快做出一版完整、可交付的场景，再逐步细修；每次 run_blender 之后场景里只能有交付物体，对照用的副本只在 measure_scene 里临时建。';
 // Preserve scanned detail on free-form parts and rebuild regular geometry.
 const MIXED='做法（混合）：先辨认有哪些物体，为每个物体选做法并在回复里列出。'+
  '自由形体（布料、植物、花、人物、雕塑、石头等）保留扫描表面：从扫描复制对应的面，按位置、法线、连通性和顶点颜色拆成独立、有名字的物体，再修整；不要用球、管、样条或波浪曲线重新捏。'+
  '规则形体（盆、台座、桌面、箱体、墙、门窗等）按扫描截面重新建规整的几何，有真实厚度和倒角。判断不了时按自由形体处理。'+
  '修整扫描表面：删漂浮碎片和边缘尖刺，补小洞，合并重复点、统一法线，只做轻度平滑；细枝、花瓣、褶皱要保留，减面优先减平坦处。只有点、没有面时先重建表面。'+
  '物体交界处切干净，规则物体替换后删除对应的扫描面，避免重叠、缝隙和穿插。'+
  '缺失的边缘（如布的下摆）顺着已有走向补成完整边缘，只补缺口，标为推测；完全没扫到的部分不虚构。总面数 30 万以内，细节多的物体多分配。'+
  '读 references/repair/local-surface-repair.md；规则物体读 control-mesh-editing.md。'+
  '完成前逐个物体验收：与扫描同视角近景对照，并抽样测量到扫描表面的距离（中位数和 95 分位，占整体尺寸的百分比）；自由形体的轮廓或细枝、花瓣、褶皱明显少于扫描时，回去修，不要直接交付。';
 const CLEAN='做法：保留扫描的真实形状，整理成干净的网格：已有三角面就在它上面修，只有点才重建表面。'+
  '删除漂浮碎片和边缘尖刺，补小洞（大的缺失不硬补），去重点、统一法线，适度平滑但保留棱边和细枝，再减面到 20 万面以内。'+
  '读 references/repair/local-surface-repair.md。报告处理前后的顶点数、面数、碎片数和开口数；处理后与原扫描一样时，不能说已完成。';
 const FREE='没有说明做法时：要“白模、重建、可编辑”就拆成独立物体：自由形体（布料、植物等）保留并修整扫描表面，规则形体（盆、台座等）重新建；要“转网格、清理、修复”就保留扫描形状并实际清理。只把原扫描换个颜色或复制一份不算完成。';
 const TASKS={
  mixed:{label:'生成白模',hint:'植物、布料等保留扫描细节，盆和台座等规则物体重新建',request:'按这份扫描生成白模',prompt:'用这份扫描生成一个干净、可编辑、拆成独立物体的白模场景。'+MIXED},
  clean:{label:'整理成网格',hint:'保留扫描形状：去碎片、补小洞、平滑、减面',request:'把这份扫描整理成干净的网格',prompt:'把这份扫描整理成干净、可编辑的三维网格。'+CLEAN},
 };
 const scanOnly=s=>!!(s.cloud&&!s.model&&!s.preview);
 // Added to every request on a scan-only project; a one-click task already says how to do it.
 function instructions(s,instruction){return scanOnly(s)?BASE+(Object.values(TASKS).some(t=>instruction.includes(t.prompt))?'':FREE):'';}
 // The note comes first; built-in method text follows and gives way to it.
 const withNote=(note,prompt)=>(note?'用户的补充要求（与后面的内置做法冲突时，以这里为准）：'+note+'\n':'')+prompt;
 const label=(request,note)=>note?request+'：'+note:request;
 // What a project can start with: {kind, options}; null once it has a model, or has nothing to start from.
 function kindOf(s){
  if(scanOnly(s))return 'scan';
  if(s.preview||s.meshes>0)return null;
  return s.videos>0?'video':s.photos>0?'photo':null;
 }
 root.poohScan={TASKS,instructions,scanOnly,withNote,label,kindOf};
 if(typeof document==='undefined'||!document.getElementById('chat-composer'))return;

 const $$=id=>document.getElementById(id);
 const OPTIONS={
  scan:Object.entries(TASKS).map(([id,t])=>({id,label:t.label,hint:t.hint})),
  photo:[{id:'photo',label:'生成白模',hint:'根据这些照片建可编辑的白模'}],
  video:[{id:'static',label:'静态白模',hint:'空间、布景、家具陈设。镜头在动也没关系'},{id:'dynamic',label:'动态白模 · 4D',hint:'人物动作、物体移动、开门关门这类要动起来的'}],
 };
 const ASK={scan:'这份扫描要怎么处理？',photo:'这些照片要怎么处理？',video:'这段视频要怎么处理？'};
 const current=()=>({cloud:typeof cloud!=='undefined'&&cloud,model:typeof model!=='undefined'&&model,preview:state.preview,
  meshes:typeof meshList!=='undefined'?meshList.length:0,videos:state.project?.videos?.length||0,photos:(state.project?.references||[]).filter(r=>!r.source_video&&r.reconstruction_frame===undefined&&!r.calibration).length});   // the user's own photos, not frames the GPU step added
 const bar=document.createElement('div');bar.id='scan-tasks';bar.hidden=true;
 const ask=document.createElement('span'),row=document.createElement('div'),cost=document.createElement('small');row.className='st-row';cost.textContent='发送后才开始，会用模型额度';bar.append(ask,row,cost);
 $$('chat-composer').insertBefore(bar,$$('chat-input-slot'));
 let pid=null,kind=null,chosen=null,starting=false,gpuRun=null;
 function pick(id){chosen=chosen===id?null:id;paint();window.poohChat?.sync?.();$$('instruction').focus();}
 function paint(){
  ask.textContent=kind==='photo'&&state.project&&(state.project.references||[]).filter(r=>!r.source_video&&r.reconstruction_frame===undefined&&!r.calibration).length===1?'这张照片要怎么处理？':ASK[kind]||'';row.replaceChildren(...(OPTIONS[kind]||[]).map(o=>{const b=document.createElement('button');b.type='button';b.dataset.task=o.id;b.textContent=o.label;b.title=o.hint;
   b.setAttribute('aria-pressed',String(chosen===o.id));b.disabled=starting;b.onclick=()=>pick(o.id);return b;}));cost.hidden=!chosen;
 }
 function sync(){
  // While a scene is still loading the previous one is on screen, so the kind is not known yet.
  const id=state.project?.id||null,now=current(),loaded=$$('loading')?.hidden!==false&&(!state.project?.model||!!now.model),k=id&&loaded?kindOf(now):null;
  if(id!==pid||k!==kind){
   pid=id;kind=k;
   // A choice already made (the import window's video mode, or the only option) is preselected.
   chosen=k==='video'?(()=>{try{return localStorage.getItem('pooh-video-mode')||'static';}catch{return 'static';}})():k==='photo'?'photo':null;
   paint();window.poohChat?.sync?.();
  }
  const running=(state.jobs||[]).some(j=>['queued','running','waiting_input'].includes(j.status)),show=!!kind&&!!state.boot?.execution_enabled&&!running&&!state.busy;
  if(bar.hidden===show){bar.hidden=!show;window.poohChat?.sync?.();}
 }
 const active=()=>!bar.hidden&&!starting&&!!chosen&&pid===state.project?.id;
 async function start(){
  if(!active())return;
  if(typeof modelReady==='function'&&!modelReady())return toast('请先连接模型');
  const box=$$('instruction'),note=box.value.trim(),task=chosen,k=kind,project=state.project;
  if(note.length>2000)return toast('补充要求请控制在 2000 字以内');
  const run=gpuRun?.pid===project.id?gpuRun.run:project.prior?{state:'done',message:(project.prior.sources||[]).join('、')||'GPU 空间证据'}:null;
  const extra=k!=='scan'&&project.cloud&&project.cloud_source==='user'?'本项目附带用户导入的点云 evidence/reference.ply：坐标和单位未知，没有和照片或视频的相机配准，只作形状参考，不要假定它与画面对齐。':'';
  starting=true;paint();let ok=false;
  try{
   if(k==='scan')ok=await autoGenerate(withNote(note,TASKS[task].prompt),label(TASKS[task].request,note));
   else if(k==='video')ok=await window.poohVideoTools.prompt(run,task,withNote(note,extra),note);
   else{
    const photos=project.references.filter(r=>!r.source_video);$$('reference-auto').checked=true;renderReferences(photos.at(-1).id);$$('reference-attached').checked=true;
    ok=await autoGenerate(withNote(note,extra+photoModelingPrompt(run,photos.length)),label('用导入的图片生成白模',note));
   }
  }catch(error){toast(error.message);}
  finally{starting=false;if(!ok&&note&&!box.value&&state.project?.id===project.id)box.value=note;paint();sync();}
 }
 // Send (button or Enter) starts the picked method; with nothing picked the form works as before.
 document.addEventListener('submit',e=>{if(e.target.id!=='feedback-form'||!active())return;e.preventDefault();e.stopImmediatePropagation();start();},true);
 setInterval(sync,400);sync();
 root.poohStart={ready:active,placeholder:()=>active()?'可以补充：只要哪些物体、保留什么、细到什么程度（可不填）':'',gpu:(project,run)=>{gpuRun={pid:project,run};},info:()=>({kind,chosen,hidden:bar.hidden})};
})(typeof window==='undefined'?globalThis:window);
