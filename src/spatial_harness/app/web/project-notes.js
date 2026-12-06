'use strict';
(()=>{
 const dialog=$('project-notes-dialog'), field=$('project-notes-content');
 const save=$('project-notes-save'), status=$('project-notes-status');
 let session, savedAt;
 const url=pid=>'/api/projects/'+pid+'/notes';
 const current=s=>session===s && dialog.open && state.project?.id===s.pid;
 function showTime(){
  status.textContent=savedAt==null?'尚未保存项目说明':'上次保存：'+window.poohI18n.dateTime(savedAt);
 }
 async function open(pid){
  const s=session={pid};
  field.value='';field.disabled=true;save.disabled=true;status.textContent='';
  if(!dialog.open)dialog.showModal();
  try{
   const notes=await api(url(pid));
   if(!current(s))return;
   field.value=notes.content;savedAt=notes.updated_at;showTime();
   field.disabled=false;save.disabled=false;field.focus();
  }catch(error){if(current(s))status.textContent=error.message;}
 }
 save.onclick=async()=>{
  const s=session;
  if(!s||!current(s)||save.disabled)return;
  if(Array.from(field.value).length>8000){status.textContent='项目说明须为不超过 8000 字的文本';return;}
  field.disabled=true;save.disabled=true;
  try{
   const notes=await api(url(s.pid),{method:'PUT',body:JSON.stringify({content:field.value})});
   if(current(s)){savedAt=notes.updated_at;showTime();}
  }catch(error){if(current(s))status.textContent=error.message;}
  finally{if(current(s)){field.disabled=false;save.disabled=false;}}
 };
 $('project-notes-close').onclick=()=>dialog.close();
 window.addEventListener('pooh-language',()=>{if(dialog.open&&!field.disabled)showTime();});
 window.poohProjectNotes={open};
})();
