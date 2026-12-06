/* The canvas uses the same frozen snapshots and review/hash endpoints as view-images.js. */
'use strict';
window.poohImageCanvasAPI=(()=>{
 const clone=v=>JSON.parse(JSON.stringify(v));
 const base=()=>'/api/projects/'+state.project.id+'/view-images';
 const post=(url,body)=>api(url,{method:'POST',body:JSON.stringify(body)});
 const file=path=>'/api/projects/'+encodeURIComponent(state.project.id)+'/files/'+path.split('/').map(encodeURIComponent).join('/');
 const path=(task,name)=>file(task.guide.slice(0,task.guide.lastIndexOf('/')+1)+name);
 const references=t=>t.references.map((r,i)=>({...r,source:{task_id:t.id,index:i},original_source:r.source||r.name,src:path(t,r.path)}));
 async function prepare(f,options,refs){
  const project=state.project.id,endpoint=base();const versions=(await api(endpoint)).versions||{},version=options.base||state.project.version;
  if(!f.frozen)throw Error('请先定格机位');
  if(!f.snapshot||f.snapshotVersion!==version){
   window.spatialSceneAnimation?.pause();window.spatialSceneAnimation?.seek?.(f.time);
   f.snapshot=await poohViewCapture.capture(versions[version]||state.project.model,{model,pose:clone(f.pose),time:f.time,aspect:f.aspect,director:f.director!==false},version);f.snapshotVersion=version;
  }
  const payload={...f.snapshot,layout_strength:options.editBase||options.mode==='edit_original'?'strict':options.strength,controls:options.controls,target_edit_base:options.editBase||'',consistency:options.consistency,excluded_looks:options.excludedLooks||[],temporary_look:options.temporaryLook,version:state.project.version,candidate_id:state.preview?.id,mode:options.mode||'keyframe',base_version:version};
  if(refs===undefined&&!state.project.reconstruction&&!state.project.references?.length&&window.poohWatch?.needed()){const origin=window.spatialSceneAnimation?.info().videoOrigin||0;payload.source_times=(await poohWatch.originals(3)).map(s=>origin+s.t);}
  if(refs!==undefined)payload.references=refs.map(s=>({...s.source,manual:s.manual!==false,purpose:s.purpose,person:s.person,object_id:s.object_id,note:s.note,crop_fraction:s.crop_fraction}));
  if(project!==state.project.id)throw Error('项目已切换，停止队列');return post(endpoint,payload);
 }
 async function wait(id,signal){
  const endpoint=base();while(!signal?.aborted){const data=await api(endpoint),task=data.jobs.find(t=>t.id===id);if(!task)throw Error('生成任务不存在');if(!['queued','running'].includes(task.status))return task;await new Promise(r=>setTimeout(r,1800));}throw Error('已停止等待');
 }
 return {file,path,references,prepare,bindReference:data=>post(base()+'/reference-binding',data),editSources:id=>api(base()+'/'+id+'/edit-sources'),quickEdit:(id,data)=>post(base()+'/'+id+'/quick-edit',data),deleteVersion:(id,index)=>post(base()+'/'+id+'/delete-version',{index}),establish:(id,index,extra={})=>post(base()+'/'+id+'/look',{index,...extra}),list:()=>api(base()),sources:()=>api(base()+'/sources'),review:(id,direction)=>post(base()+'/'+id+'/plan',{direction}),generate:(id,sha)=>post(base()+'/'+id+'/generate',{plan_sha256:sha}),wait,adopt:async(id,index)=>{const task=await post(base()+'/'+id+'/adopt',{index,accepted:true});if(window.poohStage?.doc?.image_covers){const data=await api(base()),family=task.edit?.root_task||task.id,paths=new Set(data.jobs.filter(j=>(j.edit?.root_task||j.id)===family).flatMap(j=>(j.results||[]).map(r=>r.path)));if(Object.values(poohStage.doc.image_covers).some(p=>paths.has(p))){poohStage.edit(()=>{for(const [key,path] of Object.entries(poohStage.doc.image_covers))if(paths.has(path))poohStage.doc.image_covers[key]=task.results[index].path;});await poohStage.save();}}window.dispatchEvent?.(new window.CustomEvent('pooh-image-adopted',{detail:{task,index}}));return task;},cancel:id=>post(base()+'/'+id+'/cancel',{}),importResult:(id,image)=>post(base()+'/'+id+'/results',{image,provider:'用户导入的图片生成结果'})};
})();
