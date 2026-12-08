/* Conversation side panel: each edit is a turn. The user's request (with its selection)
   is followed by the agent's steps and a candidate to accept or discard. It is a view over
   the existing feedback records and jobs; submission, runs, previews and acceptance reuse
   the workbench functions, so no second edit pipeline exists. */
'use strict';
(()=>{
 if(window.poohChat||!$('feedback-form')||!$('film-dock'))return;
 const body=document.body,icon=window.poohIcon||(()=>'');
 const ti=name=>({
  object:'<path d="M12 3 20 7.5v9L12 21l-8-4.5v-9z"/><path d="m4 7.5 8 4.5 8-4.5M12 12v9"/>',
  photo:'<rect x="3.5" y="5" width="17" height="14" rx="2"/><circle cx="9" cy="10" r="1.6"/><path d="m20.5 16-5-5L6 19"/>',
  check:'<path d="m5 12.5 4.5 4.5L19 7.5"/>',
  dot:'<circle cx="12" cy="12" r="2.2"/>',
  x:'<path d="m6 6 12 12M18 6 6 18"/>',
  up:'<path d="M12 19V5M6 11l6-6 6 6"/>',
  stop:'<rect x="7" y="7" width="10" height="10" rx="1.5"/>',
  clip:'<path d="m20 11.5-7.8 7.8a5 5 0 0 1-7.1-7.1l8.2-8.2a3.3 3.3 0 0 1 4.7 4.7l-8.2 8.2a1.7 1.7 0 0 1-2.4-2.4l7.5-7.5"/>',
  box3d:'<path d="M12 3 20 7.5v9L12 21l-8-4.5v-9z"/><path d="m4 7.5 8 4.5 8-4.5M12 12v9"/>',
  sliders:'<path d="M5 6h9M18 6h1M5 12h3M12 12h7M5 18h11M20 18h-1"/><circle cx="16" cy="6" r="2"/><circle cx="10" cy="12" r="2"/><circle cx="18" cy="18" r="2"/>',
  history:'<path d="M4 12a8 8 0 1 0 2.4-5.7L4 8.5"/><path d="M4 4v4.5h4.5M12 8v4l3 2"/>',
  spark:'<path d="M12 4.5 13.8 10l5.7 2-5.7 2L12 19.5 10.2 14l-5.7-2 5.7-2z"/>',
  warn:'<path d="M12 4 21 19H3z"/><path d="M12 10v4M12 16.5v.5"/>',
  panelClose:'<rect x="3.5" y="4.5" width="17" height="15" rx="2"/><path d="M15 4.5v15M8.5 9.5 11 12l-2.5 2.5"/>',
  chat:'<path d="M5 5.5h14a1.5 1.5 0 0 1 1.5 1.5v8a1.5 1.5 0 0 1-1.5 1.5H10l-4 3.5v-3.5H5A1.5 1.5 0 0 1 3.5 15V7A1.5 1.5 0 0 1 5 5.5z"/>'}[name]);
 // model/cloud are top-level `let` bindings in app.js, not window properties.
 const hasScene=()=>(typeof model!=='undefined'&&!!model)||(typeof cloud!=='undefined'&&!!cloud);
 const svg=(name,size=14)=>`<svg viewBox="0 0 24 24" width="${size}" height="${size}" fill="none" stroke="currentColor" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${ti(name)}</svg>`;

 // ---------- Panel skeleton ----------
 const panel=document.createElement('aside');panel.id='pooh-chat';panel.setAttribute('aria-label','编辑对话');
 panel.innerHTML=`<header class="chat-head"><div class="chat-title"><strong id="chat-project"></strong><span id="chat-version"></span></div><button type="button" id="chat-notes" aria-haspopup="dialog">项目说明</button><button type="button" id="chat-versions" title="场景与版本" aria-label="场景与版本">${svg('history',16)}</button><button type="button" id="chat-collapse" title="收起对话栏" aria-label="收起对话栏">${svg('panelClose',16)}</button></header>
 <div id="chat-thread" role="log" aria-live="polite"></div>
 <div class="chat-composer" id="chat-composer"><div id="chat-context"></div><div id="chat-input-slot"></div>
 <div class="chat-bar"><button type="button" id="chat-attach" title="原图对照 · 附加参考图" aria-label="附加参考图">${svg('clip',16)}</button><button type="button" id="chat-brush" title="涂抹选区" aria-label="涂抹选区"><svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M14.5 4.5 19.5 9.5 11 18l-5-5z"/><path d="M6 13c-2 0-3 1.4-3 3.2 0 1.2-.6 2.1-1.2 2.8 2.8.6 6.2-.2 7.2-3"/></svg></button><button type="button" id="chat-region" title="3D 选区" aria-label="3D 选区">${svg('box3d',16)}</button><button type="button" id="chat-settings" title="生成设置" aria-expanded="false">${svg('sliders',15)}<span id="chat-settings-label">白模</span></button><span class="chat-spacer"></span><button type="button" id="chat-model" title="模型连接"></button><span id="chat-send-slot"></span></div>
 <div id="chat-settings-pop" hidden></div></div>`;
 body.append(panel);body.classList.add('chat-on');

 // Collapse: the panel folds away and the 3D view takes the full width; a small tab on the right brings it back.
 // The choice is remembered in this browser.
 const reopen=document.createElement('button');reopen.type='button';reopen.id='chat-reopen';reopen.title='展开对话栏';reopen.setAttribute('aria-label','展开对话栏');
 reopen.innerHTML=`${svg('chat',16)}<span>对话</span><i id="chat-reopen-dot" hidden></i>`;body.append(reopen);
 const setCollapsed=on=>{body.classList.toggle('chat-collapsed',on);reopen.hidden=!on;try{localStorage.setItem('pooh-chat-collapsed',on?'1':'');}catch(e){}};
 $('chat-collapse').onclick=()=>setCollapsed(true);
 reopen.onclick=()=>{setCollapsed(false);$('chat-reopen-dot').hidden=true;};
 let startCollapsed=false;try{startCollapsed=localStorage.getItem('pooh-chat-collapsed')==='1';}catch(e){}
 setCollapsed(startCollapsed);
 // While folded, a dot on the tab says something new arrived in the conversation.
 new MutationObserver(()=>{if(body.classList.contains('chat-collapsed'))$('chat-reopen-dot').hidden=false;}).observe($('chat-thread'),{childList:true});
 window.poohChatPanel={collapse:()=>setCollapsed(true),expand:()=>reopen.click(),collapsed:()=>body.classList.contains('chat-collapsed')};

 // Reuse the existing composer pieces instead of re-implementing submission.
 const form=$('feedback-form'),textarea=$('instruction'),send=$('submit-feedback');
 $('chat-input-slot').append(form);
 form.querySelector('label[for="instruction"]')?.classList.add('sr-only');
 $('chat-send-slot').append(send);send.setAttribute('form','feedback-form');send.type='submit';
 textarea.rows=1;
 window.poohVoice?.attach(textarea,$('chat-brush'),()=>state.project?.id&&!body.classList.contains('chat-collapsed')&&!body.classList.contains('director-on')&&!document.querySelector('.image-canvas:not([hidden])')?state.project.id:null);
 const advanced=$('film-advanced');if(advanced){$('chat-settings-pop').append(advanced);advanced.open=true;}

 // Stage tabs move to the top bar; each stage's tools become a small floating row in the viewport.
 const stages=$('film-stages'),topbar=document.querySelector('.topbar');
 if(stages&&topbar){stages.classList.add('top-stages');topbar.querySelector('.project-heading')?.after(stages);}
 const actions=$('film-actions');if(actions){const row=document.createElement('div');row.id='stage-tools';row.append(actions);document.querySelector('.viewport-panel').append(row);}
 $('film-dock').hidden=true;$('film-dock').classList.add('chat-replaced');
 $('review-bar')?.classList.add('chat-replaced');

 // ---------- Composer behaviour ----------
 function autosize(){textarea.style.height='auto';textarea.style.height=Math.min(180,Math.max(22,textarea.scrollHeight))+'px';}
 textarea.addEventListener('input',()=>{autosize();sync();});
 textarea.addEventListener('keydown',e=>{if(e.key==='Enter'&&!e.shiftKey&&!e.isComposing){e.preventDefault();form.requestSubmit();}});
 $('chat-attach').onclick=()=>{if(!body.classList.contains('source-open'))$('studio-source')?.click();};
 $('chat-region').onclick=()=>window.poohRegionBox?.start();
 $('chat-brush').onclick=()=>window.poohSurfaceBrush?.start();
 $('chat-notes').onclick=()=>window.poohProjectNotes.open(state.project.id);
 $('chat-versions').onclick=()=>$('studio-layers')?.click();
 const modelPop=document.createElement('div');modelPop.id='chat-model-pop';modelPop.hidden=true;$('chat-composer').append(modelPop);
 const codexBox=$('codex-model-settings');if(codexBox){modelPop.append(codexBox);}
 $('chat-model').onclick=e=>{e.stopPropagation();
  if($('backend').value!=='codex'||!codexBox){$('open-connection')?.click();return;}
  codexBox.hidden=false;modelPop.hidden=!modelPop.hidden;if(!modelPop.hidden)$('codex-model-refresh')?.click();};
 document.addEventListener('pointerdown',e=>{if(!modelPop.hidden&&!modelPop.contains(e.target)&&!e.target.closest('#chat-model'))modelPop.hidden=true;});
 $('codex-model')?.addEventListener('change',()=>sync());
 const pop=$('chat-settings-pop');
 $('chat-settings').onclick=e=>{e.stopPropagation();pop.hidden=!pop.hidden;$('chat-settings').setAttribute('aria-expanded',String(!pop.hidden));};
 document.addEventListener('pointerdown',e=>{if(!pop.hidden&&!pop.contains(e.target)&&!e.target.closest('#chat-settings')){pop.hidden=true;$('chat-settings').setAttribute('aria-expanded','false');}});
 pop.addEventListener('change',()=>sync());

 function activeJob(){return (state.jobs||[]).filter(j=>['queued','running','waiting_input'].includes(j.status)).sort((a,b)=>b.created_at-a.created_at)[0]||null;}
 function sync(){
  const job=activeJob(),busy=!!job;
  // CSS draws the icon because other modules replace the button label.
  send.title=busy?'停止':'发送';send.setAttribute('aria-label',send.title);
  send.classList.toggle('is-ready',busy||!!textarea.value.trim());send.classList.toggle('is-stop',busy);
  send.disabled=!busy&&(!!state.preview||!textarea.value.trim()&&!window.poohStart?.ready());
  const target=document.querySelector('#chat-settings-pop .generation-target select');
  $('chat-settings-label').textContent=target?.selectedOptions?.[0]?.textContent||'设置';
  const ready=typeof modelReady==='function'&&modelReady();
  const codexPick=$('backend').value==='codex'?($('codex-model')?.selectedOptions?.[0]?.textContent||'').replace(/^默认模型 · /,''):'';
  $('chat-model').innerHTML=`<i class="${ready?'on':''}"></i>${ready?(codexPick&&codexPick!=='默认模型'?codexPick:($('backend').selectedOptions?.[0]?.textContent||'已连接').split(' ')[0]):'连接模型'}<span class="caret">⌄</span>`;
  $('chat-notes').disabled=!state.project?.id;
  $('chat-project').textContent=state.project?.title||'';
  $('chat-version').textContent=state.project?.history?.length?'v'+state.project.history.length:'';
  textarea.placeholder=state.preview?'写一句再点「继续细化」或「继续纠正」，或直接采用、放弃':window.poohStart?.placeholder()||'描述修改，或先在画面里选中物体';
  context();
 }
 // Stop: the send button becomes a cancel while a run is active.
 send.addEventListener('click',e=>{const job=activeJob();if(job){e.preventDefault();e.stopImmediatePropagation();jobAction(job,'cancel').catch(err=>toast(err.message));}},true);

 // Selection chip above the input mirrors the current mark.
 function context(){
  const box=$('chat-context');box.replaceChildren();
  if(state.mark){const c=chip(state.mark.shape==='box3d'?'box3d':'object',$('mark-summary').textContent.trim());const x=document.createElement('button');x.type='button';x.className='chip-x';x.innerHTML=svg('x',11);x.title='取消选择';x.onclick=()=>clearMark();c.append(x);box.append(c);}
  if($('reference-attached')?.checked){const name=$('reference-select')?.selectedOptions?.[0]?.textContent;if(name)box.append(chip('photo',name));}
  box.hidden=!box.children.length;
 }
 function chip(kind,text){const c=document.createElement('span');c.className='chat-chip';c.innerHTML=svg(kind,12);c.append(document.createTextNode(text));return c;}

 // ---------- Thread ----------
 const thread=$('chat-thread');
 const STATUS={queued:'排队中',running:'正在修改',waiting_input:'需要你确认',review:'结果待确认',accepted:'已采用',answered:'已回复',rejected:'已放弃',cancelled:'已取消',failed:'失败',interrupted:'已中断',no_change:'没有改动'};
 function markLabel(mark){if(!mark||mark.mode==='none')return null;if(mark.shape==='box3d')return ['box3d',`3D 选区 · ${mark.objects?.length||0} 个对象`];if(mark.shape==='surface')return ['object',`涂抹选区 · ${mark.objects?.length||0} 个物体`];if(mark.mode==='lasso')return ['object',`${mark.shape==='rectangle'?'框选':'圈选'} · ${mark.objects?.length||0} 个对象`];return ['object',mark.objects?.[0]?.name||'空间位置'];}
 function userTurn(record){
  const t=document.createElement('div');t.className='turn-user';
  const chips=document.createElement('div');chips.className='turn-chips';
  const m=markLabel(record.mark);if(m){const c=chip(...m);c.title='在画面中查看这次的标记';c.classList.add('is-link');c.onclick=()=>restoreMark(record);chips.append(c);}
  for(const ref of record.references||[])chips.append(chip('photo',ref.name));
  if(chips.children.length)t.append(chips);
  // Older records only stored the full agent text; its first line is the user's request.
  const text=record.request||String(record.instruction||'').split('\n')[0];
  const bubble=el('div','turn-text',text);if(!record.request)bubble.title=record.instruction;t.append(bubble);
  return t;
 }

 // ---------- Agent events → readable steps ----------
 // Raw events mix tool calls, usage pings and streamed text; designers only need what was done.
 const TOOL_LABEL={read_task_file:'读取任务资料',view_scene_image:'查看参考图',write_script:'编写建模脚本',run_blender:'在 Blender 中建模',
  measure_scene:'测量场景',prepare_scene_evidence:'整理参考资料',inspect_metric_evidence:'查看深度和尺寸',scene_index:'清点场景物体',
  prepare_grounded_initialization:'准备初始布局',save_modeling_evidence:'记录建模依据',check_artifacts:'检查输出文件',check_common_sense:'常识检查',render_scene_preview:'渲染预览',
  inspect_edit_context:'读取修改范围',compare_reference:'与原图对比',edit_scene_asset:'修改物体',build_scene_asset:'搭建物体',sculpt_mesh:'雕刻细节',
  reconstruct_surface:'重建表面',request_video_frames:'补取视频画面',measure_cloud_structure:'测量点云结构',verify_scene_assets:'检查物体',
  expand_edit_scope:'扩大修改范围',organize_scene_evidence:'整理参考资料',review_scene_evidence:'查看参考资料',prepare_feedback_pair:'准备对比图',
  plan_scene_build:'规划要搭建的物体',inspect_scene_program:'检查建模脚本',list_input_videos:'查看输入视频'};
 const HIDDEN_STAGES=new Set(['answered','usage','step_start','step_finish','tool_use','codex_message','agent_message','review','codex_started','agent_started']);
 const STAGE_LABEL={codex_starting:'启动 Codex',agent_starting:'启动 Agent',queued:'排队等待'};
 const cleanText=text=>String(text||'').replace(/(?:\/(?:private|Users|tmp|var|home)\/|[A-Z]:\\)\S+/g,'…').replace(/\s+/g,' ').trim();
 const openSteps=new Set();
 function readableSteps(events,live){
  const steps=[];let reply='';
  for(const ev of events){
   const stage=ev.stage||'',msg=String(ev.message||'');
   if(stage==='codex_message'||stage==='agent_message'){if(msg.trim().length>=20)reply=msg.trim();continue;}
   if(stage==='tool_start'||stage==='tool_finish'){
    const tool=msg.split('：').pop().trim().replace(/^mcp__spatial__/,''),label=TOOL_LABEL[tool]||'使用工具 '+tool;
    if(stage==='tool_start')steps.push({label,live:true,tool,count:1});
    else{const open=[...steps].reverse().find(s=>s.tool===tool&&s.live);if(open)open.live=false;else steps.push({label,live:false,tool,count:1});}
    continue;}
   if(HIDDEN_STAGES.has(stage)||!msg.trim())continue;
   steps.push({label:STAGE_LABEL[stage]||cleanText(msg).slice(0,80),live:true,warn:/失败|错误|未通过|退步/.test(msg),count:1});
  }
  // Only the newest step can still be running; everything before it has finished.
  steps.forEach((s,i)=>{if(i<steps.length-1||!live)s.live=false;});
  const merged=[];for(const s of steps){const last=merged.at(-1);if(last&&last.label===s.label&&!s.warn){last.count+=s.count;last.live=s.live;}else merged.push({...s});}
  return {steps:merged,reply:cleanText(reply)===''?'':reply.trim()};
 }
 // How long the current run has taken, so the user can decide whether to stop it.
 function elapsed(since){const s=Math.max(0,Math.round(Date.now()/1000-since)),h=Math.floor(s/3600),m=Math.floor(s/60)%60;return '已运行 '+(h?h+' 小时 '+m+' 分':m?m+' 分 '+s%60+' 秒':s+' 秒');}
 setInterval(()=>{for(const n of document.querySelectorAll('.turn-elapsed'))n.textContent=elapsed(+n.dataset.since);},1000);
 function agentTurn(record,job){
  const t=document.createElement('div');t.className='turn-agent';
  const who=document.createElement('div');who.className='turn-who';who.innerHTML=svg('spark',13)+'<span>Pooh</span>';
  // Show which model actually answered, as recorded by the server for this run.
  if(job.model){const m=el('span','turn-model',String(job.model));who.append(m);}
  // The 3D priors badge indicates that the run used 3D evidence imported before it started.
  const prior=state.project?.prior,withPrior=prior&&(!job.created_at||job.created_at>=prior.at-1);
  if(withPrior){const b=el('span','turn-prior',prior.label||'3D 先验');b.title='建模时使用了 3D 原生模型的先验：'+(prior.sources||[]).join('、');who.append(b);}
  const status=el('span','turn-status '+job.status,STATUS[job.status]||job.status);who.append(status);t.append(who);
  const live=['queued','running'].includes(job.status);
  if(live&&job.created_at){const time=el('span','turn-elapsed',elapsed(job.created_at));time.dataset.since=job.created_at;who.insertBefore(time,status);}
  const {steps,reply}=readableSteps(job.events||[],live);
  const priorStep=withPrior&&(steps.length||!live)?{label:'3D 先验：'+(prior.sources||[]).join('、')}:null;
  if(priorStep)steps.unshift(priorStep);
  const expanded=openSteps.has(job.id),shown=expanded?steps:steps.slice(-5);
  if(priorStep&&shown[0]!==priorStep)shown.unshift(priorStep);  // always first, even when collapsed
  if(shown.length){const list=document.createElement('ol');list.className='turn-steps';
   if(steps.length>shown.length||expanded&&steps.length>5){const more=document.createElement('li');more.className='steps-more';
    const b=document.createElement('button');b.type='button';b.textContent=expanded?'收起步骤':`显示全部 ${steps.length} 个步骤`;
    b.onclick=()=>{expanded?openSteps.delete(job.id):openSteps.add(job.id);lastSig='';render();};more.append(b);list.append(more);}
   shown.forEach((step,i)=>{const li=document.createElement('li');const isLive=live&&i===shown.length-1;li.className=isLive?'is-live':'';
    li.innerHTML=isLive?'<span class="spin"></span>':svg(step.warn?'warn':'check',13);
    li.append(document.createTextNode(step.label+(step.count>1?` ×${step.count}`:'')));list.append(li);});
   t.append(list);}
  else if(live){const s=document.createElement('div');s.className='turn-steps is-live';s.innerHTML='<span class="spin"></span>';s.append(document.createTextNode(job.status==='queued'?'等待开始…':'正在准备…'));t.append(s);}
  if(reply&&!live)t.append(el('div','turn-text',reply));
  if(job.status==='waiting_input'&&typeof diagnosisChoices==='function')t.append(diagnosisChoices(job));
  if(job.message&&!live&&!reply)t.append(el('div','turn-text'+(job.cut_off?' turn-cut':''),cleanText(job.message)));
  else if(job.message&&!live&&!['accepted','answered'].includes(job.status))t.append(el('div','turn-meta'+(job.cut_off?' turn-cut':''),cleanText(job.message)));
  if(['review','no_change'].includes(job.status)&&job.sanity?.issues?.length){
   // These candidate checks identify what the next correction should address first.
   const box=el('div','turn-sanity');box.append(el('strong','','常识检查：'+(job.sanity.count||job.sanity.issues.length)+' 处问题'));
   const list=document.createElement('ul');for(const x of job.sanity.issues.slice(0,6)){const li=el('li','',x.text);li.dataset.noI18n='';list.append(li);}
   box.append(list);if(job.status==='review')box.append(el('small','','点「继续纠正」会先修这些'));t.append(box);
  }
  if(job.status==='review'){
   const card=document.createElement('div');card.className='turn-card';
   const img=document.createElement('img');img.alt='修改前的标记视角';img.src=assetURL(record.screenshot);img.loading='lazy';
   const bar=document.createElement('div');bar.className='turn-card-bar';
   const viewing=state.preview?.id===job.id;
   bar.append(el('small','',viewing?'正在预览候选版本':'候选版本已生成'));
   const sp=document.createElement('span');sp.className='chat-spacer';bar.append(sp);
   if(!viewing)bar.append(button('预览',()=>previewJob(job),'ghost'));
   // Text in the input box supplements the next refinement or correction.
   if(job.engine==='codex'||job.engine==='acp'){const more=[button('继续细化',()=>window.poohContinueJob(job,'refine').catch(e=>toast(e.message)),'ghost'),button('继续纠正',()=>window.poohContinueJob(job,'correct').catch(e=>toast(e.message)),'ghost')];
    more[0].title='在这一版上加细节，已对的布局不改；输入框里的话会一起发给它';more[1].title='对照原图或视频修正不对的地方，不额外加细节；输入框里的话会一起发给它';bar.append(...more);}
   bar.append(button('放弃',()=>jobAction(job,'reject'),'ghost'),button('采用',()=>jobAction(job,'accept'),'solid'));
   card.append(img,bar);
   for(const text of (job.sanity?.actor_environment?.headlines||[]).slice(0,3)){
    const line=el('div','turn-meta',text);line.dataset.noI18n='';card.append(line);
   }
   t.append(card);
  }
  if(job.usage&&!live&&typeof usageSummary==='function')t.append(el('div','turn-meta',usageSummary(job.usage)));
  // After an accepted static build from a video, offer to animate it (only on the latest turn).
  const latest=(state.feedback||[]).every(r=>r.created_at<=record.created_at);
  if(job.status==='accepted'&&latest&&state.project?.videos?.length&&String(record.request||'').startsWith(window.poohVideo?.STATIC_LABEL)){
   const b=button('让它动起来 · 4D',()=>window.poohVideo.animate().catch(e=>toast(e.message)),'ghost');b.classList.add('turn-next');t.append(b);}
  return t;
 }
 function pendingTurn(record){
  const t=document.createElement('div');t.className='turn-agent';
  const who=document.createElement('div');who.className='turn-who';who.innerHTML=svg('spark',13)+'<span>Pooh</span>';t.append(who);
  const stale=record.version!==state.project?.version;
  t.append(el('div','turn-text muted',stale?'这条要求是在旧版本上提的，没有运行。':'已保存，还没有运行。'));
  if(!stale){const b=button(typeof modelReady==='function'&&modelReady()?'运行':'连接模型后运行',()=>modelReady()?runFeedback(record):$('open-connection')?.click(),'ghost');t.append(b);}
  return t;
 }
 function empty(){
  const e=document.createElement('div');e.className='chat-empty';
  const scene=hasScene();
  e.innerHTML=scene
   ?`<div class="chat-empty-icon">${svg('spark',20)}</div><strong>说说你想怎么改</strong><p>可以直接描述整个场景，也可以先用工具条上的 3D 选区框住要改的地方。</p>`
   :`<div class="chat-empty-icon">${svg('spark',20)}</div><strong>先导入素材</strong><p>在左边选择视频、图片或三维文件。导入后选择做法，可以补充要求，发送后才开始。</p>`;
  return e;
 }
 let lastSig='';
 function render(){
  const sig=JSON.stringify([hasScene(),typeof modelReady==='function'&&modelReady(),state.project?.id,state.project?.version,state.project?.prior?.at,state.preview?.id,(state.feedback||[]).map(r=>r.id),(state.jobs||[]).map(j=>[j.id,j.status,j.events?.length,j.message])]);
  sync();if(sig===lastSig)return;lastSig=sig;
  const atBottom=thread.scrollHeight-thread.scrollTop-thread.clientHeight<40;
  thread.replaceChildren();
  const records=[...(state.feedback||[])].sort((a,b)=>a.created_at-b.created_at);
  if(!records.length){thread.append(empty());return;}
  for(const record of records){
   thread.append(userTurn(record));
   const jobs=(state.jobs||[]).filter(j=>j.feedback_id===record.id).sort((a,b)=>a.created_at-b.created_at);
   if(jobs.length)for(const job of jobs)thread.append(agentTurn(record,job));else thread.append(pendingTurn(record));
  }
  // Follow new steps only when the reader is already at the bottom (or the project just opened).
  if(atBottom||thread.dataset.project!==state.project?.id){thread.scrollTop=thread.scrollHeight;thread.dataset.project=state.project?.id||'';}
 }
 // Re-render whenever the workbench re-renders its own feedback list or the mark changes.
 const baseRender=renderFeedback;renderFeedback=function(){const r=baseRender.apply(this,arguments);render();return r;};
 const baseUpdate=updateMark;updateMark=function(){const r=baseUpdate.apply(this,arguments);sync();return r;};
 const baseSetUI=setProjectUI;setProjectUI=function(){const r=baseSetUI.apply(this,arguments);lastSig='';render();return r;};
 // ---------- The middle of the top bar: which project and version, what waits for a decision, whether it is saved ----------
 // Export is on the right, and additional tools are available in More.
 stages?.classList.add('flow-hidden');$('stage-tools')?.classList.add('flow-hidden');
 const status=document.createElement('div');status.id='flow-status';status.setAttribute('role','status');
 status.innerHTML='<strong id="flow-title" data-no-i18n></strong><span id="flow-version"></span><button type="button" id="flow-review" hidden></button><small id="flow-save"></small>';
 topbar?.append(status);
 $('flow-review').onclick=()=>{
  const job=(state.jobs||[]).filter(j=>j.status==='review').sort((a,b)=>b.created_at-a.created_at)[0];if(!job)return;
  const tab=document.querySelector('#director-tabs [data-tab=model]');if(tab&&tab.getAttribute('aria-selected')!=='true')tab.click();
  if(state.preview?.id!==job.id)Promise.resolve(previewJob(job)).catch(e=>toast(e.message));
  setTimeout(()=>{const c=[...document.querySelectorAll('.turn-card')].pop();c?.scrollIntoView({block:'center',behavior:'smooth'});},300);
 };
 const exportWrap=document.createElement('div');exportWrap.id='flow-export';
 exportWrap.innerHTML='<button type="button" id="flow-export-button" aria-haspopup="menu" aria-expanded="false">导出</button><div role="menu" id="flow-export-menu" hidden><button role="menuitem" data-act="glb">导出可编辑场景（GLB）</button></div>';
 document.querySelector('.studio-actions')?.prepend(exportWrap);
 const more=document.createElement('div');more.id='flow-more';
 more.innerHTML='<button type="button" id="flow-more-button" aria-haspopup="menu" aria-expanded="false">更多工具</button><div role="menu" id="flow-more-menu" hidden><button role="menuitem" data-act="metric">测距</button><button role="menuitem" data-act="layers">场景与版本</button></div>';
 document.querySelector('.viewport-panel').append(more);
 function menu(wrap,openBtn,list){
  openBtn.onclick=e=>{e.stopPropagation();const open=list.hidden;document.querySelectorAll('#flow-more-menu,#flow-export-menu').forEach(m=>m.hidden=true);list.hidden=!open;openBtn.setAttribute('aria-expanded',String(open));};
  list.addEventListener('click',()=>{list.hidden=true;openBtn.setAttribute('aria-expanded','false');});
 }
 menu(more,$('flow-more-button'),$('flow-more-menu'));menu(exportWrap,$('flow-export-button'),$('flow-export-menu'));
 document.addEventListener('pointerdown',e=>{if(!e.target.closest('#flow-more,#flow-export'))document.querySelectorAll('#flow-more-menu,#flow-export-menu').forEach(m=>m.hidden=true);});
 const film=()=>window.poohFilm;
 $('flow-more-menu').addEventListener('click',e=>{const act=e.target.closest('[data-act]')?.dataset.act;if(!act)return;
  if(act==='source')film()?.source();else if(act==='layers')film()?.layers();else film()?.tool(act);});
 $('flow-export-menu').addEventListener('click',e=>{const act=e.target.closest('[data-act]')?.dataset.act;
  if(act==='glb'){if(!hasScene())return toast('还没有可以导出的场景');$('export')?.click();}
});

 // Readiness: say plainly what is missing before the user types, not after they press send.
 const ready=document.createElement('div');ready.id='chat-ready';ready.hidden=true;$('chat-composer').prepend(ready);
 function readiness(){
  const boot=state.boot||{};let text='',act=null,label='',progress=null;
  const b=blender||{};
  if(!boot.execution_enabled){text='这个工作台以只读方式启动，只能查看和标注。';}
  else if(typeof modelReady==='function'&&!modelReady()){text='登录 ChatGPT 后就能生成和修改。';act=()=>$('open-pooh-account')?.click();label='登录 ChatGPT';}
  else if(['downloading','installing'].includes(b.state)){text=b.state==='installing'?'正在安装 Blender…':'正在准备 Blender（只在第一次使用时下载，约 250 MB）';progress=b.state==='installing'?1:b.progress||0;}
  else if(b.state==='failed'){text=b.message||'Blender 准备失败。';act=installBlender;label='重试';}
  else if(b.state==='missing'){text='还需要准备 Blender（约 250 MB，只需一次）。';act=installBlender;label='开始准备';}
  ready.hidden=!text;ready.replaceChildren();if(!text)return;
  ready.append(el('span','',text));if(act){const btn=button(label,act,'ghost');ready.append(btn);}
  if(progress!==null){const bar=document.createElement('i');bar.className='ready-bar';bar.style.setProperty('--p',Math.round(progress*100)+'%');ready.append(bar,el('small','',Math.round(progress*100)+'%'));}
 }
 // Blender is prepared by the server on first run; poll its progress until it is ready.
 let blender=null,blenderTimer=0;
 async function pollBlender(){clearTimeout(blenderTimer);try{blender=await api('/api/blender');}catch{blender=null;}readiness();
  if(blender&&['downloading','installing'].includes(blender.state))blenderTimer=setTimeout(pollBlender,1500);}
 async function installBlender(){blender=await api('/api/blender/install',{method:'POST'});readiness();pollBlender();}
 pollBlender();
 // Learn the ChatGPT login on load, so a signed-in user is ready without opening the account dialog.
 (async()=>{for(let i=0;!state.token&&i<50;i++)await new Promise(r=>setTimeout(r,100));try{window.poohSetCodexStatus?.(await api('/api/codex/connection'));}catch{}})();
 function statusState(){
  const p=state.project;status.hidden=!p;if(!p)return;
  $('flow-title').textContent=p.title||'';$('flow-version').textContent=p.history?.length?'v'+p.history.length:'';
  const waiting=(state.jobs||[]).filter(j=>j.status==='review').length,r=$('flow-review');r.hidden=!waiting;if(waiting)r.textContent=waiting+' 个结果待确认';
  // The play of the director saves itself; say when it has not yet.
  const stage=window.poohStage,shot=window.poohShotMode,unsaved=!!stage?.dirty||!!window.poohSceneTools?.dirty,save=$('flow-save');
  save.hidden=!shot?.active?.();save.textContent=unsaved?'未保存':'已保存';save.classList.toggle('flow-unsaved',unsaved);
 }
 const baseSync=sync;sync=function(){baseSync();readiness();statusState();};
 setInterval(statusState,1000);
 window.addEventListener('pooh-model-changed',()=>render());
 render();autosize();sync();
 window.poohChat={render,sync};
})();
