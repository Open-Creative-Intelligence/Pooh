(function () {
 'use strict';
 const get=id=>document.getElementById(id), box=get('codex-model-settings');
 if(!box)return;
 const effortSelect=get('codex-effort');
 let effort='';try{effort=localStorage.getItem('pooh-codex-effort')||'';}catch{}
 const select=get('codex-model'), note=get('codex-model-status'), refresh=get('codex-model-refresh');
 let chosen='', models=[], connected=false, busy=false, loading=false, loaded=false, epoch=0, error='', deploymentDefault=null;
 try{chosen=localStorage.getItem('pooh-codex-model')||'';}catch{}
 function current(){return models.find(m=>m.model===chosen);}
 function effective(){return chosen?current():models.find(m=>m.model===deploymentDefault)||models.find(m=>m.is_default);}
 function renderEffort(){
  effortSelect.replaceChildren();
  const model=effective(), levels=model?.reasoning_efforts||[];
  const add=(value,text)=>{const o=document.createElement('option');o.value=value;o.textContent=text;effortSelect.append(o);};
  add('', '默认');for(const level of levels)add(level,level);
  if(effort&&!levels.includes(effort))add(effort,effort+'（当前不可用，请重新选择）');
  effortSelect.value=effort;effortSelect.disabled=!connected||loading||!model;
 }
 function render(){
  renderEffort();
  select.replaceChildren();
  const add=(value,text,disabled=false)=>{const option=document.createElement('option');option.value=value;option.textContent=text;option.disabled=disabled;select.append(option);};
  const defaultName=deploymentDefault||models.find(m=>m.is_default)?.display_name;
  add('',defaultName?'默认模型 · '+defaultName:'默认模型');
  for(const m of models)add(m.model,m.display_name+(m.supports_images?'':'（不支持图片）'),!m.supports_images);
  if(chosen&&!current())add(chosen,chosen+(loaded?'（当前不可用，请重新选择）':'（等待读取列表）'));
  select.value=chosen;select.disabled=!connected||loading;
  refresh.disabled=!connected||loading||busy;
  note.textContent=!connected?'登录 ChatGPT 后显示可用模型。':loading?'正在读取账号可用模型…':error||
   (chosen&&loaded&&!current()?'此前选择的模型当前不可用，请重新选择。':busy?'正在执行；模型选择只影响下一次生成。':'选择只影响下一次生成，实际模型会记录在任务中。');
 }
 async function load(){
  if(!connected||loading||busy)return;
  const stamp=++epoch;loading=true;error='';render();
  try{
   const data=await window.api('/api/codex/models');
   if(stamp!==epoch)return;
   models=data.models||[];deploymentDefault=data.deployment_default;loaded=true;
   if(!models.length)error='当前账号未返回可选模型，请稍后刷新。';
  }catch(e){if(stamp===epoch)error=e.message||'模型列表读取失败，请重试。';}
  finally{if(stamp===epoch){loading=false;render();window.poohRefreshProviderUI?.();}}
 }
 select.onchange=()=>{chosen=select.value;try{localStorage.setItem('pooh-codex-model',chosen);}catch{}render();window.poohRefreshProviderUI?.();};
 effortSelect.onchange=()=>{effort=effortSelect.value;try{localStorage.setItem('pooh-codex-effort',effort);}catch{}render();};
 refresh.onclick=load;
 window.poohCodexModels={
  status(value,visible){
   box.hidden=!visible;
   const previous=connected;connected=!!value.connected;busy=!!value.busy;
   if(previous&&!connected){epoch++;models=[];loading=false;loaded=false;error='';deploymentDefault=null;}
   render();if(connected&&!previous)load();
  },
  label(){return current()?.display_name||chosen||'默认模型';},
  selection(){
   if(effort){
    const model=effective();
    if(!loaded||!model?.supports_images||!model.reasoning_efforts?.includes(effort))throw Error('请为当前模型重新选择可用的推理强度。');
    return {codex_model:model.model,codex_effort:effort};
   }
   if(!chosen)return {};
   if(!loaded||!current()?.supports_images)throw Error('请先刷新 Codex 模型列表，并选择一个可用的图片模型。');
   return {codex_model:chosen};
  }
 };
 render();window.poohRefreshProviderUI?.();
})();
