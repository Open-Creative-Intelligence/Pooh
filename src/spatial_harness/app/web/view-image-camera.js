/* A small viewfinder rendered with the workbench renderer; it never owns another WebGL context. */
'use strict';
window.poohImageCamera=(()=>{
 const C=window.PoohImageCanvasCore;
 const previewKey=f=>JSON.stringify([f.pose,f.time,f.aspect,f.director,model?.uuid,state.project?.version]);
 function current(){
  window.poohShotMode?.pause();window.spatialSceneAnimation?.pause();
  const shot=window.poohShotMode,picture=shot?.picture(),at=picture?.t??window.spatialSceneAnimation?.state()?.clip_time_seconds??0;
  const pose=picture?shot.poseOf(picture.camera,at):{position:camera.position.toArray(),quaternion:camera.quaternion.toArray(),fov:camera.fov,projection_matrix:camera.projectionMatrix.toArray(),target:target.toArray()};
  if(picture)pose.projection_matrix=picture.three.projectionMatrix.toArray();
  const f=C.freeze(pose,at,picture?shot.outputAspect():camera.aspect,picture?.name||'当前机位',picture?.camera);f.frozen=false;f.director=!!shot?.active();return f;
 }
 function frameFor(pin){const shot=window.poohShotMode,c=window.poohStage.doc.cameras.find(c=>c.id===pin.camera),pose=shot.poseOf(pin.camera,pin.t);const cam=camera.clone();shot.applyPose(cam,pose,shot.outputAspect());pose.projection_matrix=cam.projectionMatrix.toArray();const f=C.freeze(pose,pin.t,shot.outputAspect(),c.name,pin.camera);f.id=pin.id||f.id;f.pinId=pin.id;return f;}
 function render(f,canvas){
  const cam=camera.clone(),p=f.pose;cam.position.fromArray(p.position);cam.quaternion.fromArray(p.quaternion);cam.fov=p.fov;cam.aspect=f.aspect;cam.updateProjectionMatrix();if(p.projection_matrix)cam.projectionMatrix.fromArray(p.projection_matrix);cam.projectionMatrixInverse.copy(cam.projectionMatrix).invert();cam.updateMatrixWorld(true);
  const w=480,h=Math.round(w/f.aspect),rt=new THREE.WebGLRenderTarget(w,h),save={target:renderer.getRenderTarget(),viewport:renderer.getViewport(new THREE.Vector4()),scissor:renderer.getScissor(new THREE.Vector4()),test:renderer.getScissorTest()};
  rt.texture.encoding=renderer.outputEncoding;const animation=window.spatialSceneAnimation,previous=animation?.state()?.clip_time_seconds;
  try{animation?.seek?.(f.time);renderer.setRenderTarget(rt);renderer.setScissorTest(false);const draw=()=>poohSceneTools.renderShot(renderer,cam);if(f.director!==false&&window.poohStage?.ready?.())poohStage.frame(f.time,()=>poohStage.without(p.pov,draw),p);else draw();const bytes=new Uint8Array(w*h*4);renderer.readRenderTargetPixels(rt,0,0,w,h,bytes);canvas.width=w;canvas.height=h;const ctx=canvas.getContext('2d'),data=ctx.createImageData(w,h);for(let y=0;y<h;y++)data.data.set(bytes.subarray((h-1-y)*w*4,(h-y)*w*4),y*w*4);ctx.putImageData(data,0,0);f.preview=canvas.toDataURL('image/png');f.previewKey=previewKey(f);}
  finally{renderer.setRenderTarget(save.target);renderer.setViewport(save.viewport);renderer.setScissor(save.scissor);renderer.setScissorTest(save.test);rt.dispose();if(previous!=null)animation.seek?.(previous);}
 }
 function bind(f,canvas,onchange){
  let drag=null;
  const update=()=>{delete f.pose.projection_matrix;f.snapshot=null;render(f,canvas);onchange();};
  canvas.oncontextmenu=e=>e.preventDefault();canvas.onpointerdown=e=>{if(window.poohImageCanvas?.panning())return;e.stopPropagation();if(f.frozen)return;drag={x:e.clientX,y:e.clientY,button:e.button};canvas.setPointerCapture(e.pointerId);};
  canvas.onpointermove=e=>{if(!drag||f.frozen)return;const dx=(e.clientX-drag.x)*.008,dy=(e.clientY-drag.y)*.008;drag.x=e.clientX;drag.y=e.clientY;const eye=new THREE.Vector3().fromArray(f.pose.position),focus=new THREE.Vector3().fromArray(f.pose.target||target.toArray()),q=new THREE.Quaternion().fromArray(f.pose.quaternion),delta=eye.clone().sub(focus);
   if(drag.button===2){const move=new THREE.Vector3(-dx,dy,0).applyQuaternion(q).multiplyScalar(Math.max(.1,delta.length()));eye.add(move);focus.add(move);}else{const sphere=new THREE.Spherical().setFromVector3(delta);sphere.theta-=dx;sphere.phi=Math.max(.05,Math.min(Math.PI-.05,sphere.phi-dy));eye.copy(focus).add(new THREE.Vector3().setFromSpherical(sphere));}
   const temp=camera.clone();temp.position.copy(eye);temp.lookAt(focus);f.pose={...f.pose,position:eye.toArray(),quaternion:temp.quaternion.toArray(),target:focus.toArray()};update();};
  canvas.onpointerup=canvas.onpointercancel=()=>drag=null;
  canvas.onwheel=e=>{e.preventDefault();e.stopPropagation();if(f.frozen)return;const focus=new THREE.Vector3().fromArray(f.pose.target||target.toArray()),eye=new THREE.Vector3().fromArray(f.pose.position);eye.sub(focus).multiplyScalar(Math.exp(e.deltaY*.001)).add(focus);f.pose.position=eye.toArray();update();};
  if(f.preview&&f.previewKey===previewKey(f)){const img=new Image();img.onload=()=>{canvas.width=img.width;canvas.height=img.height;canvas.getContext('2d').drawImage(img,0,0);};img.src=f.preview;}else render(f,canvas);return update;
 }
 return {current,frameFor,render,bind};
})();
