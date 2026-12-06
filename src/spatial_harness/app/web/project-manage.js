/* Project housekeeping in the drawer, like the chat lists in Claude or Codex: each row has a ···
   menu to rename, pin, archive or delete; archived projects sit in a collapsible section and can be
   restored. Delete is permanent and always asks first. */
'use strict';
(()=>{
 const list=$('project-list');if(!list||window.poohProjects)return;
 const menu=document.createElement('div');menu.id='project-menu';menu.setAttribute('role','menu');menu.hidden=true;document.body.append(menu);
 const dialog=document.createElement('dialog');dialog.id='project-delete-dialog';
 dialog.innerHTML='<h2>永久删除项目？</h2><p id="project-delete-text"></p><div class="pd-actions"><button type="button" id="project-delete-cancel">取消</button><button type="button" id="project-delete-confirm" class="danger">删除</button></div>';
 document.body.append(dialog);
 const archived=document.createElement('details');archived.id='project-archived';archived.innerHTML='<summary>已归档</summary><div id="project-archived-list"></div>';
 list.after(archived);
 let target=null;

 async function manage(id,action,extra={}){return api(`/api/projects/${id}/manage`,{method:'POST',body:JSON.stringify({action,...extra})});}
 // After the open project disappears from the list, move to another one (or a fresh blank project).
 async function leaveIfCurrent(id){
  await refreshBootstrap();
  if(state.project?.id!==id){renderProjectList();return;}
  const next=state.boot.projects[0];
  if(next)await openProject(next.id);else $('new-project').click();
 }
 function closeMenu(){menu.hidden=true;target=null;}
 function item(label,fn,cls=''){const b=document.createElement('button');b.type='button';b.setAttribute('role','menuitem');b.className=cls;b.textContent=label;b.onclick=async()=>{const t=target;closeMenu();try{await fn(t);}catch(e){toast(e.message);}};return b;}
 function openMenu(row,anchor){
  target={id:row.dataset.id,title:row.title,pinned:!!row.dataset.pinned,row};
  menu.replaceChildren(
   item('重命名',t=>rename(t)),
   item(target.pinned?'取消置顶':'置顶',async t=>{await manage(t.id,t.pinned?'unpin':'pin');await refreshBootstrap();renderProjectList();}),
   item('归档',async t=>{await manage(t.id,'archive');toast('已归档，可在「已归档」里恢复');await leaveIfCurrent(t.id);loadArchived();}),
   Object.assign(document.createElement('hr'),{}),
   item('删除…',t=>confirmDelete(t),'danger'));
  const r=anchor.getBoundingClientRect();menu.hidden=false;
  menu.style.left=Math.min(r.left,innerWidth-menu.offsetWidth-8)+'px';menu.style.top=(r.bottom+4)+'px';
 }
 function rename(t){
  const input=document.createElement('input');input.className='project-rename';input.value=t.title;input.maxLength=120;
  t.row.replaceWith(input);input.focus();input.select();
  let done=false;
  const finish=async save=>{if(done)return;done=true;const title=input.value.trim();
   if(save&&title&&title!==t.title){try{await manage(t.id,'rename',{title});if(state.project?.id===t.id){state.project.title=title;setProjectUI();}}catch(e){toast(e.message);}}
   await refreshBootstrap();renderProjectList();};
  input.onkeydown=e=>{if(e.key==='Enter'){e.preventDefault();finish(true);}else if(e.key==='Escape'){e.preventDefault();finish(false);}};
  input.onblur=()=>finish(true);
 }
 function confirmDelete(t){
  $('project-delete-text').textContent=`「${t.title}」的素材、对话和所有版本都会从这台电脑上删除，无法恢复。只想先收起来的话，可以用「归档」。`;
  $('project-delete-confirm').onclick=async()=>{dialog.close();try{await api(`/api/projects/${t.id}`,{method:'DELETE'});toast('项目已删除');await leaveIfCurrent(t.id);loadArchived();}catch(e){toast(e.message);}};
  dialog.showModal();
 }
 $('project-delete-cancel').onclick=()=>dialog.close();

 async function loadArchived(){
  const box=$('project-archived-list');
  let projects=[];try{projects=(await api('/api/projects/archived')).projects||[];}catch{}
  archived.hidden=!projects.length;archived.querySelector('summary').textContent=`已归档 · ${projects.length}`;
  box.replaceChildren();
  for(const p of projects){
   const row=document.createElement('div');row.className='project-archived-row';
   const name=document.createElement('span');name.textContent=p.title;name.title=p.title;
   const restore=button('恢复',async()=>{await manage(p.id,'unarchive');await refreshBootstrap();renderProjectList();loadArchived();toast('已恢复');},'ghost');
   const del=button('删除',()=>confirmDelete({id:p.id,title:p.title}),'ghost danger');
   row.append(name,restore,del);box.append(row);
  }
 }
 // Each project row gets a ··· button next to it (rows are buttons, so they are wrapped, not nested).
 function decorate(){
  for(const row of list.querySelectorAll('.project-item[data-id]')){
   if(row.parentElement.classList.contains('project-row'))continue;
   const wrap=document.createElement('div');wrap.className='project-row';row.before(wrap);wrap.append(row);
   const more=document.createElement('button');more.type='button';more.className='project-more';more.setAttribute('aria-label','更多操作：'+row.title);more.textContent='···';
   more.onclick=e=>{e.stopPropagation();if(!menu.hidden&&target?.id===row.dataset.id)return closeMenu();openMenu(row,more);};
   wrap.append(more);
   if(row.dataset.pinned){const pin=document.createElement('i');pin.className='project-pin';pin.title='已置顶';row.prepend(pin);}
  }
 }
 const baseRender=renderProjectList;renderProjectList=function(){const r=baseRender.apply(this,arguments);decorate();return r;};
 document.addEventListener('pointerdown',e=>{if(!menu.hidden&&!menu.contains(e.target)&&!e.target.closest('.project-more'))closeMenu();});
 document.addEventListener('keydown',e=>{if(e.key==='Escape'&&!menu.hidden)closeMenu();});
 decorate();loadArchived();
 window.poohProjects={refresh:()=>{decorate();loadArchived();}};
})();
