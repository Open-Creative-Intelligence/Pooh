/* Source cameras: where the photos / video were taken, drawn in the scene so designers can check the model
   against them.
   - Static: a small frustum per photo with its thumbnail. Click one to look through it: the view locks to
     that camera (exact intrinsics, letterboxed to the photo) and the photo lies over the model.
   - Dynamic shows the camera path and the camera at the current timeline position, including the
     video frame. Clicking it looks through it while playing or scrubbing.
   Source comparison on the bottom toolbar switches between side-by-side and overlay. Side-by-side uses the paired view
   in scene-animation.js (photo beside the model). Overlay looks through the source camera defined here, with the
   photo or video frame over the model. Only one of them is on at a time.
   Cameras come from work/source-cameras.json (placed by Codex in scene.blend, so always in the model's
   coordinates), or else from the GPU 3D prior's calibrated references / frames. */
'use strict';
(()=>{
 if(window.poohSourceCameras||typeof THREE==='undefined')return;
 const engine=()=>window.spatialSceneAnimation;
 const COLOR=0x2b9d78;
 const group=new THREE.Group();group.name='Pooh source cameras';group.userData.referenceHelper=true;scene.add(group);
 const views=document.getElementById('viewport-views')||document.querySelector('.viewport-panel');

 // The Camera switch sits next to Static and Dynamic and appears when the project has source cameras.
 const toggle=document.createElement('div');toggle.id='source-camera-toggle';toggle.className='view-switches';toggle.hidden=true;
 toggle.innerHTML='<button type="button" aria-pressed="true" title="显示拍摄机位">相机</button>';views.append(toggle);
 const toggleButton=toggle.querySelector('button');
 let shown=true;try{shown=localStorage.getItem('pooh-show-cameras')!=='0';}catch{}
 toggleButton.onclick=()=>{shown=!shown;try{localStorage.setItem('pooh-show-cameras',shown?'1':'0');}catch{}sync(true);draw();};

 // Look-through bar + photo overlay.
 const overlay=document.createElement('div');overlay.id='source-view';overlay.hidden=true;
 overlay.innerHTML='<img alt=""><canvas></canvas>';viewport.append(overlay);
 const overlayImg=overlay.querySelector('img'),overlayCanvas=overlay.querySelector('canvas'),overlayCtx=overlayCanvas.getContext('2d');
 const bar=document.createElement('div');bar.id='source-view-bar';bar.hidden=true;bar.setAttribute('role','toolbar');
 bar.innerHTML='<button type="button" class="sv-prev" aria-label="上一个机位">‹</button><span class="sv-name"></span><button type="button" class="sv-next" aria-label="下一个机位">›</button>'+
  '<label>原图<input type="range" min="0" max="100" value="50" aria-label="原图透明度"></label><button type="button" class="sv-exit">退出</button>';
 viewport.append(bar);
 const barName=bar.querySelector('.sv-name'),opacity=bar.querySelector('input'),prev=bar.querySelector('.sv-prev'),next=bar.querySelector('.sv-next');
 try{opacity.value=localStorage.getItem('pooh-source-opacity')||'50';}catch{}
 opacity.oninput=()=>{overlay.style.opacity=opacity.value/100;try{localStorage.setItem('pooh-source-opacity',opacity.value);}catch{}};overlay.style.opacity=opacity.value/100;

 // The side-by-side and overlay switch appears during source comparison when a source camera exists. It sits above
 // the model pane in side-by-side view and in the camera view bar in overlay mode.
 const modeSwitch=document.createElement('div');modeSwitch.id='compare-switch';modeSwitch.hidden=true;
 modeSwitch.setAttribute('role','group');modeSwitch.setAttribute('aria-label','对照方式');
 modeSwitch.innerHTML='<button type="button" data-compare="side" title="原图和模型左右并排">并排</button><button type="button" data-compare="overlay" title="从原图机位看，原图叠在模型上，可调透明度">叠加</button>';
 viewport.append(modeSwitch);
 let compareMode='side';try{if(localStorage.getItem('pooh-compare-mode')==='overlay')compareMode='overlay';}catch{}
 modeSwitch.addEventListener('click',e=>{const b=e.target.closest('[data-compare]');if(b)setCompare(true,b.dataset.compare);});

 let comparing=false,before=null,leaving=null,loadedFor=null,request=0,statics=[],track=null,looking=null,tween=null,lastModel=null,dynamicShown=false,hovered=null;
 const video=document.createElement('video');video.muted=true;video.playsInline=true;video.preload='auto';
 let videoURL=null;

 // ---- data -----------------------------------------------------------------------------------------
 function poseFromMatrix(rows){const m=new THREE.Matrix4().set(...rows.flat()),position=new THREE.Vector3(),quaternion=new THREE.Quaternion(),s=new THREE.Vector3();m.decompose(position,quaternion,s);return {position,quaternion};}
 function intr(c){return {width:c.width,height:c.height,fx:c.fx,fy:c.fy,cx:c.cx,cy:c.cy};}
 const validIntr=c=>[c.width,c.height,c.fx,c.fy].every(v=>Number.isFinite(v)&&v>0)&&[c.cx,c.cy].every(Number.isFinite);
 function modelPath(){return state.preview?.candidate||state.project?.model||null;}
 async function fetchSidecar(path){
  if(!path||!/(^|\/)scene\.glb$/.test(path))return null;
  const response=await fetch(assetURL(path.replace(/scene\.glb$/,'source-cameras.json')));
  if(!response.ok)return null;
  const data=await response.json();return data?.schema==='pooh-source-cameras-v1'?data:null;
 }
 let cameraProject=null,cameraModelPath=null;
 async function load(){
  const id=++request,project=state.project;statics=[];track=null;clearLooking('none');
  cameraProject=project?.id;cameraModelPath=modelPath();
  if(!project){rebuild();return;}
  let data=null;try{data=await fetchSidecar(cameraModelPath);}catch{}
  if(id!==request)return;
  if(data){
   statics=(data.images||[]).filter(c=>validIntr(c)&&/^evidence\//.test(c.image)).map((c,i)=>({label:'照片 '+(i+1),pose:poseFromMatrix(c.camera_to_world),intr:intr(c),image:assetURL(c.image)}));
   const frames=(data.video?.frames||[]).filter(validIntr);
   if(frames.length)track={estimated:false,frames:frames.map(f=>({time:f.time,pose:poseFromMatrix(f.camera_to_world),intr:intr(f)}))};
  }else{
   const evidence=engine()?.cameraEvidence?.()||[];
   const video=window.SpatialAnimation&&engine()?.info().videoPath;
   if(evidence.length&&video)track={estimated:true,frames:evidence.map(f=>({time:f.clip_time_seconds,pose:SpatialAnimation.sourceCameraPose(THREE,f.calibration),intr:intr(f.calibration),step:f.interpolation==='step'}))};
   else statics=(project.references||[]).filter(r=>r.calibration&&validIntr(r.calibration)&&r.calibration.world_to_camera).map((r,i)=>({label:r.name||('照片 '+(i+1)),pose:SpatialAnimation.sourceCameraPose(THREE,r.calibration),intr:intr(r.calibration),image:assetURL(r.path)}));
  }
  // A video without photo cameras: a few evenly spaced moments stand in as static cameras.
  if(!statics.length&&track){const f=track.frames,n=Math.min(8,f.length);for(let i=0;i<n;i++){const k=f[Math.round(i*(f.length-1)/Math.max(1,n-1))];statics.push({label:'视频 '+fmtTime(k.time),pose:k.pose,intr:k.intr,videoTime:k.time});}}
  if(statics.length>24){const step=statics.length/24;statics=Array.from({length:24},(_,i)=>statics[Math.floor(i*step)]);}
  const path=engine()?.info().videoPath;const url=path?assetURL(path):null;
  if(url!==videoURL){videoURL=url;if(url)video.src=url;else video.removeAttribute('src');}
  rebuild();draw();
 }
 const fmtTime=t=>{t=Math.max(0,t||0);const m=Math.floor(t/60);return String(m).padStart(2,'0')+':'+(t-m*60).toFixed(1).padStart(4,'0');};

 function trackAt(t){
  const f=track.frames;if(t<=f[0].time)return f[0];if(t>=f[f.length-1].time)return f[f.length-1];
  let lo=0,hi=f.length-1;while(hi-lo>1){const mid=(lo+hi)>>1;if(f[mid].time<=t)lo=mid;else hi=mid;}
  const a=f[lo],b=f[hi];if(a.step)return a;const w=(t-a.time)/Math.max(1e-6,b.time-a.time);
  const calibration={...a.intr};for(const key of ['fx','fy','cx','cy'])calibration[key]+=w*(b.intr[key]-a.intr[key]);
  return {time:t,pose:{position:a.pose.position.clone().lerp(b.pose.position,w),quaternion:a.pose.quaternion.clone().slerp(b.pose.quaternion,w)},intr:calibration};
 }

 // ---- drawing --------------------------------------------------------------------------------------
 const lineMaterial=new THREE.LineBasicMaterial({color:COLOR,transparent:true,opacity:.95,depthTest:true});
 const pathMaterial=new THREE.LineBasicMaterial({color:COLOR,transparent:true,opacity:.55});
 function size(){return Math.max(.06,(typeof span==='number'?span:5)*.022);}
 const bodyMaterial=new THREE.MeshBasicMaterial({color:COLOR}),lensMaterial=new THREE.MeshBasicMaterial({color:0x1d5c4c});
 function frustum(cam,texture){
  const g=new THREE.Group(),d=size(),c=cam.intr;
  const x0=-c.cx/c.fx*d,x1=(c.width-c.cx)/c.fx*d,y0=c.cy/c.fy*d,y1=-(c.height-c.cy)/c.fy*d;
  const corners=[[x0,y0],[x1,y0],[x1,y1],[x0,y1]].map(([x,y])=>new THREE.Vector3(x,y,-d));
  const pts=[];for(const p of corners)pts.push(new THREE.Vector3(),p);for(let i=0;i<4;i++)pts.push(corners[i],corners[(i+1)%4]);
  // a small notch on the top edge marks "up"
  const top=new THREE.Vector3((x0+x1)/2,y0+(y0-y1)*.14,-d);pts.push(corners[0].clone().lerp(corners[1],.4),top,top,corners[0].clone().lerp(corners[1],.6));
  g.add(new THREE.LineSegments(new THREE.BufferGeometry().setFromPoints(pts),lineMaterial));
  const plane=new THREE.Mesh(new THREE.PlaneGeometry(x1-x0,y0-y1),new THREE.MeshBasicMaterial({map:texture||null,color:texture?0xffffff:0xdfeee8,transparent:true,opacity:.92,side:THREE.DoubleSide,depthWrite:false,toneMapped:false}));
  plane.position.set((x0+x1)/2,(y0+y1)/2,-d*.999);plane.userData.sourceCamera=cam;g.add(plane);
  // The camera itself sits where the lines meet: a solid body with its lens pointing at the picture.
  const body=new THREE.Mesh(new THREE.BoxGeometry(d*.42,d*.3,d*.34),bodyMaterial);body.position.z=d*.17;body.userData.sourceCamera=cam;g.add(body);
  const lens=new THREE.Mesh(new THREE.CylinderGeometry(d*.1,d*.12,d*.14,16),lensMaterial);lens.rotation.x=Math.PI/2;lens.position.z=-d*.06;g.add(lens);
  g.position.copy(cam.pose.position);g.quaternion.copy(cam.pose.quaternion);
  g.traverse(o=>{o.userData.referenceHelper=true;o.renderOrder=6;});
  return g;
 }
 function texture(source){
  const t=source instanceof HTMLCanvasElement?new THREE.CanvasTexture(source):new THREE.Texture(source);
  if(THREE.sRGBEncoding&&renderer.outputEncoding===THREE.sRGBEncoding)t.encoding=THREE.sRGBEncoding;
  t.minFilter=THREE.LinearFilter;t.generateMipmaps=false;return t;
 }
 function clearGroup(){for(const o of [...group.children]){group.remove(o);o.traverse(n=>{n.geometry?.dispose();if(n.material&&![lineMaterial,pathMaterial,bodyMaterial,lensMaterial].includes(n.material)){n.material.map?.dispose();n.material.dispose();}});}}
 let thumbQueue=[],current=null,currentCanvas=null,currentTexture=null;
 function rebuild(){
  clearGroup();thumbQueue=[];current=null;currentTexture=null;
  dynamicShown=dynamicMode();
  if(dynamicShown){
   group.add(new THREE.Line(new THREE.BufferGeometry().setFromPoints(track.frames.map(f=>f.pose.position)),pathMaterial));
   currentCanvas=document.createElement('canvas');currentCanvas.width=256;currentCanvas.height=Math.round(256*track.frames[0].intr.height/track.frames[0].intr.width);
   currentTexture=texture(currentCanvas);current=frustum(track.frames[0],currentTexture);group.add(current);
  }else for(const cam of statics){
   if(cam.image){const img=new Image();const t=texture(img);img.onload=()=>{t.needsUpdate=true;draw();};img.src=cam.image;group.add(frustum(cam,t));}
   else{const canvas=document.createElement('canvas');canvas.width=256;canvas.height=Math.round(256*cam.intr.height/cam.intr.width);const t=texture(canvas);group.add(frustum(cam,t));thumbQueue.push({time:cam.videoTime,canvas,texture:t});}
  }
  pumpThumbs();sync(true);
 }
 function dynamicMode(){
  const i=engine()?.info?.();return !!(track&&i&&i.clips>0&&i.duration>0&&window.poohTimeline?.mode()==='dynamic');
 }

 // One hidden video serves all frame grabs, one seek at a time; the dynamic camera's frame wins.
 let seeking=false,wantCurrent=null,shownCurrent=null;
 function grab(time,canvas,done){
  if(!videoURL||video.readyState<1){return false;}
  seeking=true;const origin=engine()?.info().videoOrigin||0;
  const onSeeked=()=>{video.removeEventListener('seeked',onSeeked);try{canvas.getContext('2d').drawImage(video,0,0,canvas.width,canvas.height);}catch{}seeking=false;done();pumpThumbs();};
  video.addEventListener('seeked',onSeeked);video.currentTime=Math.min(video.duration||1e9,Math.max(0,origin+time));return true;
 }
 function pumpThumbs(){
  if(seeking)return;
  if(wantCurrent!==null&&currentTexture){const t=wantCurrent;wantCurrent=null;if(grab(t,currentCanvas,()=>{shownCurrent=t;currentTexture.needsUpdate=true;draw();}))return;wantCurrent=t;return;}
  const job=thumbQueue.shift();if(job&&!grab(job.time,job.canvas,()=>{job.texture.needsUpdate=true;draw();}))thumbQueue.unshift(job);
 }
 video.addEventListener('loadedmetadata',()=>pumpThumbs());

 // ---- looking through a camera ---------------------------------------------------------------------
 // Fit the photo into the part of the viewport that is not covered by the chat panel, the bar or the timeline.
 function letterbox(c){
  const v=viewport.getBoundingClientRect();let left=16,right=v.width-16,top=Math.min(v.height/3,56),bottom=v.height-16;
  for(const id of ['pooh-chat','pooh-timeline']){const el=document.getElementById(id);if(!el||el.hidden||getComputedStyle(el).display==='none')continue;const r=el.getBoundingClientRect();
   if(id==='pooh-chat'&&r.left>v.left+v.width/2)right=Math.min(right,r.left-v.left-16);else if(id==='pooh-timeline'&&r.top>v.top+v.height/2)bottom=Math.min(bottom,r.top-v.top-10);}
  if(right-left<200){left=0;right=v.width;}if(bottom-top<150){top=0;bottom=v.height;}
  return SpatialAnimation.fitSourceFrame(c,left,top,right-left,bottom-top);
 }
 function lookAt(cam,{compare=false}={}){
  if(!cam)return;
  comparing=compare;
  // Source comparison and the source camera view both take over the viewport. Activating either exits the other.
  if(document.body.classList.contains('source-open'))document.getElementById('studio-source')?.click();
  engine()?.releaseCamera?.();window.poohSceneTools?.stopPath?.();
  const from={position:camera.position.clone(),quaternion:camera.quaternion.clone()};
  if(!looking)before={target:target.clone(),yaw,pitch,distance,fov:camera.fov};
  leaving=null;looking=cam;tween={from,start:performance.now()};
  overlay.hidden=true;bar.hidden=false;barName.textContent=cam.label;barName.hidden=!!cam.track;
  const many=!cam.track&&statics.length>1;prev.hidden=next.hidden=!many;
  if(cam.image){overlayCanvas.hidden=true;overlayImg.hidden=false;if(overlayImg.getAttribute('src')!==cam.image)overlayImg.src=cam.image;}
  else{overlayImg.hidden=true;overlayCanvas.hidden=false;overlayCanvas.width=cam.intr.width>cam.intr.height?960:Math.round(960*cam.intr.width/cam.intr.height);overlayCanvas.height=Math.round(overlayCanvas.width*cam.intr.height/cam.intr.width);if(!cam.track)grab(cam.videoTime,overlayCanvas,()=>{});}
  group.visible=false;sync(true);animate();
 }
 function animate(){if(!tween&&!leaving)return;draw();requestAnimationFrame(animate);}
 // The 'back' action returns to the prior view (Exit or Esc). The 'here' action hands the current camera pose to
 // the orbit controls (the user started dragging); 'none' when the scene changed under us.
 function clearLooking(how='back'){
  if(!looking)return;
  if(how==='here'){
   const dir=new THREE.Vector3(0,0,-1).applyQuaternion(camera.quaternion);distance=Math.max(.1,(typeof span==='number'?span:5)*.25);
   target.copy(camera.position).addScaledVector(dir,distance);const delta=camera.position.clone().sub(target);
   yaw=Math.atan2(delta.x,delta.z);pitch=Math.asin(Math.max(-1,Math.min(1,delta.y/distance)));
  }else if(how==='back'&&before){
   leaving={position:camera.position.clone(),quaternion:camera.quaternion.clone(),start:performance.now()};
   target.copy(before.target);yaw=before.yaw;pitch=before.pitch;distance=before.distance;
  }
  if(before)camera.fov=before.fov;before=null;
  looking=null;comparing=false;tween=null;overlay.hidden=true;bar.hidden=true;
  sync(true);draw();animate();
 }
 function step(delta){if(!looking||looking.track)return;const i=statics.indexOf(looking);lookAt(statics[(i+delta+statics.length)%statics.length],{compare:comparing});}
 prev.onclick=()=>step(-1);next.onclick=()=>step(1);bar.querySelector('.sv-exit').onclick=()=>clearLooking('back');

 // ---- Source comparison in side-by-side or overlay view
 const sourceButton=()=>document.getElementById('studio-source');
 const sideOpen=()=>document.body.classList.contains('source-open');
 const compareOn=()=>sideOpen()||comparing;
 // Overlay uses the moving video camera, the photo selected in side-by-side view or the first photo.
 function overlayCamera(){
  if(track)return {track:true,label:'叠加对照',intr:track.frames[0].intr};
  if(!statics.length)return null;
  const select=document.getElementById('source-comparison-select'),ref=(state.project?.references||[]).find(r=>r.id===select?.value);
  const i=ref?statics.findIndex(c=>c.image===assetURL(ref.path)):-1;
  return statics[Math.max(0,i)];
 }
 function comparisonCameraAt(time){
  if(cameraProject!==state.project?.id||cameraModelPath!==modelPath())return null;
  const cam=overlayCamera();
  return cam?.track?trackAt(time):cam;
 }
 function setCompare(on,mode=compareMode){
  if(!on){if(comparing)clearLooking('back');if(sideOpen())sourceButton()?.click();return;}
  if(mode==='overlay'&&!overlayCamera())mode='side';
  compareMode=mode;try{localStorage.setItem('pooh-compare-mode',mode);}catch{}
  if(mode==='overlay'){if(!comparing)lookAt(overlayCamera(),{compare:true});}
  else{if(looking)clearLooking('back');leaving=null;if(!sideOpen())sourceButton()?.click();}
  sync(true);
 }
 function placeSwitch(){
  const pane=document.getElementById('pair-frame'),inBar=comparing&&looking;
  const exportButton=window.spatialVideoDownloads?.compareButton;
  const exportPair=exportButton&&sideOpen()&&!inBar&&!!engine()?.info().videoPath;
  const hasCamera=!!overlayCamera();
  const active=compareOn()&&(hasCamera||exportPair)&&(inBar||(pane&&!pane.hidden));
  modeSwitch.hidden=!active;if(!active)return;
  const shownMode=inBar?'overlay':'side';
  if(exportButton&&exportButton.parentNode!==modeSwitch)modeSwitch.append(exportButton);
  if(exportButton)exportButton.hidden=!exportPair;
  for(const b of modeSwitch.querySelectorAll('[data-compare]')){
   b.hidden=!hasCamera;b.classList.toggle('active',b.dataset.compare===shownMode);
  }
  if(inBar){if(modeSwitch.parentNode!==bar)bar.prepend(modeSwitch);modeSwitch.style.right=modeSwitch.style.top='';return;}
  if(modeSwitch.parentNode!==viewport)viewport.append(modeSwitch);
  const v=viewport.getBoundingClientRect(),r=pane.getBoundingClientRect();
  modeSwitch.style.right=(v.right-r.right)+'px';modeSwitch.style.top=(r.top-v.top-38)+'px';
 }
 document.addEventListener('keydown',e=>{if(!looking||e.target.closest?.('input,textarea,select,[contenteditable]'))return;
  if(e.key==='Escape'){clearLooking('back');e.preventDefault();}else if(!looking.track&&e.key==='['){step(-1);e.preventDefault();}else if(!looking.track&&e.key===']'){step(1);e.preventDefault();}});

 // Called by draw() after the other camera hooks: wins while looking through a source camera.
 function applyCamera(){
  updateDynamic();
  if(leaving){ // draw() has placed the camera from the orbit state: ease from where we were to there
   const k=Math.min(1,(performance.now()-leaving.start)/450),e=k<.5?2*k*k:1-((-2*k+2)**2)/2;
   const to={position:camera.position.clone(),quaternion:camera.quaternion.clone()};
   camera.position.copy(leaving.position).lerp(to.position,e);camera.quaternion.copy(leaving.quaternion).slerp(to.quaternion,e);camera.updateMatrixWorld(true);
   if(k>=1)leaving=null;
  }
  if(!looking)return;
  const t=engine()?.info?.().time||0;
  const cam=looking.track?trackAt(t):looking;
  const c=cam.intr;
  if(tween){
   const k=Math.min(1,(performance.now()-tween.start)/450),e=k<.5?2*k*k:1-((-2*k+2)**2)/2;
   camera.position.copy(tween.from.position).lerp(cam.pose.position,e);camera.quaternion.copy(tween.from.quaternion).slerp(cam.pose.quaternion,e);
   camera.fov=2*Math.atan(c.height/(2*c.fy))*180/Math.PI;camera.aspect=viewport.clientWidth/Math.max(1,viewport.clientHeight);camera.updateProjectionMatrix();camera.updateMatrixWorld(true);
   if(k<1)return;tween=null;
  }
  camera.position.copy(cam.pose.position);camera.quaternion.copy(cam.pose.quaternion);camera.updateMatrixWorld(true);
  const box=letterbox(c);
  renderer.setScissorTest(false);renderer.setViewport(0,0,viewport.clientWidth,viewport.clientHeight);renderer.clear();
  SpatialAnimation.setSourceViewport(renderer,box,viewport.clientHeight);
  camera.aspect=box.width/box.height;
  camera.projectionMatrix.copy(SpatialAnimation.projectionMatrix(THREE,c,camera.near,camera.far));camera.projectionMatrixInverse.copy(camera.projectionMatrix).invert();
  Object.assign(overlay.style,{left:box.left+'px',top:box.top+'px',width:box.width+'px',height:box.height+'px'});overlay.hidden=false;bar.style.left=(box.left+box.width/2)+'px';bar.style.top=(box.top+10)+'px';
  if(looking.track)syncFollowFrame(t);
 }
 let lastFollowGrab=-1;
 function syncFollowFrame(t){
  if(seeking||Math.abs(t-lastFollowGrab)<1/30)return;lastFollowGrab=t;
  grab(t,overlayCanvas,()=>{});
 }
 function updateDynamic(){
  if(!current||!track)return;
  const t=engine()?.info?.().time||0,cam=trackAt(t);
  current.position.copy(cam.pose.position);current.quaternion.copy(cam.pose.quaternion);current.updateMatrixWorld(true);
  if(shownCurrent===null||Math.abs(shownCurrent-t)>1/48){wantCurrent=t;pumpThumbs();}
 }

 // ---- picking --------------------------------------------------------------------------------------
 const ray=new THREE.Raycaster();
 function hitCamera(e){
  if(!group.visible||!group.children.length)return null;
  const r=renderer.domElement.getBoundingClientRect(),p=new THREE.Vector2((e.clientX-r.left)/r.width*2-1,-((e.clientY-r.top)/r.height)*2+1);
  ray.setFromCamera(p,camera);
  const planes=[];group.traverse(o=>{if(o.userData.sourceCamera)planes.push(o);});
  const hit=ray.intersectObjects(planes,false)[0];return hit?.object.userData.sourceCamera||null;
 }
 renderer.domElement.addEventListener('pointerdown',e=>{
  if(looking){if(e.button===0||e.button===2)clearLooking('here');return;}
  const cam=hitCamera(e);if(!cam)return;
  e.stopImmediatePropagation();e.preventDefault();
  if(dynamicShown)setCompare(true,'overlay');else lookAt(cam);
 },true);
 renderer.domElement.addEventListener('pointermove',e=>{
  if(e.buttons||looking)return;const cam=hitCamera(e);if(cam===hovered)return;hovered=cam;
  renderer.domElement.style.cursor=cam?'pointer':'';renderer.domElement.title=cam?(dynamicShown?'点击从原视频镜头看（叠加对照）':cam.label+' · 点击从这里看'):'';
 });

 // ---- state ----------------------------------------------------------------------------------------
 function sync(force){
  const has=statics.length>0||!!track;
  if(toggle.hidden!==!has)toggle.hidden=!has;
  if(toggleButton.getAttribute('aria-pressed')!==String(shown))toggleButton.setAttribute('aria-pressed',String(shown));
  toggleButton.classList.toggle('active',shown);
  // When overlay or side-by-side view looks through a reconstructed source camera, the camera markers
  // would fill the view with their frame; they only make sense from a free 3D view.
  const visible=has&&shown&&!looking&&!engine()?.info?.().following&&!document.body.classList.contains('shot-mode')&&!document.body.classList.contains('layout-mode');
  if(group.visible!==visible){group.visible=visible;requestDraw();}
  placeSwitch();if(force)window.poohToolbar?.sync();
  if(dynamicMode()!==dynamicShown&&!force){if(looking?.track)clearLooking('back');rebuild();draw();}
 }
 (function loop(){
  const m=typeof model!=='undefined'?model:null,key=(state.project?.id||'')+':'+(state.project?.version||'')+':'+(modelPath()||'')+':'+((engine()?.cameraEvidence?.()||[]).length);
  if(m!==lastModel||key!==loadedFor){lastModel=m;loadedFor=key;setTimeout(load,60);}  // after scene-animation loads its cameras
  else sync(false);
  requestAnimationFrame(loop);
 })();
 window.poohSourceCameras={applyCamera,comparisonCameraAt,lookAt:i=>lookAt(statics[i]),exit:()=>clearLooking('back'),info:()=>({statics:statics.length,track:track?track.frames.length:0,looking:looking?.label||null,comparing,dynamic:dynamicShown})};
 window.poohCompare={toggle:()=>setCompare(!compareOn()),set:setCompare,active:compareOn,mode:()=>compareMode};
})();
