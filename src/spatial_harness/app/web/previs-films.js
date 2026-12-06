/* Finished films sit beside the shot library. Click one to play it or select up to four for synchronized comparison.
   The records come from previs-generate.js; hiding a card is kept in this browser and never deletes a file. */
'use strict';
(()=>{
 const F=window.PoohFilms,K=window.PoohStudioCore,shot=window.poohShotMode,stage=window.poohStage,S=window.PoohPrevisStage,gen=window.poohGenerate,$=id=>document.getElementById(id);
 if(!F||!shot||!stage||!gen||window.poohFilms)return;
 const el=(t,c,x)=>{const e=document.createElement(t);if(c)e.className=c;if(x!==undefined)e.textContent=x;return e;},raw=(t,c,x)=>{const e=el(t,c,x);e.dataset.noI18n='';return e;};
 let tab='shots',chosen=[],pid='',seen='';
 const store=()=>'pooh-films-hidden-'+(state.project?.id||''),hidden=()=>{try{const v=JSON.parse(localStorage.getItem(store()));return Array.isArray(v)?v:[];}catch{return [];}};
 const jobs=()=>gen.info().id===state.project?.id?gen.info().all:[],lists=()=>F.list(jobs(),stage.doc?.cameras||[],shot.activeCamera(),hidden()),count=()=>{const l=lists();return l.mine.length+l.others.length;};
 const url=f=>assetURL(f),side=(film,name)=>film.replace(/film\.mp4$/,name);
 function redraw(){window.poohLibrary?.refresh();}
 /* Called by the library each time it draws: the two tabs, and the films when they are shown. Returns true when it filled the strip. */
 function fill(strip){
  if(pid!==state.project?.id){pid=state.project?.id;tab='shots';chosen=[];}
  const tabs=el('div','library-tabs');tabs.setAttribute('role','tablist');for(const [id,label] of [['shots','镜头'],['films','成片']]){const b=el('button','',label);b.type='button';b.setAttribute('role','tab');b.setAttribute('aria-selected',String(tab===id));if(id==='films'&&count())b.append(raw('small','',String(count())));b.onclick=()=>{tab=id;redraw();};tabs.append(b);}
  if(tab==='films'&&chosen.length>1){const b=el('button','library-compare','对比');b.type='button';b.append(raw('small','',String(chosen.length)));b.onclick=()=>open(chosen);tabs.append(b);}
  strip.append(tabs);if(tab!=='films')return false;
  const l=lists();if(!l.mine.length&&!l.others.length){strip.append(el('p','library-empty','还没有成片。用镜头生成的视频会放进这里。'));return true;}
  const put=c=>{
   const card=el('div','library-card film-card');card.dataset.id=c.id;card.setAttribute('aria-current',String(chosen.includes(c.id)));const look=el('button','library-look');look.type='button';look.title='播放';const v=el('video');v.muted=true;v.playsInline=true;v.preload='metadata';v.src=url(c.film)+'#t=2';look.append(v);look.onclick=()=>open([c.id]);
   look.onmouseenter=()=>v.play().catch(()=>{});look.onmouseleave=()=>{v.pause();};
   const tick=el('button','film-tick');tick.type='button';tick.title='选上，和别的对比';tick.setAttribute('aria-label','选上，和别的对比');tick.setAttribute('aria-pressed',String(chosen.includes(c.id)));tick.onclick=e=>{e.stopPropagation();chosen=F.choose(chosen,c.id);redraw();};
   const n=c.camera?stage.doc.cameras.findIndex(k=>k.id===c.camera):-1,name=raw('b','',c.name);name.style.setProperty('--c',n<0?'#55555e':S.COLORS[n%S.COLORS.length]);const small=raw('small','',[...c.facts.map(f=>window.poohI18n?.t?.(f)??f),c.note].filter(Boolean).join(' · '));small.title=c.note;
   const bar=el('div','library-bar'),hide=el('button','','从列表拿掉');hide.type='button';hide.title='只是不显示，文件还在';hide.onclick=()=>{const h=[...hidden(),c.id];try{localStorage.setItem(store(),JSON.stringify(h));}catch{}chosen=chosen.filter(x=>x!==c.id);redraw();shot.say('已从列表拿掉，文件还在',()=>{try{localStorage.setItem(store(),JSON.stringify(hidden().filter(x=>x!==c.id)));}catch{}redraw();});};bar.append(hide);
   card.append(look,tick,name,small,bar);strip.append(card);
  };
  l.mine.forEach(put);if(l.mine.length&&l.others.length)strip.append(el('span','film-rest','其他'));l.others.forEach(put);return true;
 }

 // ---------------------------------------------------------------- playing one, or up to four in step
 const dialog=el('dialog');dialog.id='film-dialog';dialog.setAttribute('aria-label','成片');dialog.innerHTML='<div class="film-grid"></div><div class="film-bar"><button type="button" class="shot-btn" data-film="play">播放</button><input type="range" min="0" max="1" step="0.01" value="0" aria-label="时间"><span data-no-i18n></span><button type="button" class="shot-btn" data-film="guide" aria-pressed="false">看白模</button><button type="button" class="shot-btn" data-film="close">关闭</button></div>';document.body.append(dialog);
 const grid=dialog.querySelector('.film-grid'),slider=dialog.querySelector('input'),clock=dialog.querySelector('.film-bar span'),playB=dialog.querySelector('[data-film=play]'),guideB=dialog.querySelector('[data-film=guide]');
 let videos=[],guide=false,raf=0,cards=[],moving=false;
 const long=()=>Math.max(...videos.map(v=>v.duration||0),0),playing=()=>videos.some(v=>!v.paused);
 function open(ids){
  shot.pause();const all=[...lists().mine,...lists().others];cards=ids.map(id=>all.find(c=>c.id===id)).filter(Boolean);if(!cards.length)return;guide=false;build();dialog.showModal();toggle(true);
 }
 function build(){
  const at=videos[0]?.currentTime||0;for(const v of videos){v.pause();v.removeAttribute('src');v.load();}grid.replaceChildren();grid.dataset.n=cards.length*(guide&&cards.length===1?2:1);
  const items=cards.length===1&&guide?[[cards[0],true],[cards[0],false]]:cards.map(c=>[c,guide]);
  videos=items.map(([c,g])=>{const fig=el('figure'),v=el('video');v.playsInline=true;v.muted=true;v.preload='auto';v.loop=false;v.src=url(g?side(c.film,'guide-01.mp4'):c.film);v.addEventListener('loadedmetadata',()=>{if(at)v.currentTime=Math.min(at,v.duration);show();});v.addEventListener('error',()=>fig.classList.add('film-missing'));
   const cap=el('figcaption'),b=raw('b','',c.name);cap.append(b);if(g)cap.append(el('span','','白模'));else{const s=raw('span','',c.note);cap.append(s);const a=el('a','','下载');a.href=`/api/projects/${state.project.id}/files/${c.film}?download=1`;a.download='';cap.append(a);}
   fig.append(v,cap);grid.append(fig);return v;});
  guideB.setAttribute('aria-pressed',String(guide));guideB.hidden=cards.some(c=>c.compare);show();
 }
 function show(){const d=long(),t=videos[0]?.currentTime||0;slider.max=String(d||1);if(!moving)slider.value=String(t);clock.textContent=t.toFixed(1)+' / '+d.toFixed(1)+' s';playB.textContent=playing()?'暂停':'播放';}
 function follow(){show();if(playing()){const m=videos[0];for(const v of videos.slice(1))if(!v.ended&&!m.ended&&v.readyState>=2&&F.drift(m.currentTime,v.currentTime))v.currentTime=m.currentTime;raf=requestAnimationFrame(follow);}else raf=0;}
 function toggle(on=!playing()){if(on){if(videos.every(v=>v.ended||v.currentTime>=(v.duration||0)-.05&&v.duration))for(const v of videos)v.currentTime=0;Promise.allSettled(videos.map(v=>v.play())).then(()=>{show();if(!raf)raf=requestAnimationFrame(follow);});}else{for(const v of videos)v.pause();show();}}
 const seek=t=>{for(const v of videos)v.currentTime=Math.max(0,Math.min(t,v.duration||t));show();};
 slider.addEventListener('pointerdown',()=>{moving=true;});slider.addEventListener('pointerup',()=>{moving=false;});slider.oninput=()=>{const was=playing();if(was)toggle(false);seek(+slider.value);};
 dialog.onclick=e=>{const a=e.target.closest('[data-film]')?.dataset.film;if(a==='play')toggle();else if(a==='guide'){guide=!guide;const was=playing();build();if(was)toggle(true);}else if(a==='close'||e.target===dialog)dialog.close();else if(e.target.tagName==='VIDEO')toggle();};
 dialog.addEventListener('close',()=>{cancelAnimationFrame(raf);raf=0;for(const v of videos){v.pause();v.removeAttribute('src');v.load();}videos=[];grid.replaceChildren();});
 window.addEventListener('keydown',e=>{if(!dialog.open)return;e.stopImmediatePropagation();if(e.key==='Escape')return;const t=videos[0]?.currentTime||0;if(e.code==='Space'&&e.target.tagName!=='BUTTON'){e.preventDefault();toggle();}else if(e.key==='ArrowLeft'||e.key==='ArrowRight'){e.preventDefault();toggle(false);seek(t+(e.key==='ArrowLeft'?-1:1)*(e.shiftKey?1:1/24));}},true);
 setInterval(()=>{const key=(state.project?.id||'')+'|'+jobs().map(j=>j.id+j.status).join();if(key!==seen){seen=key;redraw();}},1500);
 window.poohFilms={fill,open,info:()=>({tab,chosen:[...chosen],count:state.project?count():0,open:dialog.open,times:videos.map(v=>v.currentTime),playing:playing()})};
 redraw();
})();
