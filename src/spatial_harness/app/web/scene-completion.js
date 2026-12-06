/* Explicit static-only completion request; existing candidate review executes it. */
(function(root){
 'use strict';
 function contract(mode){
  if(!['observed','imagine'].includes(mode))return null;
  return {schema:'static-scene-completion-v1',mode,scope:'static_scene',preserve_dynamic:true,preserve_cameras:true,preserve_timing:true,output_collection:'InferredCompletion'};
 }
 function evidence(project,mode,instruction,camera,screenshot,detail,output){
  const completion=contract(mode);if(!completion)throw Error('请选择补全方式');
  if(!project?.model)throw Error('请先打开已有 3D 场景');
  if(!(project.references||[]).length&&!(project.videos||[]).length&&!project.synced_source_video)throw Error('请先添加原图或原视频，作为补全参考');
  const policy=mode==='imagine'?'允许根据原图、现有结构和常识想象补全遮挡、背面及画面外的缺失区域；新增推测结构独立放入 InferredCompletion，并记录每个对象的依据和不确定性。':'仅补齐原图或其他原始视角中可见的缺失结构；不可见部分保持未解决，不凭空新增。';
  const text=instruction+'\n本次任务：补全当前整个静态场景。'+policy+'先检查项目完整原图或原视频代表帧、当前场景、可靠点云与相机，列出缺失区域再实际修改 Blender 几何。保持已观测布局、开口、通道和接触关系；不能把所有空白一律封成墙。人物、动物、车辆及其关联道具、骨架、动作、相机和原始时间轴保持不变。不能把未知动态物体当静态补全。新内容与已有环境连贯，使用独立可编辑对象；输出新候选，保留原版本。原视角和多个自由视角检查遮挡、穿插、接地、封口；报告已补全、推测和未完成区域。'+(detail?'\n静态结构精细度目标：'+detail.level+'/100。'+detail.requirements:'')+'\n输出：'+(output==='renderable_3d'?'带材质的可渲染 3D，沿用已有外观并补齐新区域材质。':'中性白模，检查几何和布局。');
  return {instruction:text,reference_ids:[...new Set((project.references||[]).map(r=>r.id))],version:project.version,layer:'model',mark:{mode:'none',objects:[],samples:[],polygon:[],scene_completion:completion},camera:{...camera,output_profile:output||'white_model',scene_completion:completion},screenshot};
 }
 const api={contract,evidence};root.PoohSceneCompletion=api;if(typeof module!=='undefined')module.exports=api;
 if(typeof document==='undefined')return;
 const host=document.getElementById('film-advanced-body')||document.getElementById('film-compose');if(!host)return;
 const css=document.createElement('link');css.rel='stylesheet';css.href='/scene-completion.css?v=1';document.head.append(css);
 const panel=document.createElement('div');panel.className='scene-completion';
 panel.innerHTML='<button type="button" class="button" id="prepare-scene-completion">补全静态场景</button><div id="scene-completion-options" hidden><label>补全方式 <select aria-label="补全方式"><option value="imagine">原图＋想象补全</option><option value="observed">按原图补齐</option></select></label><p class="small muted">结合项目原图补齐环境 · 保留人物动作 · 点生成后预览新版本</p><button type="button" class="text-button" id="cancel-scene-completion">取消补全模式</button></div>';
 host.append(panel);let active=false,projectId=null,previousDraft='',preparedDraft='';
 const button=panel.querySelector('#prepare-scene-completion'),options=panel.querySelector('#scene-completion-options'),select=panel.querySelector('select');
 function reset(restore=false){if(restore&&document.getElementById('instruction').value===preparedDraft)document.getElementById('instruction').value=previousDraft;active=false;options.hidden=true;button.setAttribute('aria-pressed','false');}
 function refresh(){if(projectId!==state.project?.id){reset();projectId=state.project?.id;}const busy=state.busy||state.preview||(state.jobs||[]).some(j=>['queued','running','waiting_input'].includes(j.status));button.disabled=!state.project?.model||!!busy;select.disabled=!!busy;}
 button.onclick=()=>{refresh();if(button.disabled)return;active=true;options.hidden=false;button.setAttribute('aria-pressed','true');const input=document.getElementById('instruction');previousDraft=input.value;preparedDraft=input.value.trim()||'根据项目原图和当前场景，补全缺失的静态环境，让各处结构完整、连贯。';input.value=preparedDraft;input.focus();};
 panel.querySelector('#cancel-scene-completion').onclick=()=>reset(true);
 root.poohSceneCompletion={active:()=>active,mode:()=>select.value,reset,refresh,evidence};refresh();
})(typeof window==='undefined'?globalThis:window);
