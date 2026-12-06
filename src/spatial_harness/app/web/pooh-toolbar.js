/* The bottom toolbar groups labelled controls for view, selection, source comparison, fit and clear.
   Source comparison switches between side-by-side and overlay views (source-cameras.js) and is
   shown when the project has a source photo or video. Clear appears while something is selected. */
'use strict';
(()=>{
 const bar=document.querySelector('.toolbar');if(!bar||window.poohToolbar)return;
 const source=document.getElementById('studio-source');
 const LABELS={orbit:'环绕',fly:'漫游','surface-brush-tool':'涂抹','region-box-tool':'3D 选区'};
 const compare=document.createElement('button');compare.type='button';compare.id='toolbar-source';compare.className='tool';
 compare.title='原图对照 · 原图和模型并排，或叠在一起对齐';compare.setAttribute('aria-pressed','false');
 compare.innerHTML='<svg viewBox="0 0 16 16" width="15" height="15" aria-hidden="true"><rect x="1.75" y="3" width="5.5" height="10" rx="1.2" fill="none" stroke="currentColor" stroke-width="1.4"/><rect x="8.75" y="3" width="5.5" height="10" rx="1.2" fill="none" stroke="currentColor" stroke-width="1.4"/></svg><span class="tb-label">原图对照</span>';
 compare.onclick=()=>window.poohCompare?window.poohCompare.toggle():source?.click();
 function label(button,text){
  let span=button.querySelector(':scope>.tb-label');
  if(!span){span=document.createElement('span');span.className='tb-label';button.append(span);}
  if(span.textContent!==text)span.textContent=text;
  button.classList.add('tb-text');
 }
 function sync(){
  for(const b of bar.querySelectorAll(':scope>button')){
   const key=b.dataset.mode||b.id;if(LABELS[key])label(b,LABELS[key]);
  }
  const fit=document.getElementById('fit'),clear=document.getElementById('clear-mark');
  // Use one label per button. Old text and glyph spans duplicated Orbit and Walk labels
  // and placed Fit under its icon. Icon-only buttons keep their SVG.
  for(const b of bar.querySelectorAll(':scope>button')){
   const iconOnly=b.classList.contains('tb-icon')||b===fit||b===clear;
   for(const n of [...b.childNodes]){
    if(n.nodeType===3&&n.textContent.trim())n.remove();
    else if(n.nodeType===1&&n.tagName==='SPAN'&&!n.classList.contains('tb-label')&&(b.classList.contains('tb-text')||iconOnly&&b.querySelector('svg')))n.remove();
   }
  }
  // Toolbar order is view, selection, creation, source comparison, fit and clear.
  const order=[bar.querySelector('[data-mode="orbit"]'),bar.querySelector('[data-mode="fly"]'),document.getElementById('surface-brush-tool'),document.getElementById('region-box-tool'),document.getElementById('toolbar-layout'),document.getElementById('toolbar-image'),compare,fit,clear].filter(Boolean);
  if(compare.parentNode!==bar)bar.append(compare);
  for(const b of order)if(b.parentNode!==bar)bar.append(b);
  let prev=null;for(const b of order){if(prev){if(b.previousElementSibling!==prev)prev.after(b);}else if(bar.firstElementChild!==b)bar.prepend(b);prev=b;}
  fit?.classList.add('tb-icon');clear?.classList.add('tb-icon');
  const p=state.project,has=!!(p&&((p.references||[]).length||(p.videos||[]).length||p.synced_source_video));
  compare.hidden=!has;
  const open=window.poohCompare?window.poohCompare.active():document.body.classList.contains('source-open');
  compare.classList.toggle('active',open);compare.setAttribute('aria-pressed',String(open));
  if(clear)clear.classList.toggle('tb-off',!state.mark);
 }
 sync();setInterval(sync,400);
 const baseUpdate=updateMark;updateMark=function(){const r=baseUpdate.apply(this,arguments);sync();return r;};
 source?.addEventListener('click',()=>setTimeout(()=>{sync();if(document.body.classList.contains('source-open'))requestAnimationFrame(()=>window.spatialSceneAnimation?.fitPair?.());}));
 window.poohToolbar={sync};
})();
