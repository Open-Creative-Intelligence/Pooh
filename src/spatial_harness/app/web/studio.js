/* Pooh Studio: a single scene with contextual tools. No model calls on navigation. */
'use strict';
(()=>{
 const body=document.body;
 const top=document.querySelector('.top-actions');
 let freeView=null;
 const controls=document.createElement('div');controls.className='studio-actions';
 controls.innerHTML='<button id="studio-source" aria-pressed="false">原图对照</button><button id="studio-layers" aria-pressed="false">场景</button><button id="studio-edit" aria-pressed="false">编辑</button><details id="studio-file"><summary>文件 <span>⌄</span></summary><div class="studio-file-menu"></div></details>';
 top.after(controls);
 const menu=controls.querySelector('.studio-file-menu');
 // Retain import/export and review capabilities, without crowding the workspace.
 for(const id of ['image-create','video-create','import-direct','export']){const e=document.getElementById(id);if(e)menu.append(e);}
 document.getElementById('image-create').textContent='导入图片';document.getElementById('video-create').textContent='导入视频';
  const recordings=document.querySelector('.screen-recording-controls');if(recordings)menu.append(recordings);
 const original=document.getElementById('reference-toggle');original.textContent='管理参考素材';menu.append(original);
 const editPanel=document.querySelector('.right-panel');
 const progress=document.querySelector('[aria-label="Agent 执行进度"]');if(progress){progress.classList.add('studio-progress');editPanel.append(progress);}
 const heading=document.createElement('div');heading.className='studio-panel-heading';heading.innerHTML='<div><small>MAKE IT YOURS</small><h2>完善这个空间</h2></div><button aria-label="关闭编辑面板">×</button>';editPanel.prepend(heading);
 function edit(open){body.classList.toggle('edit-open',open);document.getElementById('studio-edit').setAttribute('aria-pressed',String(open));if(open)document.getElementById('instruction').focus();}
 const movePanel=document.getElementById('move-panel');editPanel.append(movePanel);
 heading.querySelector('button').onclick=()=>edit(false);
 document.getElementById('studio-edit').onclick=()=>edit(!body.classList.contains('edit-open'));
 document.getElementById('studio-source').onclick=()=>{if(!body.classList.contains('source-open'))window.poohSourceCameras?.exit();const open=body.classList.toggle('source-open');document.getElementById('studio-source').setAttribute('aria-pressed',String(open));if(open){freeView={target:target.clone(),yaw,pitch,distance};window.spatialSceneAnimation?.setFollow(true);}else{window.spatialSceneAnimation?.releaseCamera();if(freeView){target.copy(freeView.target);yaw=freeView.yaw;pitch=freeView.pitch;distance=freeView.distance;}draw();}draw();if(open&&!document.getElementById('source-video-comparison')?.querySelector('video[src],img[src]')&&!state.project?.synced_source_video&&!state.project?.videos?.length&&!state.project?.references?.length)toast('当前项目暂无原图或视频，可从文件中导入');};
 document.getElementById('studio-layers').onclick=()=>{const open=body.classList.toggle('show-assets');document.getElementById('studio-layers').setAttribute('aria-pressed',String(open));};
 const layerHeading=document.createElement('div');layerHeading.className='studio-panel-heading';layerHeading.innerHTML='<h2>场景与版本</h2><button aria-label="关闭场景面板">×</button>';document.querySelector('.left-panel').prepend(layerHeading);layerHeading.querySelector('button').onclick=()=>{body.classList.remove('show-assets');document.getElementById('studio-layers').setAttribute('aria-pressed','false');};
 const toolbar=document.querySelector('.toolbar');
 const fly=document.createElement('button');fly.className='tool';fly.dataset.mode='fly';fly.textContent='漫游';fly.title='拖动环视 · WASD 前后左右 · Q/E 升降 · Shift 加速';fly.onclick=()=>setMode('fly');toolbar.querySelector('[data-mode="orbit"]').after(fly);
 toolbar.querySelector('[data-mode="orbit"]').innerHTML='<span>◉</span> 环绕';

 // Selecting something reveals the existing contextual composer, not a second edit pipeline.
 for(const mode of ['pick','rect','lasso','move'])toolbar.querySelector(`[data-mode="${mode}"]`)?.addEventListener('click',()=>edit(true));
 const hint=document.createElement('div');hint.className='studio-navigation-hint';hint.textContent='拖动环绕 · 右键平移 · 双击靠近 · WASD 漫游';document.querySelector('.viewport-panel').append(hint);
 const timeline=document.querySelector('.scene-animation');
 if(timeline){const details=document.createElement('details');details.className='studio-timeline-options';details.innerHTML='<summary>视角与证据</summary><div></div>';const content=details.querySelector('div');for(const e of [...timeline.children].slice(3))content.append(e);timeline.append(details);
  // A top-layer popover escapes the viewport stacking context and floating dock.
  if(content.showPopover){
   content.setAttribute('popover','auto');content.classList.add('studio-timeline-popover');
   const place=()=>{if(!details.open)return;const r=details.querySelector('summary').getBoundingClientRect(),h=content.getBoundingClientRect().height;content.style.left=Math.max(8,Math.min(innerWidth-286,r.right-270))+'px';content.style.top=(r.bottom+h+8<innerHeight?r.bottom+6:Math.max(8,r.top-h-6))+'px';};
   details.addEventListener('toggle',()=>{if(details.open){if(!content.matches(':popover-open'))content.showPopover();place();}else if(content.matches(':popover-open'))content.hidePopover();});
   content.addEventListener('toggle',e=>{if(e.newState==='closed')details.open=false;});
   window.addEventListener('resize',place);window.addEventListener('scroll',place,true);
  }
 }
 document.querySelector('.project-sidebar-footer').textContent='本地工作空间 · 素材与版本保留';
 document.querySelector('.brand').setAttribute('aria-label','Pooh 工作空间');
 document.getElementById('instruction').placeholder='选中物体或框选区域，描述你想改变的地方…';
 document.addEventListener('keydown',e=>{if(e.key==='Escape'&&!document.querySelector('dialog[open]')){edit(false);body.classList.remove('show-assets');document.getElementById('studio-layers').setAttribute('aria-pressed','false');document.getElementById('studio-file').open=false;}});
 document.addEventListener('pointerdown',e=>{const file=document.getElementById('studio-file');if(file.open&&!file.contains(e.target))file.open=false;});
 window.poohStudio={edit};
})();
