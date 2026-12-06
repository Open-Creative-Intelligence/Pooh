/* Layout mode lets the user move, rotate and scale objects in a static scene by hand.
   It is the bottom-toolbar entry for the layout drafts of asset-mover.js (drag on the ground, Shift for
   height, G/R/S, ⌘Z), which an earlier pass had hidden. What this file adds:
   - Whole objects: a model exported without asset tags is a tree of plain groups, so a click used to pick one
     part (the scooter's axle). In this mode every top-level group of the model counts as one object; clicking
     the selected object again picks the part under the pointer. The tags are added only while picking needs
     them and removed afterwards, so other tools still see the model as before.
   - Apply to scene bakes the visible scene into a reviewable Blender candidate (scene-tools.js). It needs an
     execution-enabled workbench. Apply with Codex asks the coding agent to apply the draft in Blender.
   - Camera markers and shot keys are hidden while arranging so a click always lands on the scene.
   Drafts stay in this browser (asset-mover.js), as before, until they are applied. */
'use strict';
(()=>{
 if(window.poohLayout||!window.spatialMover)return;
 const $=id=>document.getElementById(id),body=document.body,panel=$('move-panel');
 let on=false,tagged=[],lastRoot=null,loadedFor=null;

 const button=document.createElement('button');button.type='button';button.id='toolbar-layout';button.className='tool tb-text';
 button.title='布置 · 移动、旋转、缩放场景里的物体';button.setAttribute('aria-pressed','false');
 button.innerHTML='<svg viewBox="0 0 16 16" width="15" height="15" aria-hidden="true"><path d="M8 1.8v12.4M1.8 8h12.4M8 1.8 6.3 3.5M8 1.8l1.7 1.7M8 14.2l-1.7-1.7M8 14.2l1.7-1.7M1.8 8l1.7-1.7M1.8 8l1.7 1.7M14.2 8l-1.7-1.7M14.2 8l-1.7 1.7" fill="none" stroke="currentColor" stroke-width="1.3" stroke-linecap="round"/></svg><span class="tb-label">布置</span>';
 button.onclick=()=>on?exit():enter();

 // Panel wording for this mode (the controls stay those of asset-mover.js).
 const hint=document.createElement('p');hint.id='layout-hint';
 hint.innerHTML='点物体选中整体，再点一次选里面的零件。拖动沿地面移动，按住 <kbd>Shift</kbd> 改高度。<kbd>G</kbd> 移动 · <kbd>R</kbd> 旋转 · <kbd>S</kbd> 缩放 · <kbd>⌘Z</kbd> 撤销';
 const apply=document.createElement('button');apply.type='button';apply.id='layout-apply';apply.textContent='应用到场景';
 apply.title='把现在的摆放导出成一个 Blender 候选版本，预览后再决定是否接受；不调用 AI 模型';
 const note=document.createElement('small');note.id='layout-note';
 function dress(){
  if(!panel)return;
  if(!panel.contains(hint))panel.querySelector('.move-heading')?.after(hint);
  if(!panel.contains(apply))$('move-commit')?.before(apply);
  const commit=$('move-commit');if(commit)commit.textContent='交给 Codex 应用';
  if(!panel.contains(note))panel.append(note);
  const allowed=!!state.boot?.execution_enabled;apply.disabled=!allowed||!window.spatialMover.hasDraft();
  note.textContent=allowed?'摆放先存在这个浏览器里。点「应用到场景」生成一个可预览的新版本；交给 Codex 会在 Blender 源文件里改，并用模型额度。':'只读工作台：可以摆放和保存草稿（在这个浏览器里），但不能应用到场景。';
 }
 apply.onclick=()=>{if(!window.poohSceneTools?.bake)return toast('这个工作台没有场景导出功能');window.poohSceneTools.bake();};

 // ---- whole objects
 const rootOf=mesh=>{let n=mesh;while(n&&n.parent&&n.parent!==model)n=n.parent;return n&&n.parent===model?n:null;};
 function tag(){
  untag();if(!model)return;
  const meshes=[];model.traverse(o=>{if(o.isMesh)meshes.push(o);});
  if(meshes.some(m=>assetRoot(m)))return;                                  // the model already names its objects
  model.children.forEach((group,i)=>{
   if(group.isMesh)return;let count=0;group.traverse(o=>{if(o.isMesh)count++;});if(!count)return;
   const saved={asset_id:group.userData.asset_id,asset_label:group.userData.asset_label,spatial_id:group.userData.spatial_id,display_name:group.userData.display_name};
   group.userData.asset_id='layout-'+i;group.userData.asset_label=(group.name||('物体 '+(i+1))).replace(/_+/g,' ').trim();
   group.userData.spatial_id='asset:layout-'+i+':'+(group.name||i);group.userData.display_name=group.userData.asset_label;
   tagged.push([group,saved]);
  });
 }
 function untag(){for(const [group,saved] of tagged)for(const k of Object.keys(saved)){if(saved[k]===undefined)delete group.userData[k];else group.userData[k]=saved[k];}tagged=[];}
 // asset-mover.js asks which object a click picks: the whole object, or the part when it is already selected.
 function pick(hitMesh){
  if(!on)return null;const root=assetRoot(hitMesh)||rootOf(hitMesh);if(!root)return null;
  const current=state.mark?.objects?.[0]?.id;
  if(root===lastRoot&&current===root.userData.spatial_id&&hitMesh!==root){lastRoot=null;return hitMesh;}
  lastRoot=root;return root;
 }
 // Saved moves of whole objects are re-applied with the tags in place, then the tags come off again.
 function reapply(){if(!model)return;tag();window.spatialMover.loadedScene();if(!on)untag();}

 // ---- lifecycle
 function enter(){
  if(on)return;if(!state.project||!model)return toast('先打开一个有模型的项目');if(state.preview)return toast('请先接受或返回当前修改预览');
  window.poohShotMode?.exit?.();window.poohCompare?.set?.(false);window.poohSourceCameras?.exit?.();window.spatialSceneAnimation?.pause?.();
  for(const id of ['scene-tools','camera-panel','sketch-path-panel'])if($(id))$(id).hidden=true;
  on=true;body.classList.add('layout-mode');button.classList.add('active');button.setAttribute('aria-pressed','true');
  tag();window.spatialMover.loadedScene();lastRoot=null;setMode('move');dress();window.spatialMover.sync();draw();
 }
 function exit(){
  if(!on)return;on=false;body.classList.remove('layout-mode');button.classList.remove('active');button.setAttribute('aria-pressed','false');
  if(state.mode==='move')setMode('orbit');untag();window.spatialMover.sync();draw();
 }
 function place(){const tb=document.querySelector('.toolbar');if(tb&&button.parentNode!==tb){tb.append(button);window.poohToolbar?.sync();}}  // pooh-toolbar.js orders the tools
 setInterval(()=>{
  place();
  const key=(state.project?.id||'')+':'+(state.project?.version||'')+':'+(model?.uuid||'');
  if(key!==loadedFor){loadedFor=key;if(on&&(!model||state.preview))exit();else reapply();}
  if(on&&state.mode!=='move')exit();                 // Another tool, such as Orbit or Paint, took over.
  if(on)dress();
 },300);

 // Move objects in More tools or the film workspace also opens this mode.
 $('flow-more-menu')?.addEventListener('click',e=>{const item=e.target.closest('[data-act="build"]');if(!item)return;e.stopImmediatePropagation();
  $('flow-more-menu').hidden=true;$('flow-more-button')?.setAttribute('aria-expanded','false');enter();},true);
 const tools=window.poohSceneTools;
 if(tools){const basePage=tools.page;tools.page=function(name){if(name==='build'){enter();return;}return basePage.apply(this,arguments);};}
 window.poohLayout={enter,exit,active:()=>on,pick,tagged:()=>tagged.map(([g])=>g.userData.display_name)};
})();
