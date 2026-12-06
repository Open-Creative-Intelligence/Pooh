/* The timeline of the director: a ruler, the film as shots, the original picture and its sound, on one time axis.
   Drag an edge to trim, S splits, Delete removes, drop a card of the shot library on a shot to swap it. Pictures are drawn
   a few at a time while nothing plays. Edits go through the stage, so undo and saving are the same as everywhere else. */
'use strict';
(()=>{
 const S=window.PoohPrevisStage,K=window.PoohCuts,shot=window.poohShotMode,stage=window.poohStage,lib=window.poohLibrary,$=id=>document.getElementById(id);
 if(!S||!K||!shot||!stage||!lib||window.poohCuts)return;
 const el=(t,c,x)=>{const e=document.createElement(t);if(c)e.className=c;if(x!==undefined)e.textContent=x;return e;},bar=$('shot-timeline'),host=bar.parentNode;
 const on=()=>shot.active()&&document.body.classList.contains('director-simple')&&stage.ready();
 const keep=()=>stage.drafting()?Promise.resolve():stage.save().catch(e=>shot.say(e.message,e.action));
 const change=(work,text)=>{let done=true;stage.edit(()=>{if(work()===false){done=false;return false;}});if(!done)return false;keep();if(text)shot.say(text,()=>{stage.undo();return keep();});return true;};
 const box=el('div');box.id='cut-track';box.hidden=true;box.tabIndex=0;box.setAttribute('role','group');box.setAttribute('aria-label','剪辑时间轴');
 box.innerHTML='<div class="cut-tools"><button type="button" data-cut="split" title="在播放头把镜头切成两段（S）">分割</button><button type="button" data-cut="remove" title="删掉选中的镜头，时间并给前一个镜头（Delete）">删除镜头</button><button type="button" data-cut="undo" title="撤销（Ctrl+Z）">撤销</button><span></span><button type="button" data-cut="fit" title="看整条片子">适应</button></div><div class="cut-body"><div class="cut-ruler" role="slider" tabindex="0" aria-label="镜头时间" aria-valuemin="0"></div><div class="cut-film"></div><div class="cut-source"><canvas></canvas></div><div class="cut-sound"><canvas></canvas></div><em></em></div>';
 host.append(box);
 const q=s=>box.querySelector(s),body=q('.cut-body'),ruler=q('.cut-ruler'),film=q('.cut-film'),source=q('.cut-source'),sound=q('.cut-sound'),head=q('em'),note=q('.cut-tools span');
 const end=()=>Math.max(S.filmEnd(stage.doc),.1),full=()=>Math.max(end(),engine().duration||0,1)+.5,engine=()=>window.spatialSceneAnimation?.info?.()||{};
 let view=null,picked=-1,drag=null,lastKey='',pid=null;
 const range=()=>view||[0,full()],width=()=>Math.max(1,body.clientWidth),x=t=>(t-range()[0])/(range()[1]-range()[0])*width(),time=px=>{const r=body.getBoundingClientRect(),[a,b]=range();return Math.max(0,Math.min(full(),a+(px-r.left)/Math.max(1,r.width)*(b-a)));};
 const cam=id=>stage.doc.cameras.findIndex(c=>c.id===id);
 const points=skip=>[shot.info().t,end(),engine().duration||0,...stage.doc.cuts.map(c=>c.t).filter((_,i)=>i!==skip),...K.ticks(...range(),width()).times];

 // ---------------------------------------------------------------- pictures of the shots, a few at a time
 const cache=new Map();let queue=[],busy=0;
 function picture(camera,t,canvas){
  const c=stage.doc.cameras.find(k=>k.id===camera);if(!c)return;const key=[pid,model?.uuid,camera,t.toFixed(1),JSON.stringify(c).length,hash(JSON.stringify([c,stage.doc.actors,stage.doc.props,stage.doc.set]))].join('|'),hit=cache.get(key);
  if(hit){canvas.getContext('2d').drawImage(hit,0,0,canvas.width,canvas.height);return;}
  queue.push({key,camera,t,canvas});
 }
 const hash=s=>{let h=0;for(let i=0;i<s.length;i++)h=h*31+s.charCodeAt(i)|0;return h;};
 function work(){
  busy=0;const i=shot.info();if(!on()||i.playing||i.exporting||drag)return;queue=queue.filter(j=>j.canvas.isConnected);const j=queue.shift();if(!j)return;
  try{const pose=shot.poseOf(j.camera,j.t);if(pose){const c=document.createElement('canvas');c.width=lib.size[0];c.height=lib.size[1];lib.paint(pose,c,j.t);cache.set(j.key,c);if(cache.size>200)cache.delete(cache.keys().next().value);if(j.canvas.isConnected)j.canvas.getContext('2d').drawImage(c,0,0,j.canvas.width,j.canvas.height);}}catch(e){console.warn(e);}
  if(queue.length)busy=setTimeout(work,40);
 }

 // ---------------------------------------------------------------- the original: one picture about every 80 px, from its own video
 const frames=document.createElement('video');frames.muted=true;frames.playsInline=true;frames.preload='auto';let src='',stripKey='',stripRun=0;
 const waits=(target,name,ms=4000)=>new Promise((ok,no)=>{const t=setTimeout(()=>{off();no(Error(name));},ms),off=()=>{clearTimeout(t);target.removeEventListener(name,yes);target.removeEventListener('error',bad);},yes=()=>{off();ok();},bad=()=>{off();no(Error('video'));};target.addEventListener(name,yes);target.addEventListener('error',bad);});
 async function strip(){
  const i=engine();source.hidden=!i.videoPath;if(source.hidden)return;const url=assetURL(i.videoPath),[a,b]=range(),w=Math.round(width()),key=[url,a.toFixed(2),b.toFixed(2),w].join('|');if(key===stripKey)return;stripKey=key;const run=++stripRun;
  const canvas=source.firstChild,dpr=Math.min(2,devicePixelRatio||1),h=28,n=Math.max(1,Math.ceil(w/Math.max(50,h*16/9)));
  try{
   if(src!==url){src=url;frames.src=url;if(frames.readyState<1)await waits(frames,'loadedmetadata',15000);}
   if(run!==stripRun)return;canvas.width=w*dpr;canvas.height=h*dpr;const g=canvas.getContext('2d'),cell=w/n*dpr;g.fillStyle='#101014';g.fillRect(0,0,canvas.width,canvas.height);
   for(let k=0;k<n;k++){
    const t=(i.videoOrigin||0)+a+(k+.5)/n*(b-a);if(t>frames.duration)break;if(Math.abs(frames.currentTime-t)>.01){const done=waits(frames,'seeked');frames.currentTime=t;await done;}else if(frames.readyState<2)await waits(frames,'loadeddata');
    if(run!==stripRun)return;const vw=frames.videoWidth,vh=frames.videoHeight,s=Math.max(cell/vw,canvas.height/vh),sw=cell/s,sh=canvas.height/s;g.drawImage(frames,(vw-sw)/2,(vh-sh)/2,sw,sh,k*cell,0,cell+1,canvas.height);
   }
  }catch(e){if(run===stripRun)stripKey='';console.warn('timeline pictures',e.message);}
 }

 // ---------------------------------------------------------------- the sound as a shape
 let wave=null,waveFor='';
 async function listen(){
  const i=engine(),has=!!window.poohSound?.has(),url=has&&i.videoPath?assetURL(i.videoPath):'';sound.hidden=!url||waveFor!==url||!wave;if(!url||waveFor===url)return;waveFor=url;wave=null;
  try{const r=await fetch(url);if(!r.ok||+r.headers.get('content-length')>120e6)return;const d=await new OfflineAudioContext(1,1,22050).decodeAudioData(await r.arrayBuffer());if(waveFor!==url)return;wave={seconds:d.duration,data:K.peaks(d.getChannelData(0),4000)};sound.hidden=false;lastKey='';}catch(e){console.warn('timeline sound',e.message);}
 }
 function drawWave(){
  if(!wave||sound.hidden)return;const c=sound.firstChild,w=Math.round(width()),h=20,dpr=Math.min(2,devicePixelRatio||1),[a,b]=range(),o=engine().videoOrigin||0;c.width=w*dpr;c.height=h*dpr;const g=c.getContext('2d');g.scale(dpr,dpr);g.fillStyle='rgba(168,158,255,.55)';
  for(let k=0;k<w;k+=2){const t=o+a+k/w*(b-a),v=wave.data[Math.floor(t/wave.seconds*wave.data.length)]||0,y=Math.max(.5,v*h*.95);g.fillRect(k,(h-y)/2,1.4,y);}
 }

 // ---------------------------------------------------------------- drawing the track
 function render(){
  const doc=stage.doc,[a,b]=range(),w=width(),marks=K.ticks(a,b,w);
  ruler.replaceChildren(...marks.times.map(t=>{const i=el('i','',marks.step<1?t.toFixed(1):String(t));i.dataset.noI18n='';i.style.left=x(t)+'px';return i;}));ruler.setAttribute('aria-valuemax',full().toFixed(1));
  film.replaceChildren();queue=[];const list=K.blocks(doc.cuts,end());
  if(!list.length)film.append(el('p','',doc.cameras.length?'把镜头库里的镜头拖到这里，就有了第一段':'还没有镜头。在右边说一句，镜头会出现在这里'));
  list.forEach(k=>{
   const n=cam(k.camera),c=doc.cameras[n],e=el('div','cut-block'),left=x(k.start),wide=Math.max(2,x(k.end)-left);e.dataset.i=k.i;e.style.left=left+'px';e.style.width=wide+'px';e.style.setProperty('--c',S.COLORS[Math.max(0,n)%S.COLORS.length]);e.setAttribute('aria-selected',String(k.i===picked));e.title=(c?.name||'')+' · '+k.start.toFixed(1)+'–'+k.end.toFixed(1)+' s';
   const shown=Math.max(1,Math.min(24,Math.ceil(wide/71)));for(let p=0;p<shown;p++){const v=el('canvas');v.width=176;v.height=99;v.style.left=p*71+'px';e.append(v);picture(k.camera,Math.round((k.start+Math.min(k.end-k.start-.02,(p*71+35)/wide*(k.end-k.start)))*10)/10,v);}
   const name=el('b','',(k.i+1)+' '+(c?.name||''));name.dataset.noI18n='';const s=el('small','',(k.end-k.start).toFixed(1)+' s');s.dataset.noI18n='';e.append(name,s);film.append(e);
  });
  list.forEach(k=>{const h=el('button','cut-edge');h.type='button';h.tabIndex=-1;h.dataset.edge=k.i+1;h.style.left=x(k.end)+'px';h.setAttribute('aria-label',(k.i+1===list.length?'片尾 ':'切点 ')+k.end.toFixed(1)+' 秒');film.append(h);});
  const i=picked>=0?list[picked]:null;q('[data-cut=remove]').disabled=!i||list.length<2;q('[data-cut=split]').disabled=!list.length;q('[data-cut=fit]').hidden=!view;
  note.textContent=i?(i.i+1)+' · '+(doc.cameras[cam(i.camera)]?.name||'')+' · '+(i.end-i.start).toFixed(1)+' s':'';note.dataset.noI18n='';
  drawWave();strip();clearTimeout(busy);busy=setTimeout(work,60);
 }
 function place(){
  const h=host.getBoundingClientRect(),r=bar.getBoundingClientRect();box.style.left=r.left-h.left+'px';box.style.width=r.width+'px';box.style.bottom=h.bottom-r.top+6+'px';
 }
 function tick(){
  const show=on()&&!bar.hidden;if(box.hidden===show){box.hidden=!show;document.body.classList.toggle('cuts-on',show);lastKey='';if(!show){host.style.removeProperty('--cuts-h');document.body.classList.remove('cuts-drag');}}
  if(!show)return;if(pid!==state.project?.id){pid=state.project?.id;view=null;picked=-1;cache.clear();stripKey='';}
  const i=shot.info();place();if(picked>=stage.doc.cuts.length)picked=-1;
  if(i.playing&&view&&i.t>view[1]){view=K.pan(view,i.t-view[0],full());}
  const at=x(i.t);head.style.left=at+'px';head.hidden=at<-1||at>width()+1;ruler.setAttribute('aria-valuenow',i.t.toFixed(1));
  if(!i.playing&&!i.exporting)listen();
  const key=[pid,model?.uuid,range().map(v=>v.toFixed(2)),width(),picked,stage.drafting(),JSON.stringify(stage.doc).length,hash(JSON.stringify([stage.doc.cuts,stage.doc.cameras,stage.doc.length])),sound.hidden].join('|');
  if(key!==lastKey&&!i.exporting){lastKey=key;render();}
  host.style.setProperty('--cuts-h',box.offsetHeight+6+'px');
 }
 const base=window.draw;window.draw=function(){const r=base.apply(this,arguments);if(!lib.painting?.())tick();return r;};
 setInterval(tick,200);

 // ---------------------------------------------------------------- editing
 // Scrubbing locates time; only an explicit viewing action changes the camera mode.
 const go=t=>{shot.pause();shot.seek(Math.max(0,t));requestDraw();};
 function pick(i){picked=i;lastKey='';tick();}
 const act={
  split(){const t=shot.info().t;let n=-1;const ok=change(()=>{n=K.split(stage.doc.cuts,end(),t);if(n<0)return false;});if(!ok)return shot.say('播放头要在一个镜头中间，离两头至少 0.1 秒');shot.setFilm(true);pick(n);shot.say('已在 '+(Math.round(t*10)/10).toFixed(1)+' s 分割，把镜头库的镜头拖上来就换掉',()=>{stage.undo();return keep();});},
  remove(){const i=picked;if(i<0)return;const name=stage.doc.cameras[cam(stage.doc.cuts[i]?.camera)]?.name||'';if(change(()=>K.remove(stage.doc.cuts,i),'已从成片里拿掉「'+name+'」，镜头还在镜头库'))pick(-1);},
  undo(){stage.undo();keep();lastKey='';},fit(){view=null;lastKey='';tick();},
 };
 q('.cut-tools').onclick=e=>{const a=e.target.closest('[data-cut]')?.dataset.cut;if(a)act[a]();};
 body.addEventListener('pointerdown',e=>{
  if(e.button!==0)return;e.preventDefault();box.focus({preventScroll:true});shot.pause();window.poohSelect?.clear();
  const edge=e.target.closest('.cut-edge'),block=e.target.closest('.cut-block');
  if(edge){const i=+edge.dataset.edge;drag={edge:i,moved:false,was:JSON.stringify(stage.doc)};document.body.classList.add('cuts-drag');go(i<stage.doc.cuts.length?stage.doc.cuts[i].t:Math.max(0,end()-.02));}
  else{drag={scrub:true};if(block)pick(+block.dataset.i);else if(!e.target.closest('.cut-ruler'))pick(-1);go(time(e.clientX));}
  body.setPointerCapture(e.pointerId);
 });
 body.addEventListener('pointermove',e=>{
  if(!drag)return;let t=time(e.clientX);if(drag.scrub)return go(t);
  const i=drag.edge,reach=e.altKey?0:8*(range()[1]-range()[0])/width(),last=i===stage.doc.cuts.length;if(reach)t=K.snap(t,points(i).filter(p=>Math.abs(p-shot.info().t)>1e-6||!drag.moved),reach);
  t=K.clampEdge(stage.doc.cuts,i,t,S.cameraTimeLimit(stage.doc));if(last){if(t===stage.doc.length||t===end())return;drag.next=t;preview(i,t,e);}else if(t!==stage.doc.cuts[i].t||drag.next!==undefined){drag.next=t;preview(i,t,e);}
 });
 // While dragging only the two blocks and the picture move; the play itself changes once, on release.
 function preview(i,t){
  drag.moved=true;const bs=film.querySelectorAll('.cut-block'),l=bs[i-1],r=bs[i],h=film.querySelector('[data-edge="'+i+'"]');const at=x(t);
  if(l){l.style.width=Math.max(2,at-parseFloat(l.style.left))+'px';l.querySelector('small').textContent=(t-stage.doc.cuts[i-1].t).toFixed(1)+' s';}
  if(r){const e=x(stage.doc.cuts[i+1]?.t??end());r.style.left=at+'px';r.style.width=Math.max(2,e-at)+'px';r.querySelector('small').textContent=((stage.doc.cuts[i+1]?.t??end())-t).toFixed(1)+' s';}
  if(h)h.style.left=at+'px';note.textContent=t.toFixed(1)+' s';shot.seek(r?t:Math.max(0,t-.02));
 }
 function drop(){
  const d=drag;drag=null;document.body.classList.remove('cuts-drag');if(!d||d.edge===undefined||!d.moved||d.next===undefined){lastKey='';return tick();}
  change(()=>{if(d.edge===stage.doc.cuts.length)stage.doc.length=d.next;else S.moveCut(stage.doc,d.edge,d.next);});lastKey='';tick();
 }
 body.addEventListener('pointerup',drop);body.addEventListener('pointercancel',()=>{drag=null;document.body.classList.remove('cuts-drag');lastKey='';tick();});
 body.addEventListener('wheel',e=>{e.preventDefault();e.stopPropagation();const r=range();if(e.shiftKey||Math.abs(e.deltaX)>Math.abs(e.deltaY)){if(view)view=K.pan(view,(e.deltaX||e.deltaY)/width()*(r[1]-r[0]),full());}else{const z=K.zoom(r,Math.exp(Math.max(-60,Math.min(60,e.deltaY))*.006),time(e.clientX),full());view=z[1]-z[0]>=full()-.01?null:z;}tick();},{passive:false});
 // A card of the library dropped on a shot swaps it.
 const isCard=e=>[...e.dataTransfer?.types||[]].includes('application/x-pooh-camera');
 body.addEventListener('dragover',e=>{if(!isCard(e))return;e.preventDefault();e.dataTransfer.dropEffect='copy';const b=K.blockAt(stage.doc.cuts,end(),time(e.clientX));for(const k of film.querySelectorAll('.cut-block'))k.classList.toggle('cut-over',!!b&&+k.dataset.i===b.i);});
 body.addEventListener('dragleave',e=>{if(!body.contains(e.relatedTarget))for(const k of film.querySelectorAll('.cut-over'))k.classList.remove('cut-over');});
 body.addEventListener('drop',e=>{
  if(!isCard(e))return;e.preventDefault();const id=e.dataTransfer.getData('application/x-pooh-camera'),n=cam(id),b=K.blockAt(stage.doc.cuts,end(),time(e.clientX));for(const k of film.querySelectorAll('.cut-over'))k.classList.remove('cut-over');if(n<0)return;const name=stage.doc.cameras[n].name;
  const done=b?change(()=>K.replace(stage.doc.cuts,b.i,id),'第 '+(b.i+1)+' 个镜头换成「'+name+'」'):change(()=>{stage.doc.cuts=[{t:0,camera:id}];},'成片从「'+name+'」开始');if(done){shot.setFilm(true);pick(b?b.i:0);go(Math.max(b?b.start:0,Math.min(shot.info().t,b?b.end-.05:0)));}
 });
 window.addEventListener('keydown',e=>{
  if(!on()||e.defaultPrevented||e.target.closest?.('input,textarea,select,[contenteditable],dialog')||document.querySelector('dialog[open]'))return;const own=box.contains(document.activeElement),plain=!e.ctrlKey&&!e.metaKey&&!e.altKey,take=()=>{e.preventDefault();e.stopImmediatePropagation();};
  if((e.ctrlKey||e.metaKey)&&!e.shiftKey&&!e.altKey&&e.key.toLowerCase()==='z'&&stage.canUndo()){take();return act.undo();}
  if(plain&&e.key.toLowerCase()==='s'&&stage.doc.cuts.length){take();return act.split();}
  if(!own||!plain)return;
  if((e.key==='Delete'||e.key==='Backspace')&&picked>=0){take();return act.remove();}
  if(e.key==='ArrowLeft'||e.key==='ArrowRight'){take();return go(Math.min(full(),shot.info().t+(e.key==='ArrowLeft'?-1:1)*(e.shiftKey?1:1/24)));}
  if(e.key==='ArrowUp'||e.key==='ArrowDown'){take();const t=shot.info().t,c=[...stage.doc.cuts.map(k=>k.t),end()];return go(e.key==='ArrowUp'?c.filter(v=>v<t-.01).pop()??0:c.find(v=>v>t+.01)??end());}
  if(e.key==='Escape'&&picked>=0){take();pick(-1);}
 },true);
 window.poohCuts={showTime(start,end){if(start<range()[0]||end>range()[1])view=null;lastKey='';tick();},refresh(){lastKey='';tick();},info:()=>({shown:!box.hidden,picked,view:range(),blocks:film.querySelectorAll('.cut-block').length,source:!source.hidden,sound:!sound.hidden,queue:queue.length})};
})();
