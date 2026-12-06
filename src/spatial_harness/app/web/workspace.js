/* Docked layout: every tool has its own strip around the picture, so nothing lies over the scene.
     top bar | view bar | tool rail (left) | picture | conversation (right) | dock (bottom: play bar, shots, timeline)
   The elements keep their ids and scripts; only their parents change. workspace.css sizes the strips. */
'use strict';
(()=>{
 if(window.poohWorkspace)return;const $=id=>document.getElementById(id),body=document.body;
 const strip=(id,label)=>{const e=document.createElement('div');e.id=id;e.setAttribute('aria-label',label);body.append(e);return e;};
 const views=strip('workspace-views','显示'),rail=strip('workspace-rail','工具'),dock=strip('workspace-dock','时间轴');
 const put=(box,...ids)=>{for(const id of ids){const e=typeof id==='string'?$(id):id;if(e&&e.parentNode!==box)box.append(e);}};
 const viewport=document.querySelector('.viewport-panel');
 function move(){
  put(views,'viewport-views','flow-more','chat-reopen');
  put(rail,document.querySelector('.viewport-bottom'));
  put(dock,'pooh-timeline','shot-timeline','stage-lanes','shot-library','cut-track');
 }
 move();body.classList.add('workspace');
 const ICON={orbit:'<path d="M3.5 10a6.5 6.5 0 1 0 2-4.7"/><path d="M5.3 2.2v3.3h3.3"/>',fly:'<path d="M10 2.5v15M2.5 10h15M10 2.5 8 4.5m2-2 2 2M10 17.5l-2-2m2 2 2-2M2.5 10l2-2m-2 2 2 2M17.5 10l-2-2m2 2-2 2"/>',
  'surface-brush-tool':'<path d="M12 3.5 16.5 8 9 15.5H4.5V11z"/><path d="M4 18h12"/>','region-box-tool':'<path d="m10 2.5 6.5 3.7v7.6L10 17.5l-6.5-3.7V6.2z"/><path d="m3.5 6.2 6.5 3.7 6.5-3.7M10 9.9v7.6"/>',
  'toolbar-layout':'<path d="M3 3.5h5.5V9H3zM11.5 3.5H17V9h-5.5zM3 12h5.5v5H3zM11.5 12H17v5h-5.5z"/>','toolbar-image':'<path d="M2.5 4h15v12h-15z"/><path d="m2.5 13.5 4.5-4 3.5 3 2.5-2 4.500 3.500"/>',
  'toolbar-source':'<path d="M2.500 4h6v12h-6zM11.500 4h6v12h-6z"/>',fit:'<path d="M3 7V3h4M13 3h4v4M17 13v4h-4M7 17H3v-4"/>','clear-mark':'<path d="m5 5 10 10M15 5 5 15"/>'};
 const LABEL={orbit:'环绕',fly:'漫游','surface-brush-tool':'涂抹','region-box-tool':'选区','toolbar-layout':'布置','toolbar-image':'出图','toolbar-source':'对照',fit:'适配','clear-mark':'清除'};
 function dress(){
  for(const b of rail.querySelectorAll('.toolbar>button')){
   const key=b.dataset.mode||b.id;b.classList.toggle('rail-on',!!ICON[key]);if(!ICON[key]||b.querySelector(':scope>.rail-icon'))continue;
   const i=document.createElement('b');i.className='rail-icon';i.innerHTML='<svg viewBox="0 0 20 20" width="18" height="18" fill="none" stroke="currentColor" stroke-width="1.4" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">'+ICON[key]+'</svg>';
   const t=document.createElement('b');t.className='rail-label';t.textContent=LABEL[key];b.prepend(i);b.append(t);if(!b.getAttribute('aria-label'))b.setAttribute('aria-label',LABEL[key]);
  }
 }
 dress();setInterval(()=>{move();dress();},600);
 // Folding the dock leaves the play bar, for a bigger picture.
 const fold=document.createElement('button');fold.type='button';fold.id='dock-fold';let folded=false;try{folded=localStorage.getItem('pooh-dock')==='folded';}catch{}
 function paint(){body.classList.toggle('dock-folded',folded);fold.textContent=folded?'展开时间轴':'收起时间轴';fold.setAttribute('aria-expanded',String(!folded));}
 fold.onclick=()=>{folded=!folded;try{localStorage.setItem('pooh-dock',folded?'folded':'open');}catch{}paint();};$('shot-timeline')?.append(fold);paint();
 let last=-1;const size=()=>{const h=Math.round(dock.getBoundingClientRect().height);if(h===last)return;last=h;body.style.setProperty('--dock-h',h+'px');};
 new ResizeObserver(size).observe(dock);size();
 window.poohWorkspace={size};
})();
