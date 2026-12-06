/* A frozen view can be reviewed and revised without spending an image generation. */
'use strict';
(()=>{
 const tools=window.poohSceneTools,panel=document.getElementById('scene-tools');if(!tools||!panel)return;
 const nav=document.createElement('button');nav.textContent='AI 出图';nav.dataset.tab='images';panel.querySelector('nav').append(nav);
 const section=document.createElement('section');section.dataset.page='images';section.hidden=true;
 section.innerHTML=`<label>模式<select id="vi-mode"><option value="auto">自动判断</option><option value="edit_original">改原图</option><option value="new_view">新视角</option></select></label>
 <p id="vi-reason"></p><label>改动前的版本<select id="vi-base"></select></label><button id="prepare-view-image">从当前机位准备方案</button>
 <fieldset><legend>底图与参考图</legend><div id="vi-refs"></div><button id="vi-add">添加参考图</button></fieldset>
 <label>构图约束<select id="vi-strength"><option value="strict" selected>严格</option><option value="moderate">适中</option><option value="loose">宽松</option></select></label><p id="vi-strength-info"></p>
 <fieldset><legend>场景控制图</legend><div id="vi-controls"></div><label>目标机位编辑底图<select id="vi-edit-base"><option value="">不指定</option><option value="render">白模图</option><option value="source-colour">原片上色图</option></select></label><label><input id="vi-consistency" type="checkbox" checked>参考之前采用过的生成图</label></fieldset>
 <details><summary>实际发送的图片与图板</summary><div id="vi-inputs"></div></details>
 <details open><summary>标注图和改动清单</summary><img id="vi-annotation" hidden style="width:100%"><ol id="vi-changes"></ol></details>
 <details><summary>3D 场景信息</summary><pre id="vi-info" style="white-space:pre-wrap"></pre></details>
 <div id="vi-sheet"></div><p id="view-image-status" role="status"></p>
 <small>使用已连接的 Codex 账号额度。GPT 生图不能保证像素级不变。</small><div id="view-image-jobs"></div>`;
 panel.querySelector('footer').before(section);
 const sheet=poohGenerationPlan.sheet({language:'vi-lang',understanding:'vi-understanding',direction:'view-image-prompt',
  review:'vi-review',confirm:'vi-confirm',confirmLabel:'确认并出图'});
 sheet.revise.textContent='请 Codex 核对方案';
 section.querySelector('#vi-sheet').append(sheet.element);
 const $=id=>document.getElementById(id),status=$('view-image-status');
 const file=(pid,path)=>'/api/projects/'+encodeURIComponent(pid)+'/files/'+path.split('/').map(encodeURIComponent).join('/');
 const el=(tag,value)=>{const node=document.createElement(tag);if(value!=null)node.textContent=value;return node;};
 const modeNames={edit_original:'改原图',new_view:'新视角'},roles={...poohViewReferencePicker.roles,appearance:'外观参考',consistency:'一致性参考'};
 const controlNames={render:'白模图','source-colour':'原片上色图','colour-ids':'人物和物体色块图',depth:'深度图',skeleton:'骨架图'};
 let enabledControls=['render','source-colour','colour-ids'];
 let selectedShot=null,active='',busy=false,task=null,versions={},frozen=null,slots=[],dirtyRefs=false,last='';
 const key=()=>state.project?.id+':'+state.project?.version+':'+(state.preview?.id||'');
 const endpoint=()=>'/api/projects/'+state.project.id+'/view-images';
 const post=(url,body)=>api(url,{method:'POST',body:JSON.stringify(body)});
 const pathFor=(j,n)=>file(j.project_id,j.guide.slice(0,j.guide.lastIndexOf('/')+1)+n);
 const lang=()=>$('vi-lang').value;
 function buttons(){
  $('vi-confirm').disabled=busy||dirtyRefs||task?.status!=='reviewed'||!!$('view-image-prompt').value.trim();
  $('vi-review').disabled=busy||!task||!slots.length||!['reviewed','ready_for_review'].includes(task.status);
  $('prepare-view-image').disabled=busy;$('vi-base').disabled=busy;$('vi-mode').disabled=busy;
  $('vi-strength').disabled=busy||$('vi-mode').value==='edit_original'||!!$('vi-edit-base').value;
  $('vi-edit-base').disabled=busy;
  $('vi-add').disabled=busy||!state.project||slots.length>=32;
  for(const check of section.querySelectorAll('#vi-controls input, #vi-consistency'))check.disabled=busy||(check.dataset.control&&$('vi-strength').value==='loose');
 }
 function show(){
  const t=task,en=lang()==='en';
  const d=t?.comparison?.delta;
  const meanings={strict:'严格：推荐，站位和大小最准。',moderate:'适中：白模头手很差时用。',loose:'宽松：允许重新构图，探索用。'};
  $('vi-strength-info').textContent=t&&!dirtyRefs?t.plan.layout_meaning?.[en?'en':'zh']||meanings[$('vi-strength').value]:window.poohI18n?.t(meanings[$('vi-strength').value])||meanings[$('vi-strength').value];
  $('vi-reason').textContent=t?(en?'Automatic: '+(t.comparison.auto_mode==='new_view'?'new view':'edit original'):'自动判断：'+modeNames[t.comparison.auto_mode])+' · '+(d?
   (en?`rotation ${d.rotation_deg}°, position ${d.position_percent}% of scene, FOV Δ ${d.fov_delta_deg}°`:`旋转差 ${d.rotation_deg}°，位置差为场景尺度的 ${d.position_percent}%，视野差 ${d.fov_delta_deg}°`):(en?'No registered source camera':'缺少已配准的原片相机')):'';
  if(t?.annotation_basis?.startsWith('target render'))$('vi-reason').textContent+=en?' · Marks shown on the target render':' · 缺少已配准原图，标注显示在目标白模上';
  if(t?.fallback)$('vi-reason').textContent+=en?' · Limited evidence for automatic selection':' · 自动挑选依据不足';
  $('vi-annotation').hidden=!t;if(t)$('vi-annotation').src=file(t.project_id,t.annotated);
  $('vi-changes').replaceChildren(...(t?(en?t.plan.changes:t.changes_zh):[]).map(s=>el('li',s.replace(/^\d+\. /,''))));
  $('vi-info').textContent=t?(en?t.plan.scene_info:t.scene_info_zh):'';
  sheet.display(dirtyRefs?null:t?.plan?.review);
  const inputs=$('vi-inputs');inputs.replaceChildren();
  for(const [i,r] of (t?.plan?.images||[]).entries()){
   const row=el('div'),img=el('img');img.src=pathFor(t,r.path);img.style.cssText='width:100%;max-height:240px;object-fit:contain';
   const title=controlNames[r.role]||roles[r.role]||({'identity-sheet':'认人图板','appearance-sheet':'外观图板','layout-sheet':'构图图板'}[r.role])||r.role;
   row.append(el('p',(i+1)+'. '+(window.poohI18n?.t(title)||title)),img);inputs.append(row);
  }
  showRefs();showControls();buttons();
 }
 function setTask(t){
  task=t;dirtyRefs=false;$('vi-strength').value=t.layout_strength||'strict';enabledControls=t.controls||enabledControls;$('vi-edit-base').value=t.plan.target_edit_base||'';
  slots=t.references.map((r,i)=>({source:{task_id:t.id,index:i},manual:!!r.manual,purpose:r.purpose,person:r.person,object_id:r.object_id,note:r.note,name:r.name,src:pathFor(t,r.path)}));
  show();
 }
 function editRefs(){dirtyRefs=true;sheet.display(null);showRefs();buttons();}
 async function pick(index=null){
  const k=key();
  try{
   const catalogue=await api(endpoint()+'/sources');if(k!==key())return;
   await poohViewReferencePicker.open({catalogue,file:p=>file(state.project.id,p),objects:task?.objects||[],initial:index===null?null:slots[index],
    onselect:s=>{if(k!==key())return;if(index===null)slots.push(s);else slots[index]=s;editRefs();}});
  }catch(e){status.textContent=e.message;}
 }
 function showControls(){
  const list=$('vi-controls');list.replaceChildren();
  for(const [name,label] of Object.entries(controlNames)){
   const row=el('label'),check=el('input');check.type='checkbox';check.dataset.control=name;check.checked=enabledControls.includes(name);check.disabled=busy;
   check.onchange=()=>{enabledControls=Object.keys(controlNames).filter(k=>k===name?check.checked:enabledControls.includes(k));editRefs();};row.append(check,el('span',label));
   if(task){const img=el('img');img.src=pathFor(task,name+((task.layout_strength||'strict')!=='strict'&&['render','colour-ids','depth'].includes(name)?'-layout':'')+'.png');img.style.cssText='width:70px;max-height:60px;object-fit:contain';row.append(img);}list.append(row);
  }
 }
 function showRefs(){
  const list=$('vi-refs');list.replaceChildren();
  slots.forEach((s,i)=>{
   const row=el('div');row.dataset.referenceIndex=i;row.append(el('p',(window.poohI18n?.t(roles[s.purpose])||roles[s.purpose])+(s.person?' · '+s.person:'')+' · '+s.name));
   const img=el('img');if(s.src){img.src=s.src;img.style.cssText='max-width:100%;max-height:110px';row.append(img);}
   if(s.note)row.append(el('p',s.note));
   const edit=el('button','修改参考图'),remove=el('button','移除'),up=el('button','上移'),down=el('button','下移');
   edit.onclick=()=>pick(i);remove.onclick=()=>{slots.splice(i,1);editRefs();};
   up.onclick=()=>{[slots[i-1],slots[i]]=[slots[i],slots[i-1]];editRefs();};down.onclick=()=>{[slots[i+1],slots[i]]=[slots[i],slots[i+1]];editRefs();};
   edit.disabled=remove.disabled=busy;up.disabled=busy||i===0;down.disabled=busy||i===slots.length-1;
   row.append(edit,up,down,remove);list.append(row);
  });
  for(const r of task?.dropped||[])list.append(el('p',(r.name||r.person||'')+' · '+(window.poohI18n?.t('超出输入上限，未加入本次方案')||'超出输入上限，未加入本次方案')));
 }
 $('vi-add').onclick=()=>pick();
 $('vi-edit-base').onchange=()=>{if($('vi-edit-base').value)$('vi-strength').value='strict';editRefs();show();};
 $('vi-strength').onchange=()=>{enabledControls=$('vi-strength').value==='loose'?['colour-ids','depth','skeleton']:['render','source-colour','colour-ids'];editRefs();show();};
 $('vi-consistency').onchange=()=>{slots=slots.filter(s=>s.purpose!=='consistency');editRefs();};
 function activate(){
  active=key();$('vi-strength').value='strict';$('vi-edit-base').value='';enabledControls=['render','source-colour','colour-ids'];task=null;frozen=null;slots=[];versions={};dirtyRefs=false;last='';status.textContent='';
  $('view-image-prompt').value='';$('vi-mode').value='auto';$('vi-lang').value=window.poohI18n?.lang||'zh';show();
 }
 async function refresh(){
  if(!state.project)return;if(key()!==active)activate();
  const k=key(),pid=state.project.id,data=await api(endpoint());if(k!==key())return;
  if(!Object.keys(versions).length){versions=data.versions||{};
   const sel=$('vi-base');sel.replaceChildren();for(const id of Object.keys(versions)){
    const label=state.project.history.find(v=>v.id===id)?.label||'当前版本';sel.append(new Option(label+' · '+id.slice(0,8),id));}
   sel.value=state.preview?.base_version||state.project.version;
  }
  const signature=JSON.stringify(data.jobs.map(j=>[j.id,j.status,j.results.length,j.results.at(-1)?.accepted]));
  if(signature!==last){last=signature;const list=$('view-image-jobs');list.replaceChildren();
   for(const j of data.jobs){
    if(!j.results.length&&['ready_for_review','reviewed'].includes(j.status)){
     if(j.status==='reviewed'&&(!task||j.id!==task.id)){const b=el('button','查看已核对方案');b.dataset.reviewTask=j.id;b.onclick=()=>{frozen=null;setTask(j);};list.append(b);}continue;
    }
    const card=el('div');card.className='image-job';card.dataset.jobId=j.id;card.append(el('strong',modeNames[j.mode]||window.poohI18n.t('AI images')),el('p',j.message||j.status));
    const result=j.results.at(-1);
    if(result){
     const group=el('div');group.style.cssText='display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:4px';
     for(const [label,url] of [['生成结果',file(pid,result.path)],['原图',j.references?.[0]&&pathFor(j,j.references[0].path)],['当前白模',file(pid,j.guide)]]){
      if(!url)continue;const a=el('a',label),img=el('img');a.href=url;a.target='_blank';img.src=url;img.style.width='100%';a.prepend(img);group.append(a);
     }card.append(group);
     const adopt=el('button',result.accepted?'取消采用':'采用此生成图');adopt.onclick=()=>operate(async()=>{await post(endpoint()+'/'+j.id+'/adopt',{index:j.results.length-1,accepted:!result.accepted});last='';await refresh();});card.append(adopt);
     if(j.mode==='new_view'&&!j.comparison_of&&new URLSearchParams(location.search).has('view_image_control')){
      const compare=el('button','旧做法对照');compare.id='vi-comparison';
      compare.onclick=()=>operate(async()=>{setTask(await post(endpoint()+'/'+j.id+'/comparison',{plan_sha256:j.confirmed_plan_sha256,method:'legacy'}));status.textContent='旧做法对照';});card.append(compare);
     }
     const labels={outside_similarity:'未改动区域相似度',inside_mean_change:'改动区域平均变化',edge_alignment:'轮廓对齐度',guide_edge_recall:'白模轮廓召回率',result_edge_precision:'结果轮廓精确率'};
     for(const [name,v] of Object.entries(result.checks||{})){if(name==='warning'){if(v)card.append(el('p',v));}else{const p=el('p');p.append(el('span',labels[name]||name),' · '+(v==null?'—':(100*v).toFixed(1)+'%'));card.append(p);}}
    }
    if(['queued','running'].includes(j.status)){const b=el('button','取消生成');b.onclick=()=>operate(async()=>{await post(endpoint()+'/'+j.id+'/cancel',{});await refresh();});card.append(b);}
    const details=el('details');details.append(el('summary','出图资料'));
    const a=el('a','下载出图资料');a.href=file(pid,j.package)+'?download=1';details.append(a);
    if(result){const download=el('a','下载生成图片');download.href=file(pid,result.path)+'?download=1';details.append(download);}
    if(!['queued','running'].includes(j.status)){
     const upload=el('button','导入其他生成图片');upload.onclick=()=>importResult(pid,j.id);details.append(upload);
    }
    card.append(details);list.append(card);
   }
  }
  buttons();
 }
 async function prepare(recapture=true,override=false){
  const k=key(),base=$('vi-base').value||state.project.version,mode=$('vi-mode').value;
  if(recapture||!frozen)frozen=await poohViewCapture.capture(versions[base]||state.project.model,selectedShot?.model===model?selectedShot:null,base);
  const payload={...frozen,layout_strength:$('vi-strength').value,controls:enabledControls,target_edit_base:$('vi-edit-base').value,consistency:$('vi-consistency').checked,version:state.project.version,candidate_id:state.preview?.id,mode,base_version:base};
  if(!override&&!state.project.reconstruction&&!state.project.references?.length&&window.poohWatch?.needed()){
   const origin=window.spatialSceneAnimation?.info().videoOrigin||0;
   payload.source_times=(await poohWatch.originals(3)).map(s=>origin+s.t);
  }
  if(override)payload.references=slots.map(s=>{if(!s.source)throw Error('请选择原图');return {...s.source,manual:s.manual!==false,purpose:s.purpose,person:s.person,object_id:s.object_id,note:s.note,crop_fraction:s.crop_fraction};});
  if(k!==key())return;
  const t=await post(endpoint(),payload);if(k===key())setTask(t);
 }
 async function operate(fn){
  if(busy)return;busy=true;buttons();
  try{await fn();}catch(e){status.textContent=e.message;}finally{busy=false;showRefs();buttons();}
 }
 function importResult(pid,jid){
  const input=el('input');input.type='file';input.accept='image/png';input.onchange=()=>operate(async()=>{
   const f=input.files[0];if(!f)return;if(f.size>10000000)throw Error('图片超过 10 MB');
   const image=await new Promise((ok,no)=>{const r=new FileReader();r.onload=()=>ok(r.result);r.onerror=no;r.readAsDataURL(f);});
   await post('/api/projects/'+pid+'/view-images/'+jid+'/results',{image,provider:'用户导入的图片生成结果'});await refresh();
  });input.click();
 }
 function open(){if(window.poohImageCanvas&&!new URLSearchParams(location.search).has('view_image_control'))return poohImageCanvas.open(selectedShot?.model===model?[PoohImageCanvasCore.freeze(selectedShot.pose,selectedShot.time,selectedShot.aspect,window.poohShotMode?.info().camera||'当前机位',window.poohShotMode?.activeCamera())]:undefined);tools.page('images');operate(async()=>{await refresh();if(!task){status.textContent='正在读取原片和场景…';await prepare();status.textContent='';}});}
 nav.onclick=()=>{selectedShot=null;open();};
 $('prepare-view-image').onclick=()=>operate(async()=>{await refresh();await prepare(true,dirtyRefs);status.textContent='';});
 function changedBase(recapture){
  task=null;dirtyRefs=false;slots=[];show();
  operate(()=>prepare(recapture));
 }
 $('vi-mode').onchange=()=>{if($('vi-mode').value==='edit_original')$('vi-strength').value='strict';changedBase(false);};$('vi-base').onchange=()=>changedBase(true);
 $('vi-lang').onchange=show;window.addEventListener('pooh-language',e=>{$('vi-lang').value=e.detail.lang;show();});
 $('view-image-prompt').oninput=buttons;
 $('vi-review').onclick=()=>operate(async()=>{
  const k=key();if(dirtyRefs)await prepare(false,true);if(k!==key())return;
  const note=$('view-image-prompt');status.textContent='Codex 正在核对方案…';
  const j=await post(endpoint()+'/'+task.id+'/plan',{direction:note.value.trim()});if(k!==key())return;
  setTask(j);note.value='';status.textContent='请核对后确认出图';
 });
 $('vi-confirm').onclick=()=>operate(async()=>{const t=task;if(!t||dirtyRefs||$('view-image-prompt').value.trim())return;
  const j=await post(endpoint()+'/'+t.id+'/generate',{plan_sha256:t.plan_sha256});if(key()!==active)return;task=j;status.textContent=j.message;last='';await refresh();
 });
 setInterval(()=>{if(!document.hidden&&!section.hidden&&!busy)refresh().catch(e=>status.textContent=e.message);},3000);

 function imageData(bytes,w,h,gray=false){const canvas=document.createElement('canvas');canvas.width=w;canvas.height=h;const ctx=canvas.getContext('2d'),pixels=ctx.createImageData(w,h);for(let y=0;y<h;y++)for(let x=0;x<w;x++){const src=(h-1-y)*w+x,dst=(y*w+x)*4;if(gray){const v=bytes[src];pixels.data.set([v,v,v,255],dst);}else pixels.data.set(bytes.subarray(src*4,src*4+4),dst);}ctx.putImageData(pixels,0,0);return canvas.toDataURL('image/png');}
 function capture(){
  if(!model||state.layer!=='model')throw Error('请先打开白模场景');if(state.preview)throw Error('请先接受或舍弃当前候选');
  window.spatialSceneAnimation?.pause();draw();camera.updateMatrixWorld(true);
  const shot=selectedShot?.model===model&&window.poohShotMode?.active()?selectedShot:null;
  const cam=camera.clone(),vp=renderer.getViewport(new THREE.Vector4()),w=1024,h=Math.max(16,Math.min(2048,Math.round(w/(shot?.aspect||vp.z/vp.w))));
  if(shot){cam.position.fromArray(shot.pose.position);cam.quaternion.fromArray(shot.pose.quaternion);cam.fov=shot.pose.fov;cam.aspect=shot.aspect;cam.updateProjectionMatrix();cam.updateMatrixWorld(true);}
  const render=()=>tools.renderShot(renderer,cam),stage=window.poohStage;
  const frame=draw=>shot?stage.frame(shot.time,()=>stage.without(shot.pose.pov,draw),shot.pose):stage?.modelFrame?stage.modelFrame(draw,cam):draw();
  // Keep the actual projection, including principal-point offsets and animated intrinsics.
  const saved={target:renderer.getRenderTarget(),viewport:vp,scissor:renderer.getScissor(new THREE.Vector4()),test:renderer.getScissorTest(),override:scene.overrideMaterial,tone:renderer.toneMapping,encoding:renderer.outputEncoding,clear:renderer.getClearColor(new THREE.Color()),alpha:renderer.getClearAlpha()};
  const target=new THREE.WebGLRenderTarget(w,h),guides={};let encoded;
  // setRenderTarget installs its physical-pixel viewport. setViewport would scale it by the screen DPR a second time.
  try{renderer.setScissorTest(false);renderer.setRenderTarget(target);
   for(const kind of ['render','normal','depth']){
    const passes=window.poohPasses,material=kind==='render'||passes?null:kind==='normal'?new THREE.MeshNormalMaterial():new THREE.MeshDepthMaterial({depthPacking:THREE.RGBADepthPacking});
    scene.overrideMaterial=material;renderer.outputEncoding=kind==='render'?saved.encoding:THREE.LinearEncoding;renderer.toneMapping=kind==='render'?saved.tone:THREE.NoToneMapping;renderer.setClearColor(kind==='depth'?0xffffff:0x20242a,1);renderer.clear();frame(()=>kind==='render'||!passes?render():passes.dressed(kind==='depth'?'packed':'normal',cam,render));
    const bytes=new Uint8Array(w*h*4);renderer.readRenderTargetPixels(target,0,0,w,h,bytes);
    if(kind==='depth'){encoded=PoohStudioCore.encodeLogDepth(PoohStudioCore.decodePackedDepth(bytes,cam.near,cam.far));guides.depth=imageData(encoded.pixels,w,h,true);}else guides[kind]=imageData(bytes,w,h);
    material?.dispose();scene.overrideMaterial=null;
   }
  }finally{scene.overrideMaterial=saved.override;renderer.toneMapping=saved.tone;renderer.outputEncoding=saved.encoding;renderer.setRenderTarget(saved.target);renderer.setViewport(saved.viewport);renderer.setScissor(saved.scissor);renderer.setScissorTest(saved.test);renderer.setClearColor(saved.clear,saved.alpha);target.dispose();draw();}
  return {guides,camera:{position:cam.position.toArray(),quaternion:cam.quaternion.toArray(),projection_matrix:cam.projectionMatrix.toArray(),width:w,height:h,time_seconds:shot?.time??window.spatialSceneAnimation?.state()?.clip_time_seconds??0},depth_encoding:{kind:'log_camera_z_u8',z_min:encoded.zMin,z_max:encoded.zMax},draft:tools.snapshot()};
 }
 const quick=document.createElement('button');quick.type='button';quick.id='toolbar-image';quick.className='tool tb-text';quick.title='出图 · 按你现在看的角度，结合原图生成一张真实感图片';quick.innerHTML='<svg viewBox="0 0 16 16" width="15" height="15" aria-hidden="true"><path d="M2 3h12v10H2zM2 11l3.5-3.5 3 3 2-2L14 12" fill="none" stroke="currentColor" stroke-width="1.4" stroke-linejoin="round"/></svg><span class="tb-label">出图</span>';
 quick.onclick=()=>{if(window.poohImageCanvas&&!new URLSearchParams(location.search).has('view_image_control')){selectedShot=null;poohImageCanvas.open();return;}if(!panel.hidden&&!section.hidden){panel.hidden=true;return;}window.poohShotMode?.exit?.();nav.onclick();};
 const seat=()=>{const tb=document.querySelector('.toolbar');if(tb&&quick.parentNode!==tb){tb.append(quick);window.poohToolbar?.sync?.();}};seat();setInterval(seat,1000);
 window.poohViewImages={capture,refresh,fromShot(pose,aspect,time){selectedShot={model,pose,aspect,time};task=null;open();}};
})();
