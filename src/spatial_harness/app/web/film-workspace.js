/* Pooh film workspace. Navigation never writes a shot; authoring remains version-bound. */
'use strict';
(()=>{
 const tools=window.poohSceneTools,body=document.body;
 if(!tools||window.poohFilm)return;
 body.classList.add('film');
 const dock=document.createElement('section');dock.id='film-dock';dock.setAttribute('aria-label','片场创作');
 dock.innerHTML=`<div class="film-context"><span id="film-stage-label" role="button" tabindex="0" title="拖动移动 · 方向键微调 · 双击归位" aria-label="移动创作面板，使用方向键调整位置">搭建你的片场</span><div id="film-actions"></div><div class="film-window-controls"><button id="film-dock-reset" type="button" title="恢复底部居中位置" aria-label="面板归位">归位</button><button id="film-dock-toggle" type="button" aria-expanded="true" aria-controls="film-compose film-meta film-stages" title="收起面板">收起 ▾</button></div></div><div id="film-compose"></div><div class="film-meta" id="film-meta"></div><nav id="film-stages" aria-label="创作阶段"><button data-stage="scene" aria-pressed="true"><span>01</span> 场景</button><button data-stage="block" aria-pressed="false"><span>02</span> 调度</button><button data-stage="shot" aria-pressed="false"><span>03</span> 镜头</button><button data-stage="output" aria-pressed="false"><span>04</span> 出片</button></nav>`;
 body.append(dock);
 const dockHeader=dock.querySelector('.film-context'),dockToggle=dock.querySelector('#film-dock-toggle');
 const layoutKey='pooh-film-dock-layout-v1';
 let dockPosition=null,dockDrag=null;
 function saveDock(){try{localStorage.setItem(layoutKey,JSON.stringify({position:dockPosition,collapsed:dock.classList.contains('is-collapsed')}));}catch{}}
 function placeDock(left,top){
  dock.classList.add('is-positioned');
  const r=dock.getBoundingClientRect(),gap=8;
  dockPosition={left:Math.max(gap,Math.min(left,innerWidth-r.width-gap)),top:Math.max(gap,Math.min(top,innerHeight-r.height-gap))};
  Object.assign(dock.style,{left:dockPosition.left+'px',top:dockPosition.top+'px',bottom:'auto',transform:'none'});
 }
 function clampDock(){if(dockPosition)placeDock(dockPosition.left,dockPosition.top);}
 function collapseDock(collapsed){
  dock.classList.toggle('is-collapsed',collapsed);
  dockToggle.setAttribute('aria-expanded',String(!collapsed));dockToggle.textContent=collapsed?'展开 ▴':'收起 ▾';dockToggle.title=collapsed?'展开面板':'收起面板';
  for(const id of ['film-compose','film-meta','film-stages','film-actions'])dock.querySelector('#'+id).hidden=collapsed;
  clampDock();saveDock();
 }
 function resetDock(){dockPosition=null;dock.classList.remove('is-positioned');for(const key of ['left','top','bottom','transform'])dock.style[key]='';saveDock();}
 try{const saved=JSON.parse(localStorage.getItem(layoutKey)||'null');
  if(saved?.position&&Number.isFinite(saved.position.left)&&Number.isFinite(saved.position.top))dockPosition=saved.position;
  collapseDock(saved ? saved.collapsed===true : matchMedia('(max-width: 1049px)').matches);
 }catch{}
 dockToggle.onclick=()=>collapseDock(!dock.classList.contains('is-collapsed'));
 dock.querySelector('#film-dock-reset').title='恢复默认面板位置';
 dock.querySelector('#film-dock-reset').onclick=resetDock;
 dockHeader.addEventListener('pointerdown',e=>{
  if(e.button!==0||e.target.closest('button,input,select,a'))return;
  const r=dock.getBoundingClientRect();dockDrag={id:e.pointerId,x:e.clientX,y:e.clientY,left:r.left,top:r.top};
  dockHeader.setPointerCapture(e.pointerId);dock.classList.add('is-dragging');e.preventDefault();e.stopPropagation();
 });
 dockHeader.addEventListener('pointermove',e=>{
  if(!dockDrag||dockDrag.id!==e.pointerId)return;
  placeDock(dockDrag.left+e.clientX-dockDrag.x,dockDrag.top+e.clientY-dockDrag.y);e.stopPropagation();
 });
 function finishDrag(e){if(!dockDrag||dockDrag.id!==e.pointerId)return;dockDrag=null;dock.classList.remove('is-dragging');if(dockHeader.hasPointerCapture(e.pointerId))dockHeader.releasePointerCapture(e.pointerId);saveDock();}
 for(const name of ['pointerup','pointercancel','lostpointercapture'])dockHeader.addEventListener(name,finishDrag);
 dock.querySelector('#film-stage-label').ondblclick=resetDock;
 dock.querySelector('#film-stage-label').onkeydown=e=>{
  const shifts={ArrowLeft:[-1,0],ArrowRight:[1,0],ArrowUp:[0,-1],ArrowDown:[0,1]};
  if(shifts[e.key]){e.preventDefault();e.stopPropagation();const r=dock.getBoundingClientRect(),d=e.shiftKey?30:10;placeDock(r.left+shifts[e.key][0]*d,r.top+shifts[e.key][1]*d);saveDock();}
  else if(e.key==='Enter'||e.key===' '){e.preventDefault();e.stopPropagation();collapseDock(!dock.classList.contains('is-collapsed'));}
 };
 const dockSize=new ResizeObserver(()=>{clampDock();body.style.setProperty('--film-dock-height',Math.ceil(dock.getBoundingClientRect().height)+'px');});dockSize.observe(dock);
 window.addEventListener('resize',clampDock);
 dock.querySelector('#film-compose').append($('feedback-form'));
 // Generation options are rarely changed, so they sit behind one folded section.
 const advanced=document.createElement('details');advanced.id='film-advanced';advanced.innerHTML='<summary>高级设置</summary><div id="film-advanced-body"></div>';dock.querySelector('#film-compose').append(advanced);

 dock.querySelector('.film-meta').append(document.querySelector('.model-settings'),$('connection-status'));
 const history=document.createElement('button');history.id='film-history';history.textContent='执行记录';history.onclick=()=>{toolsClose();window.poohStudio.edit(true);if($('conversation').hidden)$('toggle-history').click();};dock.querySelector('.film-meta').append(history);
 $('studio-edit').textContent='执行记录';
 $('collapse-projects').click();
 const output=document.createElement('aside');output.id='film-output';output.hidden=true;
 output.innerHTML=`<header><div><small>MAKE A FILM</small><h2>从片场到画面</h2></div><button id="film-output-close" aria-label="收起出片面板">×</button></header><p>查看已有结果，或导出当前白模与原视频对照。</p><div id="film-downloads"></div><div class="film-output-actions"><button id="film-export-scene">导出可编辑场景（GLB）</button><button id="film-export-assets">资产库</button><button id="film-export-path">镜头与预演视频</button><button id="film-results">生成结果</button></div><small>白模预演与 AI 生成视频分开保留。进入此页不会调用模型。</small>`;
 body.append(output);
 const downloads=document.querySelector('.screen-recording-controls');if(downloads)output.querySelector('#film-downloads').append(downloads);
 let stage='scene';
 function toolsClose(){$('tools-close').click();}
 function showTools(name){window.poohStudio.edit(false);tools.page(name);}
 function openSource(){if(!body.classList.contains('source-open'))$('studio-source').click();}
 function openLayers(){if(!body.classList.contains('show-assets'))$('studio-layers').click();}
 // Only one floating panel at a time: opening one closes whichever was open before.
 const floating=[
  {open:()=>!$('scene-tools').hidden,close:()=>$('tools-close').click()},
  {open:()=>!output.hidden,close:()=>{output.hidden=true;}},
  {open:()=>body.classList.contains('source-open'),close:()=>$('studio-source').click()},
  {open:()=>body.classList.contains('show-assets'),close:()=>$('studio-layers').click()},
 ];
 let openSet=new Set(),closing=false;
 function exclusive(){
  if(closing)return;
  const now=new Set(floating.filter(p=>p.open()));
  const fresh=[...now].filter(p=>!openSet.has(p));
  if(fresh.length){closing=true;try{for(const p of now)if(p!==fresh.at(-1))p.close();}finally{closing=false;}}
  openSet=new Set(floating.filter(p=>p.open()));
 }
 new MutationObserver(exclusive).observe(body,{subtree:true,attributes:true,attributeFilter:['hidden','class']});
 function setStage(next){
  stage=next;body.dataset.filmStage=stage;window.poohStudio.edit(false);toolsClose();
  output.hidden=stage!=='output';
  if(stage!=='scene'&&body.classList.contains('show-assets'))$('studio-layers').click();
  // The stage tabs may live outside the dock (the chat layout moves them to the top bar).
  for(const b of document.querySelectorAll('#film-stages [data-stage]'))b.setAttribute('aria-pressed',String(b.dataset.stage===stage));
  $('film-actions')?.replaceChildren();
  $('film-stage-label').textContent={scene:'搭建你的片场',block:'安排动作与空间关系',shot:'决定观众看到什么',output:'把你的片场带到画面里'}[stage];
  $('instruction').placeholder={scene:'描述场景，或选中一个物体来修改…',block:'选中对象，描述走位、朝向和发生的时间…',shot:'描述希望如何取景，或保存当前视角…',output:'还需调整白模？选中对象并描述修改…'}[stage];
  // The bottom toolbar, More tools and Export provide the actions. The stages set the context.
  draw();
 }
 for(const b of dock.querySelectorAll('[data-stage]'))b.onclick=()=>setStage(b.dataset.stage);
 $('film-output-close').onclick=()=>{output.hidden=true;};
 $('film-export-scene').onclick=()=>$('export').click();
 $('film-export-assets').onclick=()=>{output.hidden=true;window.poohAssetLibrary?.open();};
 $('film-export-path').onclick=()=>{output.hidden=true;window.poohShotMode?.enter();};
 $('film-results').onclick=()=>{if(!(state.project?.h3_generation||state.project?.h3_generation_variants?.length))return toast('当前项目还没有生成视频');window.spatialGeneratedResults?.open();};
 function render(){
  window.poohModelDetail?.refresh();window.poohSourcePick?.refresh();
 }
 document.addEventListener('keydown',e=>{if(e.key==='Escape')output.hidden=true;});
 window.addEventListener('pagehide',()=>{dockSize.disconnect();window.removeEventListener('resize',clampDock);});
 window.poohFilm={setStage,render,tool:showTools,source:openSource,layers:openLayers,instructions(){
  const context={stage,project_id:state.project?.id,version:state.project?.version,clip_time_seconds:window.spatialSceneAnimation?.state()?.clip_time_seconds??null};
  return '\n片场交互上下文：'+JSON.stringify(context)+'。主画布是浏览视角，不应把漫游操作当作修改拍摄机位。以用户选定对象、原图区域及文字要求为准；调度编辑保持连续对象和稳定尺寸；镜头编辑默认保留场景几何；出片页的这条反馈仍是白模编辑，不代表用户提交了视频生成。';
 },get stage(){return stage;}};
 setStage('scene');
})();
