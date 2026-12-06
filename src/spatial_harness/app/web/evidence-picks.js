/* Small per-feedback evidence collection, separate from scene geometry. */
(()=>{
 const drafts=new Map();let displayedKey=null;
 const copy=x=>JSON.parse(JSON.stringify(x));
 function add(list,item){
  if(list.length>=8)throw Error('每次最多加入 8 个参考区域');
  const b=item.bbox;if(!Array.isArray(b)||b.length!==4||!b.every(x=>Number.isFinite(x)&&x>=0&&x<=1)||b[0]>=b[2]||b[1]>=b[3])throw Error('请先框选一个有效区域');
  return [...list,copy(item)];
 }
 globalThis.SpatialEvidencePicks={add};
 if(typeof document==='undefined')return;
 const key=()=>state.project?state.project.id+':'+state.project.version:null;
 const current=()=>drafts.get(key())||[];
 function render(){
  if(displayedKey!==key()){displayedKey=key();$('evidence-target').value='';$('evidence-note').value='';}
  const list=$('evidence-picks');list.replaceChildren();
  current().forEach((item,index)=>{
   const ref=(state.project.references||[]).find(r=>r.id===item.reference_id);
   const row=el('div','evidence-pick');
   const at=ref?.source_video?.time_seconds;
   row.append(el('span','small',(item.target||'选定区域')+' · '+(ref?.name||'参考图')+(Number.isFinite(at)?` · ${at.toFixed(2)} 秒`:'')+(item.placement?' → '+(item.placement.object?.name||'空白区域 · 深度待确定'):'')+(item.note?' · '+item.note:'')));
   row.append(button('查看',()=>{renderReferences(item.reference_id);referenceCrop={projectId:state.project.id,reference_id:item.reference_id,bbox:[...item.bbox]};drawReferenceCrop();}),button('移除',()=>{drafts.set(key(),current().filter((_,i)=>i!==index));render();}));list.append(row);
  });
  $('evidence-pick-count').textContent=current().length?`本次反馈已选 ${current().length}/8 个区域`:'框选图片或视频帧，说明希望参考什么';
  window.spatialSourceDetails?.refresh(current());
 }
 $('evidence-pick-add').onclick=()=>{
  try{
   const c=currentReferenceCrop();if(!c)throw Error('请先点击“框选照片区域”，拖动框出目标');
   const target=$('evidence-target').value.trim()||(state.mark?.objects||[]).map(o=>o.name).filter(Boolean).slice(0,3).join('、');
   drafts.set(key(),add(current(),{reference_id:c.reference_id,bbox:[...c.bbox],target,note:$('evidence-note').value.trim(),purpose:$('segmentation-purpose').value}));
   $('evidence-note').value='';render();toast('已加入本次反馈；提交生成时一起发送');
  }catch(e){toast(e.message);}
 };
 $('segmentation-export').onclick=async()=>{
  const project=state.project;if(!project)return;
  try{
   let regions=current();
   if(!regions.length){const c=currentReferenceCrop();if(!c)throw Error('请先在原图或视频帧上框选目标');regions=[{reference_id:c.reference_id,bbox:[...c.bbox],target:$('evidence-target').value.trim(),purpose:$('segmentation-purpose').value}];}
   const response=await fetch(`/api/projects/${project.id}/manual-segmentation`,{method:'POST',headers:{'content-type':'application/json','x-workbench-token':state.token},body:JSON.stringify({version:project.version,regions})});
   if(!response.ok){const error=await response.json();throw Error(error.error||'导出失败');}
   const url=URL.createObjectURL(await response.blob());const a=document.createElement('a');a.href=url;a.download='manual-targets.zip';a.click();setTimeout(()=>URL.revokeObjectURL(url),60000);toast('已导出手动分割目标，未调用规划模型；需交给 GPU worker 执行');
  }catch(e){toast(e.message);}
 };
 window.spatialEvidencePicks={render,regions:()=>copy(current()),add:item=>{drafts.set(key(),add(current(),item));render();},remove:index=>{drafts.set(key(),current().filter((_,i)=>i!==index));render();},clear:()=>{drafts.delete(key());render();}};
 render();
})();
