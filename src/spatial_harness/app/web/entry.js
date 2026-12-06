/* Entry screen: the last project's scene slowly orbits full-screen behind a glass card to continue,
   import, or open a recent project. Shown once per
   browser session; the POOH logo brings it back. */
'use strict';
(()=>{
 if(window.poohEntry)return;
 const icon={
  video:'<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"><rect x="3" y="6" width="13" height="12" rx="2"/><path d="m16 10 5-3v10l-5-3"/></svg>',
  image:'<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"><rect x="3.5" y="5" width="17" height="14" rx="2"/><circle cx="9" cy="10" r="1.6"/><path d="m20.5 16-5-5L6 19"/></svg>',
  model:'<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"><path d="M12 3 20 7.5v9L12 21l-8-4.5v-9z"/><path d="m4 7.5 8 4.5 8-4.5M12 12v9"/></svg>'};
 const entry=document.createElement('div');entry.id='pooh-entry';entry.hidden=true;
 entry.innerHTML=`<div class="entry-brand"><img class="pooh-mark" src="/brand/pooh-mark-3d.svg" alt="" width="26" height="26">POOH</div>
 <button type="button" class="entry-reticle" aria-label="进入工作台"><svg viewBox="0 0 150 150" aria-hidden="true"><circle cx="75" cy="75" r="62"/><line x1="75" y1="2" x2="75" y2="22"/><line x1="75" y1="128" x2="75" y2="148"/><line x1="2" y1="75" x2="22" y2="75"/><line x1="128" y1="75" x2="148" y2="75"/></svg><span>进入</span></button>
 <div class="entry-card" hidden role="dialog" aria-label="开始">
  <img class="entry-logo" src="/brand/pooh-mark-3d.svg" alt="" width="64" height="64"><h1>从一个画面，开始一个世界</h1><p>导入素材，Pooh 会把它变成可以编辑的白模</p>
  <button type="button" class="entry-continue"></button>
  <div class="entry-imports"><button type="button" data-import="video-create">${icon.video}导入视频</button><button type="button" data-import="image-create">${icon.image}导入图片</button><button type="button" data-import="import-direct">${icon.model}导入三维</button></div>
  <a class="button batch-review-link" href="/batch-review.html">批量采用白模</a>
  <div class="entry-recent-label">最近的项目</div><div class="entry-recent"></div>
 </div>
 <div class="entry-caption">空间工作台 · 视频、照片或三维文件 → 可编辑白模</div>`;
 document.body.append(entry);
 const card=entry.querySelector('.entry-card'),reticle=entry.querySelector('.entry-reticle'),caption=entry.querySelector('.entry-caption');
 let spinning=0;

 const hasScene=()=>(typeof model!=='undefined'&&!!model)||(typeof cloud!=='undefined'&&!!cloud);
 // A slow orbit keeps the world alive behind the overlay; it stops the moment the user enters.
 let filledFor;
 function spin(){if(entry.hidden){spinning=0;return;}if(hasScene()){yaw+=0.0016;draw();}
  const key=(state.project?.id||'')+':'+(state.boot?.projects||[]).length;if(!card.hidden&&key!==filledFor){filledFor=key;fillCard();}
  spinning=requestAnimationFrame(spin);}
 function ago(t){const s=Date.now()/1000-t;if(s<3600)return Math.max(1,Math.round(s/60))+' 分钟前';if(s<86400)return Math.round(s/3600)+' 小时前';return new Date(t*1000).toLocaleDateString('zh-CN',{month:'numeric',day:'numeric'});}
 function fillCard(){
  const cont=entry.querySelector('.entry-continue');
  cont.hidden=!state.project;cont.textContent=state.project?'继续：'+state.project.title:'';
  const list=entry.querySelector('.entry-recent');list.replaceChildren();
  const recent=(state.boot?.projects||[]).filter(p=>p.id!==state.project?.id).slice(0,5);
  entry.querySelector('.entry-recent-label').hidden=!recent.length;
  for(const p of recent){const b=document.createElement('button');b.type='button';b.innerHTML='<span></span><small></small>';b.firstChild.textContent=p.title;b.lastChild.textContent=ago(p.created_at);
   b.onclick=async()=>{close();try{await openProject(p.id);}catch(e){toast(e.message);}};list.append(b);}
 }
 function open(){entry.hidden=false;entry.classList.remove('leaving');reticle.hidden=true;caption.hidden=true;document.body.classList.add('entry-open');
  try{sessionStorage.setItem('pooh-entry-seen','1');}catch{}
  if(hasScene())fit?.();if(!spinning)spinning=requestAnimationFrame(spin);showCard();}
 function showCard(){reticle.hidden=true;caption.hidden=true;fillCard();card.hidden=false;entry.querySelector('.entry-continue:not([hidden]),.entry-imports button')?.focus();}
 function close(){entry.classList.add('leaving');document.body.classList.remove('entry-open');setTimeout(()=>{entry.hidden=true;entry.classList.remove('leaving');},450);}
 reticle.onclick=e=>{e.stopPropagation();showCard();};
 entry.querySelector('.entry-continue').onclick=close;
 for(const b of entry.querySelectorAll('[data-import]'))b.onclick=()=>{close();$(b.dataset.import)?.click();};
 // Clicking the empty world (outside the card) or Esc goes straight to the workbench.
 entry.addEventListener('click',e=>{if(!card.hidden&&!card.contains(e.target))close();});
 document.addEventListener('keydown',e=>{if(e.key==='Escape'&&!entry.hidden)close();});
 document.querySelector('.topbar .brand')?.addEventListener('click',e=>{e.preventDefault();open();});

 let seen=false;try{seen=sessionStorage.getItem('pooh-entry-seen')==='1';}catch{}
 const locationParams=new URLSearchParams(location.search);
 if(!seen&&!locationParams.has('noentry')&&!locationParams.has('candidate'))open();
 window.poohEntry={open,close};
})();
