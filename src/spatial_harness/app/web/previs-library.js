/* Shot library and source image in the director. The library shows a thumbnail for each camera. Click one to
   look, use it as the film, put it in from the playhead, or delete it. The original box shows the source video and the
   set from the source camera at the same moment, and can add that camera to the library. Pictures are drawn off screen
   at the playhead; nothing here calls a model. */
'use strict';
(()=>{
 const S=window.PoohPrevisStage,C=window.PoohStudioCore,shot=window.poohShotMode,stage=window.poohStage,tools=window.poohSceneTools,$=id=>document.getElementById(id);
 if(!S||!shot||!stage||!window.poohDirector||window.poohLibrary)return;
 const el=(t,c,x)=>{const e=document.createElement(t);if(c)e.className=c;if(x!==undefined)e.textContent=x;return e;},engine=()=>window.spatialSceneAnimation,on=()=>shot.active()&&document.body.classList.contains('director-on'),host=$('shot-timeline').parentNode;
 const keep=()=>stage.drafting()?Promise.resolve():stage.save().catch(e=>shot.say(e.message,e.action)),change=(work,text)=>{stage.edit(work);keep();if(text)shot.say(text,()=>{stage.undo();return keep();});};

 // ---------------------------------------------------------------- library
 let open=true,key='',timer=0;try{open=localStorage.getItem('pooh-library')!=='closed';}catch{}
 const strip=el('div');strip.id='shot-library';strip.hidden=true;strip.setAttribute('aria-label','镜头库');host.append(strip);
 const toggle=el('button','','镜头库');toggle.type='button';toggle.id='director-library';$('director-undo').before(toggle);toggle.onclick=()=>{open=!open;try{localStorage.setItem('pooh-library',open?'open':'closed');}catch{}key='';draw_();requestDraw();};
 const W=176,H=99,target_=new THREE.WebGLRenderTarget(W,H);target_.texture.encoding=renderer.outputEncoding;const cam=new THREE.PerspectiveCamera(40,W/H,.01,1e4),bytes=new Uint8Array(W*H*4);
 function paint(pose,canvas,matrix=null,at=shot.info().t,clay=false){
  shot.applyPose(cam,pose,W/H);if(matrix){cam.projectionMatrix.copy(matrix);cam.projectionMatrixInverse.copy(matrix).invert();}cam.updateMatrixWorld(true);
  const was=renderer.getRenderTarget(),color=renderer.getClearColor(new THREE.Color()),alpha=renderer.getClearAlpha(),test=renderer.getScissorTest(),vp=renderer.getViewport(new THREE.Vector4());
  try{renderer.setScissorTest(false);renderer.setRenderTarget(target_);renderer.setClearColor(clay?0x303030:0x1b1b20,1);renderer.clear();stage.frame(at,()=>stage.without(pose.pov,()=>tools.renderShot(renderer,cam,clay)),pose);renderer.readRenderTargetPixels(target_,0,0,W,H,bytes);}
  finally{renderer.setRenderTarget(was);renderer.setClearColor(color,alpha);renderer.setScissorTest(test);renderer.setViewport(vp);}
  const g=canvas.getContext('2d'),im=g.createImageData(W,H);for(let y=0;y<H;y++)im.data.set(bytes.subarray((H-1-y)*W*4,(H-y)*W*4),y*W*4);g.putImageData(im,0,0);
  if(pose.intr){
   const b=SpatialAnimation.fitSourceFrame(pose.intr,0,0,W,H);
   g.drawImage(canvas,0,0,W,H,b.left,b.top,b.width,b.height);
   g.fillStyle='#1b1b20';
   for(const [x,y,w,h] of [[0,0,b.left,H],[b.left+b.width,0,b.left,H],[0,0,W,b.top],[0,b.top+b.height,W,b.top]])g.fillRect(x,y,w,h);
  }
 }
 function draw_(){
  const show=on()&&open&&stage.ready()&&!$('stage-lanes')?.offsetHeight;strip.hidden=!show;toggle.setAttribute('aria-pressed',String(open));if(!show)return;
  strip.replaceChildren();if(window.poohFilms?.fill(strip))return;const doc=stage.doc,end=S.filmEnd(doc);
  if(!doc.cameras.length){strip.append(el('p','library-empty','还没有镜头。说一句就会有，新镜头都会放进这里。'));return;}
  doc.cameras.forEach((c,i)=>{
   const card=el('div','library-card');card.dataset.camera=c.id;card.draggable=true;card.title='拖到时间轴上就换上这个镜头';card.ondragstart=e=>{e.dataTransfer.setData('application/x-pooh-camera',c.id);e.dataTransfer.effectAllowed='copy';};card.setAttribute('aria-current',String(c.id===shot.activeCamera()));const pic=el('canvas');pic.width=W;pic.height=H;const look=el('button','library-look');look.type='button';look.title='看这个镜头';look.append(pic);look.onclick=()=>{shot.setActive(c.id);window.poohSelect?.clear();draw_();};
   const name=el('b','',c.name);name.dataset.noI18n='';name.style.setProperty('--c',S.COLORS[i%S.COLORS.length]);const used=doc.cuts.map((k,n)=>[k,doc.cuts[n+1]?.t??end]).filter(([k])=>k.camera===c.id),time=el('small','',used.length?used.map(([k,b])=>k.t.toFixed(1)+'–'+b.toFixed(1)+' s').join('、'):'没用在成片里');
   const bar=el('div','library-bar'),all=el('button','','做成片'),here=el('button','','从这里切'),del=el('button','','删除');for(const b of [all,here,del])b.type='button';all.title='整条片子只用这个镜头';here.title='从现在的时间起用这个镜头';
   all.onclick=()=>change(()=>{doc_().cuts=[{t:0,camera:c.id}];},'成片改为「'+c.name+'」');here.onclick=()=>change(()=>{S.cutAt(doc_(),shot.info().t,c.id);},'从 '+shot.info().t.toFixed(1)+' s 切到「'+c.name+'」');del.onclick=()=>shot.deleteCamera(c.id);
   bar.append(all,here,del);card.append(look,name,time,bar);strip.append(card);const pose=shot.poseOf(c.id,shot.info().t);if(pose)try{paint(pose,pic);}catch(e){console.warn(e);}
  });
 }
 const doc_=()=>stage.doc;
 // Redrawn a moment after the play, the time or the selection stops changing; never while playing or exporting.
 function watch(){
  if(!on()){strip.hidden=true;key='';return;}
  const i=shot.info();if(i.playing||i.exporting)return;const now=[open,!!$('stage-lanes')?.offsetHeight,i.lookThrough,stage.drafting(),shot.activeCamera(),i.t.toFixed(2),model?.uuid,JSON.stringify(stage.doc)].join('|');if(now===key)return;key=now;clearTimeout(timer);timer=setTimeout(draw_,strip.hidden?0:350);
 }

 // ---------------------------------------------------------------- the original
 let shown=true,mode='video';try{shown=localStorage.getItem('pooh-original')!=='closed';}catch{}
 const box=el('div');box.id='source-finder';box.hidden=true;box.innerHTML='<span></span><video muted playsinline preload="auto"></video><canvas></canvas><div class="finder-bar"><button type="button" data-src="video">原视频</button><button type="button" data-src="model">白模</button><button type="button" data-src="add" title="把原片机位加进镜头库">加入镜头库</button><button type="button" data-src="close" aria-label="收起原片">×</button></div>';host.append(box);
 const video=box.querySelector('video'),pic=box.querySelector('canvas');pic.width=W;pic.height=H;
 const again=el('button','','原片');again.type='button';again.dataset.finder='original';again.id='director-original';$('director-undo').before(again);
 const remember=()=>{try{localStorage.setItem('pooh-original',shown?'open':'closed');}catch{}requestDraw();};
 again.addEventListener('click',e=>{e.stopPropagation();shown=!shown;remember();});
 box.querySelector('.finder-bar').onclick=e=>{const b=e.target.closest('[data-src]')?.dataset.src;if(b==='close'){shown=false;remember();}else if(b==='add')add();else if(b){mode=b;lastPic='';requestDraw();}};
 const source=()=>{const i=engine()?.info?.();return {video:i?.videoPath||null,origin:i?.videoOrigin||0,frames:(tools.evidence?.()||[]).filter(c=>C.validateCamera(c))};};
 /* The source camera as keys of an ordinary camera. */
 function keys(){
  const list=source().frames.filter(f=>f.time>=0&&f.time<=S.MAX_TIME).sort((a,b)=>a.time-b.time),out=[];if(!list.length)return null;const step=Math.max(1,Math.ceil(list.length/50)),u=stage.doc.scale.units,doc=stage.doc,aspect=doc.portrait?9/16:16/9;let last=-1;
  // A cut inside the original stays a cut: the last picture before it is held until just before the first one after it.
  const cutAt=new Set(S.sourceShots(list,u,1e9).slice(1).map(x=>list.indexOf(x.frames[0])));
  const entries=[];list.forEach((f,i)=>{if(cutAt.has(i))entries.push([list[i-1],f.time-.01]);if(i%step&&i!==list.length-1&&!cutAt.has(i))return;entries.push([f,f.time]);});
  entries.slice(0,200).forEach(([f,time])=>{const t=Math.round(time*100)/100;if(t<=last)return;last=t;const d=new THREE.Vector3(0,0,-1).applyQuaternion(new THREE.Quaternion(...f.quaternion));out.push({id:'k'+Math.random().toString(16).slice(2,14),name:'',t,position:f.position.slice(),target:f.position.map((v,k)=>v+d.getComponent(k)*5*u),focal:Math.round(Math.max(8,Math.min(400,C.focalFor(f.fov,aspect)))),ease:'linear',roll:0});});return out;
 }
 /* The original's own shots as cameras of the play, with its cuts: what an empty play starts from (never for a project made from
    pictures, which has no tracked video camera). */
 function locationShots(){
  const byShot=new Map(),cuts=[];
  for(const f of engine()?.cameraEvidence()||[]){
   if(!Number.isInteger(f.source_shot))continue;
   const id='location-shot-'+f.source_shot;
   if(!byShot.has(id)){byShot.set(id,{id,name:'原片镜头 '+f.source_shot,keys:[],follow:null});cuts.push({t:f.shot_start,camera:id});}
   const c=f.calibration,m=c.world_to_camera,position=[0,1,2].map(k=>-(m[0][k]*m[0][3]+m[1][k]*m[1][3]+m[2][k]*m[2][3]));
   const forward=new THREE.Vector3(...m[2].slice(0,3)),right=forward.clone().cross(new THREE.Vector3(0,1,0));
   if(right.length()<1e-8)right.copy(forward).cross(new THREE.Vector3(0,0,1));
   right.normalize();const up=right.clone().cross(forward),axis=new THREE.Vector3(...m[0].slice(0,3));
   byShot.get(id).keys.push({id:'frame-'+f.frame_index,name:f.clip_time_seconds.toFixed(3)+' s',t:f.clip_time_seconds,
    position,target:position.map((p,k)=>p+5*m[2][k]),roll:Math.atan2(axis.dot(up),axis.dot(right))*180/Math.PI,
    ease:'linear',focal:Math.max(8,Math.min(400,36*c.fy/c.height/(16/9)))});
  }
  return byShot.size?{cameras:[...byShot.values()],cuts}:null;
 }
 function originalShots(){
  if(state.project?.location_verification)return locationShots();
  const shots=S.sourceShots(source().frames,stage.doc.scale.units);if(!shots.length)return null;const u=stage.doc.scale.units,aspect=stage.doc.portrait?9/16:16/9;
  const cams=shots.map((sh,n)=>{const step=Math.max(1,Math.ceil(sh.frames.length/50)),keys=[];let last=-1;
   sh.frames.forEach((f,i)=>{if(i%step&&i!==sh.frames.length-1)return;const t=Math.round(f.time*100)/100;if(t<=last)return;last=t;const d=new THREE.Vector3(0,0,-1).applyQuaternion(new THREE.Quaternion(...f.quaternion));
    keys.push({id:'source-key-'+n+'-'+i,name:'',t,position:f.position.slice(),target:f.position.map((v,k)=>v+d.getComponent(k)*5*u),focal:Math.round(Math.max(8,Math.min(400,C.focalFor(f.fov,aspect)))),ease:'linear',roll:0});});
   return {id:'source-camera-'+n,name:shots.length>1?'原片 镜头 '+(n+1):'原片机位',keys,follow:null};});
  return {cameras:cams,cuts:shots.map((sh,n)=>({t:sh.start,camera:cams[n].id}))};
 }
 // Saved source shots are editable. Only use the calibrated track while the generated
 // keys still describe this camera. Recompute the reference when its evidence changes.
 let referenceFrames,referenceUnits,referencePortrait,referenceShots;
 function originalSample(c,at){
  const located=c?.id.startsWith('location-shot-')&&!!state.project?.location_verification;
  if((!located&&!c?.id.startsWith('source-camera-'))||c.follow)return null;
  const frames=engine()?.cameraEvidence(),doc=stage.doc;
  if(!frames?.length)return null;
  if(frames!==referenceFrames||doc.scale.units!==referenceUnits||doc.portrait!==referencePortrait){
   referenceFrames=frames;referenceUnits=doc.scale.units;referencePortrait=doc.portrait;
   referenceShots=originalShots();
  }
  const index=referenceShots?.cameras.findIndex(ref=>ref.id===c.id);
  if(index==null||index<0)return null;
  const ref=referenceShots.cameras[index];
  if(c.keys.length!==ref.keys.length||!c.keys.every((k,i)=>{
   const r=ref.keys[i];
   return Math.abs(k.t-r.t)<1e-6&&Math.abs(k.focal-r.focal)<1e-6&&k.ease===r.ease&&Math.abs(k.roll-r.roll)<1e-5&&
    k.position.every((v,j)=>Math.abs(v-r.position[j])<1e-8)&&k.target.every((v,j)=>Math.abs(v-r.target[j])<1e-8);
  }))return null;
  if(located){
   const list=frames.filter(f=>'location-shot-'+f.source_shot===c.id);
   const f=list.filter(f=>f.clip_time_seconds<=at).at(-1)||list[0];
   return f?{intr:f.calibration,pose:SpatialAnimation.sourceCameraPose(THREE,f.calibration)}:null;
  }
  const start=referenceShots.cuts[index].t,end=referenceShots.cuts[index+1]?.t;
  const time=at<start?start:end!=null&&at>=end?ref.keys.at(-1).t:at;
  return window.poohSourceCameras?.comparisonCameraAt(time);
 }
 let seededFor='';
 function seed(onLoad=false){
  const id=state.project?.id||'';if((!onLoad&&!on())||!stage.ready()||stage.drafting()||stage.doc.cameras.length||seededFor===id+':'+stage.info().revision)return;
  const o=originalShots();if(!o)return;seededFor=id+':'+stage.info().revision;
  stage.seedSource(o);
 }
 function add(){const k=keys();if(!k)return shot.say('这个项目没有原片机位');change(()=>{const d=stage.doc;if(d.cameras.length>=S.MAX_CAMERAS)throw Error('机位过多');let n='原片机位',i=2;while(d.cameras.some(c=>c.name===n))n='原片机位 '+i++;d.cameras.push({id:'c'+Math.random().toString(16).slice(2,16),name:n,keys:k,follow:null});},'原片机位已加进镜头库');}
 let lastPic='',src='';
 function original(){
  const finder=$('shot-finder'),s=source(),any=s.video||s.frames.length;again.hidden=!any||!on();again.setAttribute('aria-pressed',String(shown));
  const visible=on()&&shown&&any&&!shot.info().lookThrough&&!shot.info().exporting&&!stage.plan();box.hidden=!visible;if(!visible){if(!video.paused)video.pause();return;}
  if(mode==='video'&&!s.video)mode='model';if(mode==='model'&&!s.frames.length&&s.video)mode='video';
  const i=shot.info(),f=finder.hidden?null:finder.getBoundingClientRect(),h=host.getBoundingClientRect(),w=Math.min(300,f?f.width:260),ht=w*9/16,a=shot.freeArea();
  let x=f?f.left-h.left-w-12:a.right-w,y=f?f.bottom-h.top-ht:a.bottom-ht;if(x<a.left){x=f?f.right-h.left-w:x;y=f?f.top-h.top-ht-34:y;}Object.assign(box.style,{left:x+'px',top:y+'px',width:w+'px',height:ht+'px'});
  box.querySelector('span').textContent='原片 · '+i.t.toFixed(1)+' s';for(const b of box.querySelectorAll('[data-src]')){if(b.dataset.src==='video'){b.hidden=!s.video||!s.frames.length;b.setAttribute('aria-pressed',String(mode==='video'));}if(b.dataset.src==='model'){b.hidden=!s.video||!s.frames.length;b.setAttribute('aria-pressed',String(mode==='model'));}if(b.dataset.src==='add')b.hidden=!s.frames.length;}
  video.style.display=mode==='video'?'block':'none';pic.style.display=mode==='model'?'block':'none';
  if(mode==='video'){
   const url=assetURL(s.video);if(src!==url){src=url;video.src=url;}
   const want=s.origin+i.t;if(video.readyState>=1){const inside=want<=video.duration;if(i.playing&&inside){if(video.paused)video.play().catch(()=>{});if(Math.abs(video.currentTime-want)>.3)video.currentTime=want;}else{if(!video.paused)video.pause();if(!video.seeking&&Math.abs(video.currentTime-Math.min(want,video.duration))>.04)video.currentTime=Math.min(want,Math.max(0,video.duration-.01));}}
  }else{
   const k=i.t.toFixed(2)+model?.uuid+JSON.stringify(stage.doc).length;if(k!==lastPic&&!painting){lastPic=k;const sample=window.poohSourceCameras?.comparisonCameraAt(i.t),c=sample?null:engine()?.shotCamera?.();const p=sample?{position:sample.pose.position.toArray(),quaternion:sample.pose.quaternion.toArray(),intr:sample.intr,fov:2*Math.atan(sample.intr.height/(2*sample.intr.fy))*180/Math.PI}:c?{position:c.position.toArray(),quaternion:c.quaternion.toArray(),fov:c.fov||50}:null;if(p){painting=true;try{const render=()=>paint(p,pic,c?.projectionMatrix);if(window.poohBlocks)poohBlocks.without(render);else render();}finally{painting=false;}}}
  }
 }
 let painting=false;video.addEventListener('loadedmetadata',()=>requestDraw());
 const base=window.draw;window.draw=function(){const r=base.apply(this,arguments);if(!painting){original();watch();}return r;};
 setInterval(()=>{if(on()){seed();watch();}else if(!strip.hidden||!box.hidden){strip.hidden=true;box.hidden=true;video.pause();}},500);
 window.poohLibrary={originalSample,keys,seed,originalShots,size:[W,H],paint:(pose,canvas,at,clay=false)=>{painting=true;try{paint(pose,canvas,null,at,clay);}finally{painting=false;}},painting:()=>painting,refresh(){key='';watch();},info:()=>({open,cards:strip.querySelectorAll('.library-card').length,original:!box.hidden,mode,time:video.currentTime})};
})();
