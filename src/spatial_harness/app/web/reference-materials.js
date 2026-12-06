/* Primary-photo controls and versioned edits to one saved material slot. */
'use strict';
(()=>{
 const tr=text=>window.poohI18n.t(text);
 const panel=el('section','reference-materials');
 panel.id='reference-materials';
 const actions=el('div','card-actions');
 const primary=el('p','small');
 const status=el('p','small muted');
 status.setAttribute('role','status');
 const enable=button('',()=>send('enable',{reference_id:$('reference-select').value}));
 const select=button('',()=>send('primary',{reference_id:$('reference-select').value}));
 const apply=button('',()=>send('apply'));
 enable.id='reference-material-enable';
 select.id='reference-material-primary';
 apply.id='reference-material-apply';
 actions.append(enable,select,apply);
 const colors=el('details','reference-material-colors'),heading=el('summary');
 const slots=el('select'),picker=el('input'),save=button('',saveColor);
 slots.id='reference-material-slot';picker.type='color';picker.id='reference-material-color';
 save.id='reference-material-save';
 const edit=el('div','card-actions');
 const slotLabel=el('label'),colorLabel=el('label');
 slotLabel.htmlFor=slots.id;colorLabel.htmlFor=picker.id;
 edit.append(colorLabel,picker,save);
 colors.append(heading,slotLabel,slots,edit);
 panel.append(primary,actions,status,colors);
 $('reference-select').after(panel);
 $('project-title').dataset.noI18n='';
 let pending=false,key=null,rows=[];

 function available(project){
  const photos=(project?.references||[]).filter(ref=>!ref.source_video);
  const uploads=photos.filter(ref=>ref.reconstruction_frame==null);
  return uploads.length||project?.videos?.length?uploads:photos;
 }
 function refresh(){
  const project=state.project,photos=available(project),settings=project?.reference_materials;
  const chosen=photos.find(ref=>ref.id===$('reference-select').value);
  const active=photos.find(ref=>ref.id===settings?.primary_id);
  panel.hidden=!photos.length;
  primary.replaceChildren();
  if(active){
   const filename=el('span','',active.name);filename.dataset.noI18n='';
   primary.append(tr('Primary reference photo')+' · ',filename);
  }
  primary.hidden=!active;
  const enabled=settings?.enabled===true;
  const blocked=pending||!!state.preview||state.jobs.some(job=>['running','queued'].includes(job.status));
  enable.textContent=tr('Match reference colors');
  enable.hidden=enabled;enable.disabled=!chosen||blocked;
  select.textContent=tr('Use as primary reference');
  select.hidden=!enabled;select.disabled=!chosen||chosen===active||blocked;
  apply.textContent=tr('Apply to current scene');
  apply.hidden=!enabled||!state.boot?.execution_enabled||!project?.model;apply.disabled=!active||blocked;
  status.textContent=pending?tr('Preparing reference materials'):
   enabled?tr('The primary photo guides new materials. Saved colors stay locked.'):'';
  status.hidden=!status.textContent;
  heading.textContent=tr('Reference materials');slotLabel.textContent=tr('Object or part');
  colorLabel.textContent=tr('Base color');save.textContent=tr('Save color');
  const next=enabled&&project.model?`${project.id}:${project.version}`:null;
  if(next!==key){
   rows=[];key=next;loaded=null;fill();
   if(key&&colors.open)load(key,project.id).catch(error=>toast(tr(error.message)));
  }
  colors.hidden=!next||!state.boot?.execution_enabled;
  slots.disabled=picker.disabled=save.disabled=blocked||!rows.length;
 }
 function fill(){
  const current=slots.value;
  const counts=new Map();
  for(const row of rows)counts.set(row.object_id,(counts.get(row.object_id)||0)+1);
  slots.replaceChildren(...rows.map(row=>{
   const value=`${row.object_id}:${row.slot}`;
   const option=new Option(row.object,value);option.dataset.user='';
   if(row.slot||counts.get(row.object_id)>1)
    option.textContent+=` · ${tr('Material slot')} ${row.slot+1}`;
   option.selected=value===current;
   return option;
  }));
  if(!slots.value&&rows.length)slots.selectedIndex=0;
  slots.onchange();
 }
 function selected(){return rows.find(row=>`${row.object_id}:${row.slot}`===slots.value);}
 slots.onchange=()=>{
  const row=selected();
  if(row)picker.value='#'+row.base_color_srgb.map(v=>Math.round(255*Math.min(1,Math.max(0,v))).toString(16).padStart(2,'0')).join('');
 };
 let loaded=null;
 async function load(request,project){
  if(loaded===request)return;
  loaded=request;
  try{
   const result=await api(`/api/projects/${project}/reference-materials`);
   if(key===request){rows=result.materials;fill();refresh();}
  }catch(error){if(loaded===request)loaded=null;throw error;}
 }
 colors.ontoggle=()=>{if(colors.open&&key)load(key,state.project.id).catch(error=>toast(tr(error.message)));};
 async function saveColor(){
  const row=selected();
  if(row)await send('override',{object_id:row.object_id,slot:row.slot,color:picker.value});
 }
 async function send(action,fields={}){
  if(pending||!state.project||state.preview)return;
  const {id,version}=state.project;
  const write=()=>api(`/api/projects/${id}/reference-materials`,{method:'POST',body:JSON.stringify({action,version,...fields})});
  pending=true;refresh();
  try{
   if(action==='apply'||action==='override'){
    await changeProjectVersion(write);
    if(state.project?.id===id){
     toast(tr(action==='apply'?'Reference colors applied':'Object color edited'));
    }
   }else{
    const project=await write();
    if(state.project?.id===id&&state.project.version===version){
     state.project.reference_materials=project.reference_materials;
     window.poohModelDetail?.refresh();
    }
   }
  }catch(error){toast(tr(error.message));}
  finally{pending=false;refresh();}
 }
 window.addEventListener('pooh-language',()=>{if(state.project){refresh();fill();renderVersions();}});
 window.poohReferenceMaterials={refresh};
 refresh();
})();
