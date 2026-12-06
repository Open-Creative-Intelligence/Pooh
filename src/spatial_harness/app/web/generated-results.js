// Saved candidates can be reviewed without a model connection or recording support.
(()=>{
 'use strict';
 const dialog=document.createElement('dialog');
 dialog.className='generated-results';
 dialog.setAttribute('aria-labelledby','generated-results-title');
 dialog.innerHTML='<header><h2 id="generated-results-title">生成视频</h2><button class="generated-close" type="button">返回白模对照</button></header><div class="generated-choices"><label>版本 <select class="generated-version"></select></label><label>画面 <select class="generated-view"><option value="video">生成视频</option><option value="triple_comparison">原视频 / 白模 / 生成结果</option><option value="previous_comparison">旧结果 / 新结果</option></select></label><a class="generated-download">下载 MP4</a></div><label><input class="generated-default" type="checkbox" checked> 打开项目时默认查看生成视频</label><p class="generated-caption"></p><video class="generated-player" controls playsinline preload="metadata"></video><p class="generated-message" role="status"></p>';
 document.body.append(dialog);
 const version=dialog.querySelector('.generated-version'),view=dialog.querySelector('.generated-view'),player=dialog.querySelector('.generated-player'),caption=dialog.querySelector('.generated-caption'),message=dialog.querySelector('.generated-message'),download=dialog.querySelector('.generated-download'),close=dialog.querySelector('.generated-close');
 const kinds=[['video','生成视频'],['triple_comparison','从左到右：原视频、白模、生成结果'],['previous_comparison','从左到右：旧结果、新结果']];
 let project=null,variants=[],selected=null,signature=null,loaded=null,opener=null,openedForVisit=false;
 const defaultView=dialog.querySelector('.generated-default');
 try{defaultView.checked=!document.body?.classList?.contains('studio')&&localStorage.getItem('spatial.defaultGeneratedVideo')!=='false';}catch(_){defaultView.checked=!document.body?.classList?.contains('studio');}
 defaultView.onchange=()=>{try{localStorage.setItem('spatial.defaultGeneratedVideo',String(defaultView.checked));}catch(_){};};
 function release(){player.pause();player.removeAttribute('src');player.load();loaded=null;}
 function finish(){release();opener?.focus();}
 function dismiss(){if(dialog.open)dialog.close();finish();}
 function render(){
  if(!dialog.open)return;
  const chosen=variants.find(v=>v.video===selected);
  if(!chosen){dismiss();return;}
  version.value=selected;
  for(const option of view.options)option.disabled=!chosen[option.value];
  if(!chosen[view.value])view.value='video';
  const relative=chosen[view.value];
  const url='/api/projects/'+encodeURIComponent(project.id)+'/files/'+relative.split('/').map(encodeURIComponent).join('/');
  caption.textContent=(project.title||'当前项目')+' · '+(chosen.label||'此前结果')+' · '+kinds.find(k=>k[0]===view.value)[1];
  download.href=url+'?download=1';download.download='Spatial-'+view.value+'.mp4';
  if(loaded!==url){
   player.pause();loaded=url;message.textContent='正在加载视频…';player.src=url;player.load();
  }
 }
 function refresh(next){
  if(next?.id!==project?.id){dismiss();selected=null;signature=null;openedForVisit=false;}
  project=next;
  variants=[...(next?.h3_generation_variants||[])].reverse().concat(next?.h3_generation||[]).filter((v,i,a)=>v?.video&&a.findIndex(x=>x?.video===v.video)===i);
  if(!variants.some(v=>v.video===selected))selected=variants[0]?.video||null;
  const nextSignature=JSON.stringify(variants.map(v=>[v.video,v.label]));
  if(signature!==nextSignature){
   signature=nextSignature;version.replaceChildren();
   variants.forEach((v,i)=>{const option=document.createElement('option');option.value=v.video;option.textContent=v.label||(i===0?'最新结果':'此前结果');version.append(option);});
  }
  if(defaultView.checked&&!openedForVisit&&variants.length&&!document.querySelector('dialog[open]'))open();
  else render();
 }
 function open(trigger){
  if(!variants.length)return;
  openedForVisit=true;opener=trigger;window.spatialSceneAnimation?.pause();
  if(!dialog.open)dialog.showModal();
  render();close.focus();
 }
 version.onchange=()=>{selected=version.value;render();};
 view.onchange=render;
 close.onclick=dismiss;
 dialog.addEventListener('close',finish);
 player.addEventListener('loadedmetadata',()=>{message.textContent='生成候选 · 效果尚未验收';});
 player.addEventListener('error',()=>{if(loaded)message.textContent='视频暂时无法播放，请重新打开或下载 MP4 查看。';});
 window.spatialGeneratedResults={refresh,open};
})();
