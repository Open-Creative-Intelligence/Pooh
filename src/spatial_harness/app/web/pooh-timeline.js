/* Timeline for dynamic (4D) white models. Shown only when the model has animation:
   - The Static and Dynamic switches sit beside the view modes. Static holds the scene at 0 s. Dynamic shows the timeline.
   - One bar: play/pause, scrub, timecode, diamonds where something changes (all objects merged).
   - While hovering or dragging, the source video frame at that moment floats above the bar.
   - The playback engine includes the paused time in requests made in Dynamic mode. */
'use strict';
(()=>{
 const engine=window.spatialSceneAnimation;
 if(!engine?.info||window.poohTimeline)return;
 const viewport=document.querySelector('.viewport-panel');if(!viewport)return;

 // Static and Dynamic modes
 const modeBox=document.createElement('div');modeBox.id='anim-mode';modeBox.className='view-switches';modeBox.hidden=true;modeBox.setAttribute('role','group');modeBox.setAttribute('aria-label','静态或动态');
 modeBox.innerHTML='<button type="button" data-anim="static">静态</button><button type="button" data-anim="dynamic">动态</button>';
 (document.getElementById('viewport-views')||viewport).append(modeBox);

 const bar=document.createElement('div');bar.id='pooh-timeline';bar.hidden=true;
 bar.innerHTML='<button type="button" class="tl-play" aria-label="播放"></button>'+
  '<div class="tl-track" role="slider" tabindex="0" aria-label="动画时间" aria-valuemin="0"><div class="tl-rail"></div><div class="tl-fill"></div><div class="tl-keys"></div><div class="tl-head"></div></div>'+
  '<span class="tl-time"></span>';
 viewport.append(bar);
 const peek=document.createElement('div');peek.id='pooh-timeline-peek';peek.hidden=true;
 peek.innerHTML='<canvas width="192" height="108"></canvas><span></span>';viewport.append(peek);
 const chip=document.createElement('div');chip.id='timeline-chip';chip.hidden=true;
 (document.getElementById('chat-composer')||document.body).prepend(chip);

 const play=bar.querySelector('.tl-play'),track=bar.querySelector('.tl-track'),fill=bar.querySelector('.tl-fill'),head=bar.querySelector('.tl-head'),keysBox=bar.querySelector('.tl-keys'),timeText=bar.querySelector('.tl-time');
 const peekCanvas=peek.querySelector('canvas'),peekLabel=peek.querySelector('span'),peekCtx=peekCanvas.getContext('2d');
 const ICON={play:'<svg viewBox="0 0 16 16" width="14" height="14"><path d="M4 2.5v11l9-5.5z" fill="currentColor"/></svg>',
  pause:'<svg viewBox="0 0 16 16" width="14" height="14"><path d="M4 2.5h3v11H4zM9 2.5h3v11H9z" fill="currentColor"/></svg>'};

 let mode='dynamic',lastModel=null,lastProject=null,keys=[],dragging=false,shownPlaying=null;
 const modes=new Map(); // project id -> chosen mode
 const fmt=t=>{t=Math.max(0,t||0);const m=Math.floor(t/60),s=t-m*60;return String(m).padStart(2,'0')+':'+s.toFixed(1).padStart(4,'0');};

 // Where something changes: exporters often bake a key on every frame, so each track's curve is
 // simplified (Ramer-Douglas-Peucker on normalised time/value) to its turning points - motion starts,
 // stops or changes direction. All objects are merged on one bar; 0 s and the end are left out.
 function turningPoints(times,values,size,duration){
  const n=times.length;if(n<3)return [];
  let range=0;for(let c=0;c<size;c++){let lo=Infinity,hi=-Infinity;for(let i=0;i<n;i++){const v=values[i*size+c];lo=Math.min(lo,v);hi=Math.max(hi,v);}range=Math.max(range,hi-lo);}
  if(range<1e-6)return [];  // this track never moves
  const pt=i=>{const o=[times[i]/duration];for(let c=0;c<size;c++)o.push(values[i*size+c]/range);return o;};
  const dist=(p,a,b)=>{let ab=0,ap=0;for(let k=0;k<p.length;k++){ab+=(b[k]-a[k])**2;ap+=(p[k]-a[k])*(b[k]-a[k]);}
   const t=ab?Math.max(0,Math.min(1,ap/ab)):0;let d=0;for(let k=0;k<p.length;k++)d+=(p[k]-(a[k]+t*(b[k]-a[k])))**2;return Math.sqrt(d);};
  const keep=new Set([0,n-1]),stack=[[0,n-1]];
  while(stack.length){const [s,e]=stack.pop();if(e-s<2)continue;const A=pt(s),B=pt(e);let best=-1,bi=-1;
   for(let i=s+1;i<e;i++){const d=dist(pt(i),A,B);if(d>best){best=d;bi=i;}}
   if(best>.09){keep.add(bi);stack.push([s,bi],[bi,e]);}}
  // Motion starting or stopping is always a moment worth marking, even when the curve eases in.
  const moving=i=>{let d=0;for(let c=0;c<size;c++)d=Math.max(d,Math.abs(values[(i+1)*size+c]-values[i*size+c]));return d/range>.002;};
  for(let i=1;i<n-1;i++)if(moving(i-1)!==moving(i))keep.add(i);
  return [...keep].map(i=>times[i]);
 }
 function keyTimes(){
  const clips=(typeof model!=='undefined'&&model?.animations)||[],all=[],d=engine.info().duration||1;
  for(const clip of clips)for(const tr of clip.tracks)all.push(...turningPoints(tr.times,tr.values,tr.getValueSize?tr.getValueSize():tr.values.length/tr.times.length,d));
  all.sort((a,b)=>a-b);
  const gap=d/80,out=[];
  for(const t of all){if(t<=d*.03||t>=d*.97)continue;if(!out.length||t-out[out.length-1]>gap)out.push(t);}
  return out.slice(0,120);
 }
 function renderKeys(){
  const d=engine.info().duration||1;keysBox.replaceChildren();
  for(const t of keys){const k=document.createElement('i');k.style.left=(t/d*100)+'%';k.title=fmt(t);keysBox.append(k);}
 }
 function setMode(next){
  mode=next;if(state.project)modes.set(state.project.id,next);
  for(const b of modeBox.querySelectorAll('[data-anim]'))b.classList.toggle('active',b.dataset.anim===mode);
  if(mode==='static'){engine.pause();engine.seek(0);peek.hidden=true;}
  sync(true);
 }
 modeBox.addEventListener('click',e=>{const b=e.target.closest('[data-anim]');if(b)setMode(b.dataset.anim);});

 // Source video frame preview while hovering or dragging.
 const peekVideo=document.createElement('video');peekVideo.muted=true;peekVideo.preload='auto';peekVideo.playsInline=true;
 let peekSrc=null,peekWant=null,peekBusy=false;
 function setPeekSource(path){const url=path?assetURL(path):null;if(url===peekSrc)return;peekSrc=url;if(url)peekVideo.src=url;else peekVideo.removeAttribute('src');}
 function requestPeek(t){peekWant=t;if(!peekBusy)nextPeek();}
 function nextPeek(){
  if(peekWant===null||!peekSrc||peekVideo.readyState<1)return;
  const t=peekWant;peekWant=null;peekBusy=true;
  peekVideo.currentTime=Math.min(peekVideo.duration||t,(engine.info().videoOrigin||0)+t);
 }
 peekVideo.addEventListener('seeked',()=>{
  const w=peekVideo.videoWidth||16,h=peekVideo.videoHeight||9,ch=Math.round(192*h/w);
  if(peekCanvas.height!==ch)peekCanvas.height=ch;
  peekCtx.drawImage(peekVideo,0,0,192,ch);peekBusy=false;nextPeek();
 });
 peekVideo.addEventListener('loadedmetadata',()=>nextPeek());
 function showPeek(t,clientX){
  if(!peekSrc){peek.hidden=true;return;}
  const r=track.getBoundingClientRect(),vr=viewport.getBoundingClientRect();
  peek.hidden=false;peekLabel.textContent='原视频 '+fmt(t);
  const x=Math.max(r.left,Math.min(r.right,clientX))-vr.left;
  peek.style.left=Math.max(8,Math.min(vr.width-208,x-100))+'px';
  requestPeek(t);
 }

 function timeAt(clientX){const r=track.getBoundingClientRect(),d=engine.info().duration||0;return Math.max(0,Math.min(d,(clientX-r.left)/Math.max(1,r.width)*d));}
 track.addEventListener('pointerdown',e=>{if(!engine.info().duration)return;dragging=true;track.setPointerCapture(e.pointerId);engine.pause();const t=timeAt(e.clientX);engine.seek(t);showPeek(t,e.clientX);e.preventDefault();});
 track.addEventListener('pointermove',e=>{const t=timeAt(e.clientX);if(dragging)engine.seek(t);showPeek(t,e.clientX);});
 track.addEventListener('pointerup',e=>{dragging=false;if(track.hasPointerCapture(e.pointerId))track.releasePointerCapture(e.pointerId);});
 track.addEventListener('pointerleave',()=>{if(!dragging)peek.hidden=true;});
 track.addEventListener('keydown',e=>{const i=engine.info(),step=e.shiftKey?1:1/24;
  if(e.key==='ArrowRight'){engine.pause();engine.seek(Math.min(i.duration,i.time+step));e.preventDefault();}
  else if(e.key==='ArrowLeft'){engine.pause();engine.seek(Math.max(0,i.time-step));e.preventDefault();}});
 play.onclick=()=>{if(mode!=='dynamic')setMode('dynamic');engine.play();};
 document.addEventListener('keydown',e=>{if(e.code!=='Space'||bar.hidden||e.target.closest?.('input,textarea,select,[contenteditable],button'))return;e.preventDefault();engine.play();});

 // Requests in Dynamic mode carry the paused time. Static mode addresses the whole unanimated layout.
 const baseInstructions=engine.instructions.bind(engine);
 engine.instructions=()=>mode==='dynamic'&&engine.info().clips?baseInstructions():'';

 // The bottom tool bar's width depends on which tools are shown, so the timeline is placed from it:
 // to its right when the track still gets MIN_TRACK pixels, otherwise just above it at the same left edge.
 const MIN_TRACK=360;let placed='';
 function placeBar(){
  const tools=document.querySelector('.toolbar'),vr=viewport.getBoundingClientRect();
  let left='',bottom='';
  if(tools&&!tools.hidden&&getComputedStyle(tools).display!=='none'){
   const r=tools.getBoundingClientRect(),right=bar.getBoundingClientRect().right-vr.left,beside=r.right-vr.left+12;
   if(r.width>0&&right-beside>=MIN_TRACK)left=beside+'px';
   else if(r.width>0){left=(r.left-vr.left)+'px';bottom=(vr.bottom-r.top+10)+'px';}
  }
  if(placed===left+'|'+bottom)return;
  placed=left+'|'+bottom;bar.style.left=left;bar.style.bottom=bottom;
 }
 function sync(force){
  const i=engine.info(),animated=i.clips>0&&i.duration>0;
  if(state.project?.id!==lastProject){lastProject=state.project?.id;mode=modes.get(lastProject)||'dynamic';
   for(const b of modeBox.querySelectorAll('[data-anim]'))b.classList.toggle('active',b.dataset.anim===mode);}
  const m=typeof model!=='undefined'?model:null;
  if(m!==lastModel||force){lastModel=m;keys=animated?keyTimes():[];renderKeys();setPeekSource(i.videoPath);}
  modeBox.hidden=!animated;
  bar.hidden=!animated||mode!=='dynamic';
  if(bar.hidden){chip.hidden=true;return;}
  placeBar();
  const p=i.duration?i.time/i.duration*100:0;
  fill.style.width=p+'%';head.style.left=p+'%';
  timeText.textContent=fmt(i.time)+' / '+fmt(i.duration);
  track.setAttribute('aria-valuemax',i.duration.toFixed(2));track.setAttribute('aria-valuenow',i.time.toFixed(2));
  if(shownPlaying!==i.playing){shownPlaying=i.playing;play.innerHTML=i.playing?ICON.pause:ICON.play;play.setAttribute('aria-label',i.playing?'暂停':'播放');}
  for(const k of keysBox.children)k.classList.toggle('passed',parseFloat(k.style.left)<=p+.01);
  chip.hidden=i.playing||i.time<=0;
  if(!chip.hidden)chip.textContent='修改会针对 '+fmt(i.time)+' 这一刻';
 }
 (function loop(){sync(false);requestAnimationFrame(loop);})();
 window.poohTimeline={setMode,mode:()=>mode};
})();
