/* GLB animation playback is separate from camera/stock-avatar preview. */
(function(root){
 function changesDuringClip(track){
  if(track.times.length<2)return false;
  const values=track.values,stride=track.getValueSize();
  const cubic=track.createInterpolant.isInterpolantFactoryMethodGLTFCubicSpline===true;
  const size=cubic?stride/3:stride,first=cubic?size:0;
  for(let k=0;k<track.times.length;k++){
   const offset=k*stride+first;
   let unchanged=true,opposite=track.ValueTypeName==='quaternion';
   for(let c=0;c<size;c++){
    unchanged=unchanged&&values[offset+c]===values[first+c];
    opposite=opposite&&values[offset+c]===-values[first+c];
    // glTF Hermite tangents can move a joint between identical keyed values.
    if(cubic&&((k>0&&values[offset-size+c]!==0)||(k<track.times.length-1&&values[offset+size+c]!==0)))return true;
   }
   if(!unchanged&&!opposite)return true;
  }
  return false;
 }
 function sameStartingPose(a,b){
  const start=track=>track.createInterpolant.isInterpolantFactoryMethodGLTFCubicSpline?track.getValueSize()/3:0;
  const ai=start(a),bi=start(b),size=ai||a.getValueSize();
  if(size!==(bi||b.getValueSize())||a.ValueTypeName!==b.ValueTypeName)return false;
  let same=true,opposite=a.ValueTypeName==='quaternion';
  for(let c=0;c<size;c++){
   const x=a.values[ai+c],y=b.values[bi+c],tolerance=1e-6*Math.max(1,Math.abs(x),Math.abs(y));
   same=same&&Math.abs(x-y)<=tolerance;
   opposite=opposite&&Math.abs(x+y)<=tolerance;
  }
  return same||opposite;
 }
 function simultaneousClips(THREE,clips){
  // Blender may export one active joint curve alongside constant copies on sibling rig actions.
  // Three averages normal actions per binding. Keep that curve at full weight without losing
  // independent limbs, additive layers, or the existing mix of competing animated takes.
  const bindings=new Map(),omit=new Set();
  for(const clip of clips){
   if(clip.blendMode===THREE.AdditiveAnimationBlendMode)continue;
   for(const track of clip.tracks){
    if(!bindings.has(track.name))bindings.set(track.name,[]);
    bindings.get(track.name).push(track);
   }
  }
  for(const tracks of bindings.values()){
   if(tracks.length<2)continue;
   const changing=tracks.filter(changesDuringClip);
   if(changing.length===1)for(const track of tracks){
    if(track!==changing[0]&&sameStartingPose(track,changing[0]))omit.add(track);
   }
  }
  if(!omit.size)return clips;
  return clips.flatMap(clip=>{
   if(clip.blendMode===THREE.AdditiveAnimationBlendMode)return [clip];
   const tracks=clip.tracks.filter(track=>!omit.has(track));
   if(tracks.length===clip.tracks.length)return [clip];
   return tracks.length?[new THREE.AnimationClip(clip.name,clip.duration,tracks,clip.blendMode)]:[];
  });
 }
 function player(THREE,object,clips,durationSeconds=0){
  // Three r128 culls skinned meshes using the undeformed geometry bounds.
  // A limb can move into view while its bind-pose sphere stays off screen.
  // Keep deforming meshes renderable; depth testing and explicit visibility
  // still apply. Static geometry retains normal frustum culling.
  const deformationCulling=[];
  object.traverse(node=>{
   if(node.isSkinnedMesh||(node.isMesh&&node.geometry?.morphAttributes?.position?.length)){
    deformationCulling.push([node,node.frustumCulled]);node.frustumCulled=false;
   }
  });
  const mixer=new THREE.AnimationMixer(object),actions=simultaneousClips(THREE,clips).map(c=>mixer.clipAction(c));
  const duration=Math.max(0,durationSeconds,...clips.map(c=>c.duration));
  actions.forEach(a=>{a.setLoop(THREE.LoopOnce,1);a.clampWhenFinished=true;a.play();});
  return {duration,seek(time){const t=Math.max(0,Math.min(duration,Number(time)||0));actions.forEach(a=>{a.paused=false;a.enabled=true;});mixer.setTime(t);object.updateMatrixWorld(true);return t;},dispose(){mixer.stopAllAction();mixer.uncacheRoot(object);deformationCulling.forEach(([node,previous])=>{node.frustumCulled=previous;});}};
 }
 function sourceVideoPath(project){
  if(project.synced_source_video)return project.synced_source_video;
  const videos=project.videos||[];
  return videos.length===1? videos[0].path:null;
 }
 async function loadCameraTimeline(project,fetchJSON){
  const path=project.camera_timeline||project.reconstruction;if(!path)return null;
  const packet=await fetchJSON(path);
  if(packet.model_path&&project.model&&packet.model_path!==project.model)throw Error('相机时间轴与当前模型版本不匹配');
  if(!['spatial-camera-timeline-v1','spatial-perception-v1'].includes(packet.schema)||!String(packet.coordinates).startsWith('glTF-compatible'))throw Error('相机坐标格式不支持');
  const frames=packet.frames;
  if(!Array.isArray(frames)||!frames.length||frames.length>10000)throw Error('缺少相机时间轴');
  const origin=project.location_verification?.origin??frames[0].time_seconds;
  const locations=project.location_verification?await fetchJSON(project.location_verification.path):null;
  const shotStarts=new Map((locations?.shots||[]).map(s=>[s.id,s.start-origin]));
  if(!Number.isFinite(origin)||frames.some((f,i)=>!Number.isFinite(f.time_seconds)||(i&&f.time_seconds<=frames[i-1].time_seconds)))throw Error('相机时间轴无效');
  if(packet.schema==='spatial-camera-timeline-v1'&&frames.some(f=>!f.calibration))throw Error('独立相机时间轴缺帧');
  const calibrated=frames.filter(f=>f.calibration).map(f=>{
   const c=f.calibration,m=c.world_to_camera;
   if(![c.width,c.height,c.fx,c.fy].every(v=>Number.isFinite(v)&&v>0)||![c.cx,c.cy].every(Number.isFinite)||!Array.isArray(m)||m.length!==4||m.some(row=>!Array.isArray(row)||row.length!==4||!row.every(Number.isFinite)))throw Error('相机参数无效');
   return {frame_index:f.index,clip_time_seconds:f.time_seconds-origin,calibration:c,
    ...(shotStarts.has(f.shot)?{source_shot:f.shot,shot_start:shotStarts.get(f.shot)}:{}),interpolation:packet.interpolation==='step'||project.source_kind==='published_image_sequence'?'step':'linear'};
  });
  if(!calibrated.length)throw Error('重建数据缺少相机参数');
  const first=calibrated[0].calibration;if(calibrated.some(f=>f.calibration.width!==first.width||f.calibration.height!==first.height))throw Error('相机时间轴的图像尺寸不一致');
  return {time_origin_seconds:origin,frames:calibrated};
 }
 function frameAt(frames,time){
  let index=0;for(let i=0;i<frames.length;i++){if(frames[i].clip_time_seconds>time)break;index=i;}return index;
 }
 function nearestFrameAt(frames,time){
  const i=frameAt(frames,time),j=Math.min(i+1,frames.length-1);
  return Math.abs(frames[j].clip_time_seconds-time)<Math.abs(frames[i].clip_time_seconds-time)?j:i;
 }
 function calibrationAt(frames,time){
  const index=frameAt(frames,time),a=frames[index],b=frames[Math.min(index+1,frames.length-1)];
  const weight=a.interpolation!=='step'&&b.clip_time_seconds>a.clip_time_seconds?Math.max(0,Math.min(1,(time-a.clip_time_seconds)/(b.clip_time_seconds-a.clip_time_seconds))):0;
  const calibration={...a.calibration};for(const key of ['fx','fy','cx','cy'])calibration[key]=a.calibration[key]*(1-weight)+b.calibration[key]*weight;
  return {a,b,weight,calibration};
 }
 function fitSourceFrame(c,left,top,width,height){
  const scale=Math.min(width/c.width,height/c.height),w=c.width*scale,h=c.height*scale;
  return {left:left+(width-w)/2,top:top+(height-h)/2,width:w,height:h};
 }
 // Three floors each viewport component in device pixels. Round the frame edges together
 // so a fractional CSS top and height cannot move the image by two pixels.
 function setSourceViewport(renderer,box,viewHeight){
  const ratio=renderer.getPixelRatio(),pixel=value=>Math.round(value*ratio);
  const x=pixel(box.left),y=pixel(viewHeight-box.top-box.height);
  renderer.setViewport(x/ratio,y/ratio,(pixel(box.left+box.width)-x)/ratio,(pixel(viewHeight-box.top)-y)/ratio);
 }
 function projectionMatrix(THREE,c,near,far){
  return new THREE.Matrix4().set(2*c.fx/c.width,0,1-2*c.cx/c.width,0,0,2*c.fy/c.height,2*c.cy/c.height-1,0,0,0,-(far+near)/(far-near),-2*far*near/(far-near),0,0,-1,0);
 }
 function cloudPlayer(target,frames,geometries,options={}){
  if(!frames.length||frames.length!==geometries.length||frames.some((f,i)=>!Number.isFinite(f.clip_time_seconds)||f.clip_time_seconds<0||(i&&f.clip_time_seconds<=frames[i-1].clip_time_seconds)))throw Error('Invalid point-cloud timeline');
  const original=target.geometry,oldBefore=target.onBeforeRender,oldAfter=target.onAfterRender;
  const canBlend=!!(options.THREE&&target.material&&target.add),originalTransparent=target.material?.transparent;
  let blend=0,baseOpacity=target.material?.opacity??1,smooth=options.smooth!==false,overlay=null;
  if(canBlend){
   overlay=new options.THREE.Points(geometries[0],target.material.clone());overlay.material.transparent=true;overlay.material.depthWrite=false;overlay.visible=false;overlay.userData.referenceHelper=true;target.add(overlay);
   target.material.transparent=true;
   target.onBeforeRender=function(...args){oldBefore?.apply(this,args);baseOpacity=this.material.opacity;this.material.opacity=baseOpacity*(1-blend);overlay.material.opacity=baseOpacity*blend;overlay.material.size=this.material.size;overlay.material.sizeAttenuation=this.material.sizeAttenuation;overlay.material.color.copy(this.material.color);};
   target.onAfterRender=function(...args){this.material.opacity=baseOpacity;oldAfter?.apply(this,args);};
  }
  return {setSmooth(value){smooth=!!value;},seek(t){
   t=Math.max(0,Number(t)||0);const nearest=nearestFrameAt(frames,t),i=frameAt(frames,t),j=Math.min(i+1,frames.length-1);
   blend=canBlend&&smooth&&j!==i?Math.max(0,Math.min(1,(t-frames[i].clip_time_seconds)/(frames[j].clip_time_seconds-frames[i].clip_time_seconds))):0;
   target.geometry=geometries[canBlend&&smooth?i:nearest];
   if(overlay){overlay.geometry=geometries[j];overlay.material.opacity=target.material.opacity*blend;overlay.visible=blend>0&&blend<1;}
   return {...frames[nearest],display_mode:blend>0&&blend<1?'crossfade':'sample',source_times:[frames[i].clip_time_seconds,frames[j].clip_time_seconds]};
  },dispose(){target.geometry=original;if(overlay){target.remove(overlay);overlay.material.dispose();target.onBeforeRender=oldBefore;target.onAfterRender=oldAfter;target.material.transparent=originalTransparent;target.material.opacity=baseOpacity;}geometries.forEach(g=>g.dispose());}};
 }
 function trackedCloudPlayer(target,frames,geometries,options){
  const T=options.THREE,links=options.links||[],original=target.geometry;
  if(!T||!frames.length||frames.length!==geometries.length||frames.some((f,i)=>!Number.isFinite(f.clip_time_seconds)||f.clip_time_seconds<0||(i&&f.clip_time_seconds<=frames[i-1].clip_time_seconds)))throw Error('Invalid tracked cloud timeline');
  const pairs=new Map();
  for(const link of links){
   const {from_index:i,to_index:j,start,end}=link;
   if(!Number.isInteger(i)||i<0||j!==i+1||j>=frames.length||pairs.has(i)||!start?.attributes.position||start.attributes.position.count!==end?.attributes.position?.count)throw Error('Invalid tracked point correspondence');
   if(!Array.from(start.attributes.position.array).every(Number.isFinite)||!Array.from(end.attributes.position.array).every(Number.isFinite))throw Error('Non-finite tracked cloud');
   pairs.set(i,link);
  }
  const empty=new T.BufferGeometry();empty.setAttribute('position',new T.Float32BufferAttribute([],3));
  const scratch=new T.BufferGeometry();let active=-1,smooth=options.smooth!==false;
  const background=options.staticGeometry?new T.Points(options.staticGeometry,target.material.clone()):null;
  if(background){background.userData.referenceHelper=true;target.add(background);}
  return {setSmooth(v){smooth=!!v;},seek(value){
   const t=Math.max(0,Number(value)||0),nearest=nearestFrameAt(frames,t),sample=frames[nearest],i=frameAt(frames,t),j=Math.min(i+1,frames.length-1);
   if(background){background.material.opacity=target.material.opacity;background.material.size=target.material.size;background.material.color.copy(target.material.color);background.material.sizeAttenuation=target.material.sizeAttenuation;}
   const metadata={...sample,sample_time_seconds:sample.clip_time_seconds,requested_time_seconds:t,source_times:[frames[i].clip_time_seconds,frames[j].clip_time_seconds]};
   if(Math.abs(t-sample.clip_time_seconds)<=1e-5||!smooth){target.geometry=geometries[nearest];return {...metadata,display_mode:'sample'};}
   const pair=pairs.get(i);
   if(t<frames[0].clip_time_seconds||t>frames[frames.length-1].clip_time_seconds||!pair){target.geometry=empty;return {...metadata,display_mode:'missing',reason:t>frames[frames.length-1].clip_time_seconds?'endpoint':'correspondence'};}
   const a=pair.start.attributes.position.array,b=pair.end.attributes.position.array;
   if(active!==i){scratch.dispose();scratch.setAttribute('position',new T.Float32BufferAttribute(new Float32Array(a.length),3));if(pair.start.attributes.color)scratch.setAttribute('color',pair.start.attributes.color);else scratch.deleteAttribute('color');active=i;}
   const alpha=(t-frames[i].clip_time_seconds)/(frames[j].clip_time_seconds-frames[i].clip_time_seconds),out=scratch.attributes.position.array;
   for(let k=0;k<a.length;k++)out[k]=a[k]*(1-alpha)+b[k]*alpha;
   scratch.attributes.position.needsUpdate=true;scratch.computeBoundingSphere();target.geometry=scratch;
   return {...metadata,clip_time_seconds:t,display_mode:'tracked_interpolation',estimated:true,matched_points:a.length/3};
  },dispose(){target.geometry=original;if(background){target.remove(background);background.material.dispose();}new Set([empty,scratch,...geometries,options.staticGeometry,...links.flatMap(x=>[x.start,x.end])].filter(Boolean)).forEach(g=>g.dispose());}};
 }
 function sourceCameraPose(THREE,c){
  const matrix=new THREE.Matrix4().set(...c.world_to_camera.flat()).invert();
  matrix.multiply(new THREE.Matrix4().makeScale(1,-1,-1));
  const position=new THREE.Vector3(),quaternion=new THREE.Quaternion(),scale=new THREE.Vector3();matrix.decompose(position,quaternion,scale);
  return {position,quaternion};
 }
 // Leaving the source camera (first orbit drag or wheel) eases from the source view into free orbit instead of
 // jumping: the pane, the lens and the camera roll move over RELEASE_MS.
 const RELEASE_MS=300;
 function releaseEase(t){if(!(t>0))return 0;if(t>=1)return 1;return 1-Math.pow(1-t,3);}
 function mixLayout(a,b,k){
  const mix=(x,y)=>x+(y-x)*k,out={left:mix(a.left,b.left),top:mix(a.top,b.top),width:mix(a.width,b.width),height:mix(a.height,b.height)};
  if(a.photo&&b.photo)out.photo=mixLayout(a.photo,b.photo,k);else if(b.photo)out.photo={...b.photo};
  return out;
 }
 // Vertical field of view in degrees of a perspective projection matrix (Three.js elements, column-major).
 function verticalFov(elements){return 2*Math.atan(1/elements[5])*180/Math.PI;}
 // Blend the lens of `elements` (the free-orbit projection, already set for the current aspect) from `from`:
 // vertical focal length and principal point move, horizontal focal length follows the current aspect.
 function blendProjection(elements,from,k){
  const xPerY=elements[0]/elements[5],fy=from[5]+(elements[5]-from[5])*k;
  elements[5]=fy;elements[0]=fy*xPerY;
  elements[8]=from[8]+(elements[8]-from[8])*k;elements[9]=from[9]+(elements[9]-from[9])*k;
  return elements;
 }
 // Roll of a camera about its view axis, relative to a level camera looking the same way (Y up).
 // camera.lookAt(...) followed by camera.rotateZ(roll) reproduces the orientation.
 function cameraRoll(THREE,quaternion){
  const forward=new THREE.Vector3(0,0,-1).applyQuaternion(quaternion);
  if(Math.abs(forward.y)>.999)return 0;
  const level=new THREE.Quaternion().setFromRotationMatrix(new THREE.Matrix4().lookAt(new THREE.Vector3(),forward,new THREE.Vector3(0,1,0)));
  const relative=level.invert().multiply(quaternion.clone());
  const roll=2*Math.atan2(relative.z,relative.w);
  return Math.atan2(Math.sin(roll),Math.cos(roll));
 }
 const exported={changesDuringClip,player,frameAt,nearestFrameAt,cloudPlayer,trackedCloudPlayer,sourceCameraPose,sourceVideoPath,loadCameraTimeline,calibrationAt,projectionMatrix,fitSourceFrame,setSourceViewport,
  RELEASE_MS,releaseEase,mixLayout,verticalFov,blendProjection,cameraRoll};
 if(typeof module!=='undefined')module.exports=exported;
 root.SpatialAnimation=exported;
 if(typeof document==='undefined')return;
 let currentCloudFrame=null;
 let current=null,time=0,playing=false,raf=0,last=0,cloudTrack=null,generation=0,cameraFrames=[],modelCamera=null,followCamera=!document.body?.classList?.contains('studio');
 let resumeFollow=false;
 // lastFollow: pane layout and projection of the last frame drawn through the source camera.
 // release: the eased hand-over to free orbit started when following is released.
 let lastFollow=null,release=null;
 const panel=document.createElement('div');panel.className='scene-animation';panel.hidden=true;
 panel.innerHTML='<button type="button" aria-label="播放场景动画">▶ 播放</button><input type="range" aria-label="场景动画时间" min="0" step="0.01"><span></span><small>估计动画 · 请对照原视频</small>';
 document.getElementById('viewport').append(panel);
 const comparison=document.createElement('aside');comparison.id='source-video-comparison';comparison.hidden=true;
 comparison.style.cssText='position:absolute;left:14px;top:72px;width:45%;z-index:8;background:#16191de8;pointer-events:auto';
 comparison.innerHTML='<strong style="position:absolute;bottom:calc(100% + 8px)">输入视频</strong><video muted playsinline preload="metadata" style="display:block;width:100%;height:100%;object-fit:contain"></video><small style="position:absolute;top:calc(100% + 8px)">同步对照 · 配准尚未通过</small>';
 document.getElementById('viewport').append(comparison);
 let lastPair=null;
 const pairFrame=document.createElement('div');pairFrame.id='pair-frame';pairFrame.hidden=true;pairFrame.innerHTML='<span>模型</span>';document.getElementById('viewport').append(pairFrame);
 const sourceVideo=comparison.querySelector('video');let videoOrigin=0,videoFrameCallback=null,presentedVideoTime=null;
 sourceVideo.addEventListener('seeking',()=>{presentedVideoTime=null;});
 const sourceImage=document.createElement('img');sourceImage.id='source-comparison-image';sourceImage.hidden=true;sourceImage.style.cssText='width:100%;height:100%;object-fit:contain';comparison.append(sourceImage);
 const imageSelect=document.createElement('select');imageSelect.id='source-comparison-select';imageSelect.setAttribute('aria-label','选择输入图片');imageSelect.style.cssText='position:absolute;left:0;top:calc(100% + 30px);max-width:90%';imageSelect.hidden=true;comparison.append(imageSelect);
 let imageProject=null;
 function refreshSourceImages(){
  if(sourceVideoPath(state.project))return;
  const refs=state.project?.references||[],old=imageProject===state.project?.id?imageSelect.value:null;imageProject=state.project?.id;
  imageSelect.replaceChildren();for(const ref of refs){const o=document.createElement('option');o.value=ref.id;o.textContent=ref.name;imageSelect.append(o);}
  if(refs.some(r=>r.id===old))imageSelect.value=old;
  imageSelect.hidden=refs.length<2;sourceVideo.hidden=true;sourceImage.hidden=!refs.length;comparison.hidden=!refs.length;
  comparison.querySelector('strong').textContent='输入图片';comparison.querySelector('small').textContent='框选原图细节，拖到右侧修改';
  const ref=refs.find(r=>r.id===imageSelect.value);if(ref){const url=assetURL(ref.path);if(sourceImage.getAttribute('src')!==url)sourceImage.src=url;}else sourceImage.removeAttribute('src');
 }
 imageSelect.onchange=()=>{window.spatialSourceDetails?.cancel();refreshSourceImages();draw();};
 sourceImage.onload=()=>draw();sourceImage.onerror=()=>toast('输入图片加载失败，请重试');

 const cameraLabel=document.createElement('label');cameraLabel.style.whiteSpace='nowrap';
 cameraLabel.innerHTML='<input type="checkbox" checked><span> 跟随重建相机</span>';panel.append(cameraLabel);
 const cameraToggle=cameraLabel.querySelector('input');cameraToggle.onchange=()=>setFollow(cameraToggle.checked);
 function setFollow(value){resumeFollow=false;release=null;followCamera=!!value;cameraToggle.checked=followCamera;if(followCamera)window.poohSceneTools?.stopPath();draw();}
 function observationTime(){return cameraFrames[0]?.interpolation==='step'?cameraFrames[frameAt(cameraFrames,time)].clip_time_seconds:time;}
 function applyCamera(){
  let c={width:sourceVideo.hidden?(sourceImage.naturalWidth||16):(sourceVideo.videoWidth||16),height:sourceVideo.hidden?(sourceImage.naturalHeight||9):(sourceVideo.videoHeight||9)},modelProjection=null;
  const paired=!comparison.hidden&&(!document.body?.classList?.contains('studio')||document.body.classList.contains('source-open'));
  const source=paired&&followCamera&&window.poohSourceCameras?.comparisonCameraAt(time);
  if(source){
   c=source.intr;camera.position.copy(source.pose.position);camera.quaternion.copy(source.pose.quaternion);
  }else if(followCamera&&cameraFrames.length){
   const {a,b,weight,calibration}=calibrationAt(cameraFrames,time);
   const pa=sourceCameraPose(THREE,a.calibration),pb=sourceCameraPose(THREE,b.calibration);
   camera.position.copy(pa.position).lerp(pb.position,weight);camera.quaternion.copy(pa.quaternion).slerp(pb.quaternion,weight);
   c=calibration;
  }else if(followCamera&&modelCamera){
   modelCamera.updateWorldMatrix(true,false);
   modelCamera.getWorldPosition(camera.position);modelCamera.getWorldQuaternion(camera.quaternion);
   modelProjection=modelCamera.projectionMatrix;
   c={width:modelCamera.isPerspectiveCamera?modelCamera.aspect:Math.abs((modelCamera.right-modelCamera.left)/(modelCamera.top-modelCamera.bottom)),height:1};
  }
  camera.updateMatrixWorld(true);
  const rect=viewport.getBoundingClientRect();
  const throughSource=followCamera&&(source||cameraFrames.length||modelCamera);
  let layout=!paired&&!followCamera?{left:0,top:0,width:rect.width,height:rect.height}:pairedLayout(c,rect,paired,throughSource);
  if(release&&(throughSource||release.paired!==paired))release=null;
  const k=release?releaseEase((performance.now()-release.start)/RELEASE_MS):1;
  if(release)layout=mixLayout(release.layout,layout,k);
  if(!paired){pairFrame.hidden=true;renderer.domElement.style.clipPath='';lastPair=null;}
  else{
   const {left:l,top:t,width:w,height:h}=layout;
   pairFrame.hidden=false;
   Object.assign(pairFrame.style,{left:l+'px',top:t+'px',width:w+'px',height:h+'px'});
   // Show the canvas only inside the model pane, with the same rounded corners as the photo.
   renderer.domElement.style.clipPath=`inset(${t}px ${Math.max(0,rect.width-l-w)}px ${Math.max(0,rect.height-t-h)}px ${l}px round 12px)`;
   lastPair={width:w,height:h};
   const photo=layout.photo;
   comparison.style.left=photo.left+'px';comparison.style.top=photo.top+'px';
   comparison.style.width=photo.width+'px';comparison.style.height=photo.height+'px';
  }
  if(source)setSourceViewport(renderer,layout,rect.height);
  else renderer.setViewport(layout.left,rect.height-layout.top-layout.height,layout.width,layout.height);
  if(throughSource){
   if(modelProjection){camera.projectionMatrix.copy(modelProjection);camera.projectionMatrixInverse.copy(modelProjection).invert();}
   else{camera.projectionMatrix.copy(projectionMatrix(THREE,c,camera.near,camera.far));camera.projectionMatrixInverse.copy(camera.projectionMatrix).invert();}
   lastFollow={paired,layout,projection:camera.projectionMatrix.toArray()};
   return;
  }
  camera.aspect=layout.width/Math.max(1,layout.height);camera.updateProjectionMatrix();
  if(!release)return;
  if(release.projection){blendProjection(camera.projectionMatrix.elements,release.projection,k);camera.projectionMatrixInverse.copy(camera.projectionMatrix).invert();}
  if(release.roll){camera.rotateZ(release.roll*(1-k));camera.updateMatrixWorld(true);}
  if(k>=1)release=null;else requestDraw();
 }
 // Model pane (and, side by side, the photo pane) in CSS pixels from the viewport's top left.
 function pairedLayout(c,rect,paired,throughSource){
  const gap=16;
  // Side by side inside the part of the viewport nothing covers: right of the edge, left of the chat panel,
  // below the view switches, above the bottom toolbar (and the caption under the source).
  const free={left:0,top:0,right:rect.width,bottom:rect.height};
  if(paired){
   const views=document.getElementById('viewport-views')?.getBoundingClientRect();
   free.left=16;free.top=Math.max(56,views&&views.height?views.bottom-rect.top+48:0);free.right=rect.width-16;free.bottom=rect.height-48;
   const chat=document.getElementById('pooh-chat');
   if(chat&&!chat.hidden&&getComputedStyle(chat).display!=='none'){const r=chat.getBoundingClientRect();if(r.left>rect.left+rect.width/2)free.right=Math.min(free.right,r.left-rect.left-16);}
  }
  const freeWidth=Math.max(1,free.right-free.left),freeHeight=Math.max(1,free.bottom-free.top);
  const slotWidth=paired?Math.max(1,(freeWidth-gap)/2):rect.width;
  const availableHeight=paired?freeHeight:rect.height;
  // Looking through the source camera: both panes share the photo's shape, so they can be compared 1:1.
  // Free 3D (no source camera): the photo takes its natural shape at full height and the model takes the
  // rest of the width, so a portrait photo in a wide window leaves no empty margins.
  const photo=fitSourceFrame(c,free.left,free.top,slotWidth,availableHeight);
  if(!paired)return photo;
  const {width,height,top}=photo;
  const modelWidth=throughSource?width:freeWidth-gap-width;
  photo.left=free.left+(freeWidth-width-gap-modelWidth)/2;
  return {left:photo.left+width+gap,top,width:modelWidth,height,photo};
 }
 // Called when following stops for a drag or wheel: keep the source lens and start the eased hand-over.
 function beginRelease(){
  release=null;
  if(!lastFollow)return;
  const projection=lastFollow.projection,perspective=projection[15]===0&&projection[11]===-1;
  if(perspective){camera.fov=Math.max(20,Math.min(80,verticalFov(projection)));camera.updateProjectionMatrix();}
  release={start:performance.now(),paired:lastFollow.paired,layout:lastFollow.layout,projection:perspective?projection:null,roll:cameraRoll(THREE,camera.quaternion)};
 }

 sourceVideo.onloadedmetadata=()=>{
  if(!current&&Number.isFinite(sourceVideo.duration)){
   current=player(THREE,model||new THREE.Group(),[],Math.max(0,sourceVideo.duration-videoOrigin));
   slider.max=current.duration;panel.hidden=false;seek(time);
  }
  sourceVideo.currentTime=Math.min(sourceVideo.duration,videoOrigin+time);
  watchVideoFrame();
 };
 sourceVideo.onerror=()=>{if(!comparison.hidden)toast('原视频加载失败，无法同步对照');};
 function clearVideo(){presentedVideoTime=null;if(videoFrameCallback!==null)sourceVideo.cancelVideoFrameCallback?.(videoFrameCallback);videoFrameCallback=null;sourceVideo.pause();sourceVideo.removeAttribute('src');sourceVideo.load();comparison.hidden=true;videoOrigin=0;}
 const toggle=panel.querySelector('button'),slider=panel.querySelector('input'),label=panel.querySelector('span');
 const cloudLabel=document.createElement('label');cloudLabel.innerHTML='<input type="checkbox"> 显示点云';panel.append(cloudLabel);cloudLabel.hidden=true;const cloudVisible=cloudLabel.querySelector('input');cloudVisible.onchange=()=>window.spatialAlignment?.setOverlay(cloudVisible.checked);
 function syncCloudVisibility(visible){cloudLabel.hidden=typeof cloud==='undefined'||!cloud;cloudVisible.checked=!!visible;}
 const smoothLabel=document.createElement('label');smoothLabel.innerHTML='<input type="checkbox" checked> 平滑点云';smoothLabel.title='有追踪数据时按对应点插值；旧数据仅渐变。插值不是新增重建，关闭可查看真实采样';panel.append(smoothLabel);const cloudSmooth=smoothLabel.querySelector('input');cloudSmooth.onchange=()=>{cloudTrack?.setSmooth(cloudSmooth.checked);seek(time,false);};smoothLabel.hidden=true;
 const cloudSnap=document.createElement('button');cloudSnap.type='button';cloudSnap.textContent='跳到点云采样帧';cloudSnap.hidden=true;cloudSnap.title='暂停并跳到当前点云的真实采样时刻，视频和白模同时定位';panel.append(cloudSnap);cloudSnap.onclick=()=>{if(!currentCloudFrame)return;pause();clearMark();seek(currentCloudFrame.sample_time_seconds??currentCloudFrame.clip_time_seconds);};
 function pause(){sourceVideo.pause();playing=false;cancelAnimationFrame(raf);toggle.textContent='▶ 播放';}
 function seek(t,updateVideo=true){if(!current)return;time=current.seek(t);if(updateVideo&&!comparison.hidden&&!sourceVideo.hidden&&sourceVideo.readyState>=1&&Math.abs(sourceVideo.currentTime-(videoOrigin+time))>1e-5)sourceVideo.currentTime=Math.min(sourceVideo.duration,videoOrigin+time);const pointFrame=cloudTrack?.seek(observationTime());currentCloudFrame=pointFrame||null;cloudSnap.hidden=!pointFrame;smoothLabel.hidden=!pointFrame;slider.value=time;label.textContent=`${time.toFixed(2)} / ${current.duration.toFixed(2)} s`+(pointFrame?.display_mode==='tracked_interpolation'?` · 点云追踪插值 ${time.toFixed(2)}s（估计）`:pointFrame?.display_mode==='missing'?` · ${pointFrame.reason==='endpoint'?'末帧点云待补算':'此时刻缺少可靠点对应'}（仅背景）`:pointFrame?.display_mode==='crossfade'?` · 点云过渡 ${pointFrame.source_times[0].toFixed(2)}–${pointFrame.source_times[1].toFixed(2)}s（非新增重建）`:pointFrame?` · 点云 ${pointFrame.clip_time_seconds.toFixed(2)}s（差 ${(pointFrame.clip_time_seconds-time)>=0?'+':''}${(pointFrame.clip_time_seconds-time).toFixed(2)}s）`:``);draw();}
 // The displayed video's presentation timestamp is the master clock, not wall time.
 function watchVideoFrame(){
  if(typeof sourceVideo.requestVideoFrameCallback!=='function'||videoFrameCallback!==null||comparison.hidden||sourceVideo.hidden)return;
  const expectedGeneration=generation;
  videoFrameCallback=sourceVideo.requestVideoFrameCallback((now,metadata)=>{
   videoFrameCallback=null;if(expectedGeneration!==generation||comparison.hidden||sourceVideo.hidden)return;
   if(!sourceVideo.seeking)presentedVideoTime=metadata.mediaTime;
   if(current&&!sourceVideo.seeking){seek(Math.max(0,metadata.mediaTime-videoOrigin),false);if(playing&&time>=current.duration)pause();}
   watchVideoFrame();
  });
 }
 sourceVideo.onseeked=()=>{if(current&&!comparison.hidden&&!sourceVideo.hidden&&typeof sourceVideo.requestVideoFrameCallback!=='function')seek(Math.max(0,sourceVideo.currentTime-videoOrigin),false);};
 sourceVideo.onended=()=>{pause();};
 function step(now){if(!playing)return;const dt=Math.min((now-last)/1000,.1);last=now;
  if(comparison.hidden||sourceVideo.hidden)seek(time+dt,false);
  else if(typeof sourceVideo.requestVideoFrameCallback!=='function'&&sourceVideo.readyState>=2&&!sourceVideo.seeking)seek(Math.max(0,sourceVideo.currentTime-videoOrigin),false);
  if(time>=current.duration)pause();else raf=requestAnimationFrame(step);
 }
 toggle.onclick=()=>{if(playing)return pause();if(!current)return;if(resumeFollow)setFollow(true);clearMark();if(time>=current.duration)seek(0);playing=true;last=performance.now();toggle.textContent='Ⅱ 暂停';if(!comparison.hidden&&!sourceVideo.hidden)sourceVideo.play().catch(()=>{pause();toast('视频未能播放，请再次点击播放');});watchVideoFrame();raf=requestAnimationFrame(step);};
 slider.oninput=()=>{pause();clearMark();seek(slider.value);};
 document.addEventListener('visibilitychange',()=>{if(document.hidden)pause();});
 renderer.domElement.addEventListener('pointerdown',pause);
 window.spatialSceneAnimation={seek,sampleModel(t){current?.seek(t);},
 // Read-only view for the timeline UI (pooh-timeline.js); play() toggles like the old button.
 info(){return {duration:current?.duration||0,time,playing,following:followCamera&&(cameraFrames.length>0||!!modelCamera),clips:(typeof model!=='undefined'&&model?.animations?.length)||0,videoOrigin,videoPath:state.project?sourceVideoPath(state.project):null};},
 play(){toggle.onclick();},
 shotCamera(){
  const out=new THREE.PerspectiveCamera(50,16/9,camera.near,camera.far);
  if(cameraFrames.length){
   const {a,b,weight,calibration}=calibrationAt(cameraFrames,time);
   const pa=sourceCameraPose(THREE,a.calibration),pb=sourceCameraPose(THREE,b.calibration);
   out.position.copy(pa.position).lerp(pb.position,weight);out.quaternion.copy(pa.quaternion).slerp(pb.quaternion,weight);
   out.projectionMatrix.copy(projectionMatrix(THREE,calibration,out.near,out.far));
   out.userData.shotAspect=calibration.width/calibration.height;
  }else if(modelCamera){
   modelCamera.updateWorldMatrix(true,false);modelCamera.getWorldPosition(out.position);modelCamera.getWorldQuaternion(out.quaternion);
   out.projectionMatrix.copy(modelCamera.projectionMatrix);
   out.userData.shotAspect=modelCamera.isPerspectiveCamera?modelCamera.aspect:Math.abs((modelCamera.right-modelCamera.left)/(modelCamera.top-modelCamera.bottom));
  }else return null;
  out.projectionMatrixInverse.copy(out.projectionMatrix).invert();out.updateMatrixWorld(true);return out;
 },cameraEvidence(){return cameraFrames;},
 fitPair(){
  if(!lastPair||cameraFrames.length||modelCamera||!model)return;
  const all=new THREE.Box3().setFromObject(model);if(all.isEmpty())return;
  // Frame what stands on the ground, not the ground: large flat meshes are left out of the fit.
  const allSize=all.getSize(new THREE.Vector3()),footprint=Math.max(allSize.x*allSize.z,1e-9),box=new THREE.Box3();
  for(const m of meshList){if(!m.visible)continue;const b=new THREE.Box3().setFromObject(m),z=b.getSize(new THREE.Vector3());
   if(z.y<.03*Math.max(z.x,z.z)&&z.x*z.z>.3*footprint)continue;box.union(b);}
  if(box.isEmpty())box.copy(all);
  const corners=[];for(let i=0;i<8;i++)corners.push(new THREE.Vector3(i&1?box.max.x:box.min.x,i&2?box.max.y:box.min.y,i&4?box.max.z:box.min.z));
  target.copy(box.getCenter(new THREE.Vector3()));pitch=Math.min(pitch,.22);
  for(let k=0;k<4;k++){
   draw();camera.aspect=lastPair.width/lastPair.height;camera.updateProjectionMatrix();camera.updateMatrixWorld(true);
   let extent=0;for(const c of corners){const p=c.clone().project(camera);extent=Math.max(extent,Math.abs(p.x)/1.3,Math.abs(p.y)/.85);}
   if(!Number.isFinite(extent)||extent<=0)break;distance*=extent;
  }
  draw();
 },setFollow,releaseCamera(options={}){const was=followCamera;resumeFollow=options.temporary===true&&(was||resumeFollow);followCamera=false;cameraToggle.checked=false;if(was)beginRelease();return was;},pause,refreshSourceImages,captureSource(){if(!comparison.hidden&&sourceVideo.hidden){const reference=(state.project.references||[]).find(r=>r.id===imageSelect.value);if(!reference||!sourceImage.complete||!sourceImage.naturalWidth)throw Error('图片尚未就绪');return {image:sourceImage,reference};}if(comparison.hidden||sourceVideo.readyState<2||sourceVideo.seeking)throw Error('视频画面尚未就绪，请稍后再框选');pause();return {video:sourceVideo,path:sourceVideoPath(state.project),time:presentedVideoTime??sourceVideo.currentTime,clip_time_seconds:(presentedVideoTime??sourceVideo.currentTime)-videoOrigin,basis:presentedVideoTime===null?'browser_current_time':'presented_frame_pts'};},applyCamera,syncCloudVisibility,async prepareExport(){pause();if(!current||sourceVideo.readyState<2)throw Error('原视频尚未就绪');if(Math.abs(sourceVideo.currentTime-videoOrigin)>1e-5){await new Promise((resolve,reject)=>{const done=()=>{clearTimeout(timer);sourceVideo.removeEventListener('seeked',done);resolve();};const timer=setTimeout(()=>{sourceVideo.removeEventListener('seeked',done);reject(Error('视频定位超时，请重试'));},10000);sourceVideo.addEventListener('seeked',done);seek(0);});}else seek(0);},exportPlayback(){toggle.onclick();},restore(view){if(!view)return;setFollow(view.follow_camera!==false);seek(view.clip_time_seconds);},state(){return current?{clip_time_seconds:time,duration_seconds:current.duration,follow_camera:followCamera,video_time_seconds:videoOrigin+time,cloud_mode:currentCloudFrame?.display_mode??null,cloud_estimated:currentCloudFrame?.estimated===true,cloud_time_seconds:currentCloudFrame?.display_mode==='missing'?null:currentCloudFrame?.clip_time_seconds??null,cloud_offset_seconds:currentCloudFrame?currentCloudFrame.clip_time_seconds-time:null}:null;},instructions(){if(!current)return '';pause();return `\n本次反馈针对动画播放时间 ${time.toFixed(3)} 秒处的姿态（片段时间，非原视频绝对时间）。请保留其他时刻，并检查修改前后的连续性。`;},async loadedScene(options={}){resumeFollow=false;lastFollow=null;release=null;pause();clearVideo();currentCloudFrame=null;cloudSnap.hidden=true;smoothLabel.hidden=true;cameraFrames=[];modelCamera=null;followCamera=!document.body?.classList?.contains('studio');cameraToggle.checked=followCamera;cameraLabel.hidden=true;const request=++generation;current?.dispose();current=null;cloudTrack?.dispose();cloudTrack=null;time=0;
  const clips=model?.animations||[];panel.hidden=true;
  const activeProject={...state.project,model:options.modelPath||state.project.model};
  if(clips.length){current=player(THREE,model,clips);slider.max=current.duration;current.seek(0);}
  let inspected=false;const inspect=async()=>{if(!inspected&&request===generation){inspected=true;await options.onModel?.();}};
  if(request!==generation)return;
  syncCloudVisibility(typeof cloud!=='undefined'&&cloud?.visible);
  const cameraURL=path=>'/api/projects/'+activeProject.id+'/files/'+path+'?v='+activeProject.version;
  if(activeProject.camera_timeline||activeProject.reconstruction){
   try{
    const timeline=await loadCameraTimeline(activeProject,async path=>{
     const response=await fetch(cameraURL(path));if(!response.ok)throw Error('相机轨迹读取失败');
     return response.json();
    });
    if(request!==generation)return;
    cameraFrames=timeline.frames;videoOrigin=timeline.time_origin_seconds;cameraLabel.hidden=false;
    if(activeProject.location_verification&&!current){
     const span=cameraFrames.at(-1).clip_time_seconds;
     current=player(THREE,model||new THREE.Group(),[],span);slider.max=span;
    }
   }catch(error){if(request!==generation)return;toast('原视频相机不可用：'+error.message);}
  }

  const sequence=typeof cloud!=='undefined'&&cloud&&state.project.cloud_sequence;
  if(!sequence||cameraFrames.length)await inspect();if(request!==generation)return;
  if(sequence){
   const targetCloud=cloud,projectID=state.project.id,version=state.project.version;
   const url=path=>`/api/projects/${projectID}/files/${path}?v=${version}`;
   const geometries=[];
   try{
    label.textContent='正在加载同步点云…';
    const response=await fetch(url(state.project.cloud_sequence));if(!response.ok)throw Error('点云时间轴无法读取');
    const packet=await response.json();const frames=packet.frames;if(!cameraFrames.length)videoOrigin=Number(packet.time_origin_seconds)||0;
    if(!Array.isArray(frames)||!frames.length||frames.length>512)throw Error('点云帧数无效');
    if(!cameraFrames.length)cameraFrames=frames.filter(f=>f.calibration);
    await inspect();if(request!==generation)return;
    let totalCloudBytes=0;
    async function loadGeometry(path){
     if(typeof path!=='string'||!/^evidence\/[A-Za-z0-9_./-]+\.ply$/.test(path)||path.split('/').includes('..'))throw Error('点云路径无效');
     const res=await fetch(url(path));if(!res.ok)throw Error('点云帧加载失败');
     const bytes=await res.arrayBuffer();totalCloudBytes+=bytes.byteLength;if(totalCloudBytes>128*1024*1024)throw Error('点云预览超过内存限制');
     const g=readPLY(bytes);geometries.push(g);return g;
    }
    const samples=new Array(frames.length);let nextSample=0;
    // Bound concurrency: avoid one full network round trip per frame without flooding the tunnel.
    const loads=await Promise.allSettled(Array.from({length:Math.min(4,frames.length)},async()=>{
     while(request===generation&&nextSample<frames.length){const i=nextSample++;samples[i]=await loadGeometry(frames[i].path);}
    }));
    if(request!==generation){geometries.forEach(g=>g.dispose());return;}
    const failure=loads.find(r=>r.status==='rejected');if(failure)throw failure.reason;
    let staticGeometry=null,links=[];
    if(packet.schema==='spatial-cloud-sequence-v2'){
     if(!Array.isArray(packet.pairs)||packet.pairs.length>frames.length-1)throw Error('点云对应区间无效');
     staticGeometry=await loadGeometry(packet.static_path);
     for(const pair of packet.pairs){
      if(request!==generation){geometries.forEach(g=>g.dispose());return;}
      links.push({...pair,start:await loadGeometry(pair.start_path),end:await loadGeometry(pair.end_path)});
     }
    }
    if(request!==generation){geometries.forEach(g=>g.dispose());return;}
    if(!current){const span=Number(frames.at(-1)?.clip_time_seconds)||0;current=player(THREE,model||new THREE.Group(),[],span);slider.max=span;}
    cloudTrack=packet.schema==='spatial-cloud-sequence-v2'?trackedCloudPlayer(targetCloud,frames,samples,{THREE,smooth:cloudSmooth.checked,staticGeometry,links}):cloudPlayer(targetCloud,frames,samples,{THREE,smooth:cloudSmooth.checked});if(!cameraFrames.length)cameraFrames=frames.filter(f=>f.calibration);cameraLabel.hidden=!cameraFrames.length;
   }catch(error){geometries.forEach(g=>g.dispose());if(request===generation)toast('同步点云不可用：'+error.message);}
  }
  if(request!==generation)return;
  model?.traverse(o=>{if(o.isCamera&&(!modelCamera||o.name===activeProject.preview_camera_name))modelCamera=o;});
  cameraLabel.hidden=false;cameraToggle.disabled=!cameraFrames.length&&!modelCamera;cameraToggle.title=cameraToggle.disabled?'当前版本没有可用相机，无法跟随':'切换原图机位与自由视角';
  cameraLabel.querySelector('span').textContent=cameraFrames.length&&activeProject.source_kind==='published_image_sequence'?' 跟随照片机位':cameraFrames.length?(activeProject.camera_timeline?' 跟随逐帧相机':' 跟随重建相机'):modelCamera?' 跟随模型相机':' 无相机数据 · 自由视角';
  panel.hidden=!clips.length&&!modelCamera&&!cameraFrames.length;
  panel.querySelector('small').textContent=activeProject.source_kind==='published_image_sequence'?'照片序列 · 按原机位逐张对照':clips.length?'估计动画 · 请对照原视频':'静态场景 · 对照原视频';
  comparison.querySelector('small').textContent=cameraFrames.length?(activeProject.camera_timeline?'同步对照 · 动态内参已接入 · 白模未验收':'同步对照 · 重建相机 · 白模未验收'):'同步对照 · GLB相机近似 · 白模未验收';
  await inspect();if(request!==generation)return;
  const videoPath=sourceVideoPath(state.project);
  if(videoPath){sourceImage.hidden=true;imageSelect.hidden=true;sourceVideo.hidden=false;comparison.querySelector('strong').textContent=activeProject.source_kind==='published_image_sequence'?'输入照片序列':'输入视频';sourceVideo.src=assetURL(videoPath);comparison.hidden=false;}else refreshSourceImages();
  if(current)seek(0);
 },dispose(){++generation;pause();clearVideo();currentCloudFrame=null;cloudSnap.hidden=true;smoothLabel.hidden=true;cameraFrames=[];modelCamera=null;current?.dispose();current=null;cloudTrack?.dispose();cloudTrack=null;panel.hidden=true;}};
})(typeof window==='undefined'?globalThis:window);
