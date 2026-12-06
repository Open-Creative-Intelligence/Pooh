/* Source regions are evidence, not geometry. Drop records intent without editing the scene. */
(()=>{
 const clone=x=>JSON.parse(JSON.stringify(x));
 function containRect(rect,width,height){
  const scale=Math.min(rect.width/width,rect.height/height),w=width*scale,h=height*scale;
  return {left:rect.left+(rect.width-w)/2,top:rect.top+(rect.height-h)/2,width:w,height:h};
 }
 function pointIn(clientX,clientY,rect){
  const x=(clientX-rect.left)/rect.width,y=(clientY-rect.top)/rect.height;
  return x>=0&&x<=1&&y>=0&&y<=1?[x,y]:null;
 }
 function cropBox(a,b){return [Math.min(a[0],b[0]),Math.min(a[1],b[1]),Math.max(a[0],b[0]),Math.max(a[1],b[1])];}
 function renderRect(rect,size,view){return {left:rect.left+view.x/size.x*rect.width,top:rect.top+(size.y-view.y-view.w)/size.y*rect.height,width:view.z/size.x*rect.width,height:view.w/size.y*rect.height};}
 function existingReference(project,source,frames=[]){
  const refs=project.references||[];
  if(project.source_kind==='published_image_sequence'){
   const t=source.clip_time_seconds??source.time;
   const frame=frames.filter(f=>f.clip_time_seconds<=t+1e-7).at(-1);
   if(!frame)return null;
   // Match explicit calibration, never assume reference-array order is frame order.
   const matches=refs.filter(r=>r.calibration&&JSON.stringify(r.calibration)===JSON.stringify(frame.calibration));
   return matches.length===1?matches[0]:null;
  }
  return refs.find(r=>r.source_video?.path===source.path&&r.source_video.timestamp_basis===source.basis&&Math.abs(r.source_video.time_seconds-source.time)<1e-7)||null;
 }
 globalThis.SpatialSourceDetails={containRect,pointIn,cropBox,renderRect,existingReference};
 if(typeof document==='undefined')return;
 let pending=null,armed=false,dragging=false,selection=null,start=null,epoch=0,projectKey=null;
 const key=()=>state.project?state.project.id+':'+state.project.version:null;
 const dock=el('aside','source-detail-dock');dock.hidden=true;dock.setAttribute('aria-label','本次细节参考');
 const card=el('div','source-detail-card'),preview=el('canvas'),caption=el('p','small'),hint=el('p','small');
 const intent=el('select');intent.setAttribute('aria-label','细节用途');
 for(const [value,label] of [['refine','按细节修改已有物体'],['add','按细节添加新物体']]){const o=el('option','',label);o.value=value;intent.append(o);}
 preview.draggable=true;preview.title='拖到右侧 3D 物体或位置';
 const place=button('点选 3D 放置',()=>{if(!pending)return;armed=true;hint.textContent='请在右侧 3D 画面点击目标；Esc 取消。';});
 const cancel=button('取消选区',()=>resetPending());
 const pins=el('div','source-detail-pins');let pinItems=[];
 const rows=el('div','source-detail-rows');card.append(preview,caption,intent,place,cancel,hint);dock.append(card,rows);viewport.append(dock,pins);
 const comparison=$('source-video-comparison');
 const frameButton=button('批注原图 · 框 / 箭头',async()=>{try{if(!window.poohAnnotations)throw Error('批注工具未加载，请刷新页面');await window.poohAnnotations.openSource();}catch(e){toast(e.message);}});frameButton.className='source-detail-video-button';
 const regionCanvas=el('canvas','source-detail-overlay');regionCanvas.hidden=true;
 if(comparison){comparison.append(frameButton,regionCanvas);}
 function resetPending(){epoch++;pending=null;armed=false;dragging=false;selection=null;start=null;regionCanvas.hidden=true;frameButton.textContent='批注原图 · 框 / 箭头';render();}
 function assertEditable(){if(!state.project||state.preview||state.busy)throw Error('请先返回当前场景或接受候选，再选择细节');if(state.layer!=='model')throw Error('请切换到白模视图后放置细节');}
 function render(){
  card.hidden=!pending;const regions=window.spatialEvidencePicks?.regions()||[];
  rows.replaceChildren();pins.replaceChildren();pinItems=[];
  regions.forEach((item,index)=>{if(!item.placement)return;
   const p=item.placement,number=index+1,ref=(state.project.references||[]).find(r=>r.id===item.reference_id);
   const row=el('div','source-detail-row');
   if(ref){const thumb=el('div','source-detail-thumb'),img=el('img');const [x,y,x2,y2]=item.bbox;img.src=assetURL(ref.path);img.alt='参考细节 '+number;img.style.cssText=`position:absolute;width:${100/(x2-x)}%;height:${100/(y2-y)}%;max-width:none;left:${-100*x/(x2-x)}%;top:${-100*y/(y2-y)}%`;thumb.append(img);row.append(thumb);}
   const at=Number.isFinite(p.scene_time_seconds)?` · ${p.scene_time_seconds.toFixed(2)} 秒`:'';
   row.append(el('span','small',`#${number} `+(p.intent==='add'?'添加':'修改')+' → '+(p.object?.name||'空白处（深度待确定）')+at));
   const locate=()=>{window.spatialSceneAnimation?.pause();if(Number.isFinite(p.scene_time_seconds)){const view=window.spatialSceneAnimation?.state();window.spatialSceneAnimation?.restore({...view,clip_time_seconds:p.scene_time_seconds});}draw();};
   row.append(button('查看位置',locate),button('移除',()=>window.spatialEvidencePicks.remove(index)));rows.append(row);
   const pin=button(String(number),locate);pin.className='source-detail-pin';pin.title=`参考 #${number}`+at+(p.point?' · 放置时的空间位置':' · 屏幕位置，深度待确定');pins.append(pin);pinItems.push({pin,placement:p});
  });dock.hidden=!pending&&!rows.children.length;updatePins();
 }
 function updatePins(){
  if(!pinItems.length)return;
  const rect=renderRect(renderer.domElement.getBoundingClientRect(),renderer.getSize(new THREE.Vector2()),renderer.getViewport(new THREE.Vector4())),parent=viewport.getBoundingClientRect(),now=window.spatialSceneAnimation?.state()?.clip_time_seconds;
  for(const {pin,placement:p} of pinItems){
   let x,y,visible=!state.preview&&state.layer==='model';
   if(Number.isFinite(p.scene_time_seconds)&&Number.isFinite(now)&&Math.abs(now-p.scene_time_seconds)>.08)visible=false;
   if(p.point){const q=new THREE.Vector3(...p.point).project(camera);x=(q.x+1)/2;y=(1-q.y)/2;visible=visible&&q.z>=-1&&q.z<=1;}else{[x,y]=p.screen;}
   pin.hidden=!visible||x<0||x>1||y<0||y>1;
   pin.style.left=(rect.left-parent.left+x*rect.width)+'px';pin.style.top=(rect.top-parent.top+y*rect.height)+'px';
  }

 }
 function setDetail(ref,bbox,image){
  assertEditable();const c=document.createElement('canvas'),w=image.naturalWidth||image.width,h=image.naturalHeight||image.height;
  const sw=w*(bbox[2]-bbox[0]),sh=h*(bbox[3]-bbox[1]),scale=Math.min(1,240/sw,140/sh);
  c.width=Math.max(1,Math.round(sw*scale));c.height=Math.max(1,Math.round(sh*scale));c.getContext('2d').drawImage(image,w*bbox[0],h*bbox[1],sw,sh,0,0,c.width,c.height);
  pending={key:key(),reference_id:ref.id,bbox:[...bbox],name:ref.name};projectKey=key();
  preview.width=c.width;preview.height=c.height;preview.getContext('2d').drawImage(c,0,0);
  caption.textContent=(ref.source_video?`视频 ${ref.source_video.time_seconds.toFixed(3)} 秒`:'原图细节')+' · 已选中，提交时附上';
  hint.textContent='此选区会随生成提交；可选：拖到 3D 补充位置。';$('reference-panel').hidden=true;render();
 }
 $('reference-drag-detail').onclick=()=>{try{
  const c=currentReferenceCrop(),img=$('reference-image');
  if(!c||!img.complete||!img.naturalWidth)throw Error('请先在原图上框选细节');
  const ref=(state.project.references||[]).find(r=>r.id===c.reference_id);if(!ref)throw Error('参考图已失效');
  resetPending();setDetail(ref,c.bbox,img);
 }catch(e){toast(e.message);}};
 async function beginVideo(){
  window.poohObjectPrompts?.cancel();
  if(selection){resetPending();return;}
  assertEditable();const source=window.spatialSceneAnimation?.captureSource?.();
  if(!source)throw Error('当前没有可框选的输入画面');
  if(source.image){
   resetPending();const frozen=document.createElement('canvas');frozen.width=source.image.naturalWidth;frozen.height=source.image.naturalHeight;frozen.getContext('2d').drawImage(source.image,0,0);
   selection={key:key(),reference:source.reference,frozen,bbox:null};projectKey=key();frameButton.textContent='取消框选';regionCanvas.hidden=false;paintSelection();return;
  }
  let frames=window.spatialSceneAnimation?.cameraEvidence?.()||[];
  if(!frames.length&&state.project.source_kind==='published_image_sequence'&&state.project.camera_timeline){
   const project=key(),stamp=epoch;
   const timeline=await SpatialAnimation.loadCameraTimeline(state.project,path=>api(assetURL(path)));
   if(project!==key()||stamp!==epoch)return;
   frames=timeline?.frames||[];
  }
  const existing=existingReference(state.project,source,frames);
  if(existing){
   resetPending();const stamp=epoch,project=key();frameButton.disabled=true;
   try{
    const image=new Image();image.src=assetURL(existing.path);await image.decode();
    if(stamp!==epoch||project!==key())return;
    const frozen=document.createElement('canvas');frozen.width=image.naturalWidth;frozen.height=image.naturalHeight;frozen.getContext('2d').drawImage(image,0,0);
    selection={key:project,reference:existing,frozen,bbox:null};projectKey=project;frameButton.textContent='取消框选';regionCanvas.hidden=false;paintSelection();
   }finally{frameButton.disabled=false;}
   return;
  }
  const video=(state.project.videos||[]).find(v=>v.path===source.path);
  if(!video)throw Error('当前视频尚未登记为项目输入，请先在“输入素材”中添加');
  resetPending();window.spatialSceneAnimation.pause();
  const frozen=document.createElement('canvas'),ratio=Math.min(1,1920/source.video.videoWidth);
  frozen.width=Math.round(source.video.videoWidth*ratio);frozen.height=Math.round(source.video.videoHeight*ratio);
  frozen.getContext('2d').drawImage(source.video,0,0,frozen.width,frozen.height);
  selection={key:key(),projectId:state.project.id,video:clone(video),time:source.time,basis:source.basis,frozen,bbox:null};projectKey=key();
  frameButton.textContent='取消框选';regionCanvas.hidden=false;paintSelection();toast('在左侧画面拖动框选；松开后可把细节拖到 3D。');
 }
 function paintSelection(){
  if(!selection)return;const rect=comparison.getBoundingClientRect();regionCanvas.width=Math.max(1,Math.round(rect.width));regionCanvas.height=Math.max(1,Math.round(rect.height));
  const g=regionCanvas.getContext('2d'),r=containRect({left:0,top:0,width:regionCanvas.width,height:regionCanvas.height},selection.frozen.width,selection.frozen.height);
  g.fillStyle='#111';g.fillRect(0,0,regionCanvas.width,regionCanvas.height);g.drawImage(selection.frozen,r.left,r.top,r.width,r.height);
  if(selection.bbox){const [a,b,c,d]=selection.bbox;g.strokeStyle='#ffb36a';g.fillStyle='#ffb36a33';g.lineWidth=2;g.fillRect(r.left+a*r.width,r.top+b*r.height,(c-a)*r.width,(d-b)*r.height);g.strokeRect(r.left+a*r.width,r.top+b*r.height,(c-a)*r.width,(d-b)*r.height);}
 }
 function sourcePoint(e){return selection&&pointIn(e.clientX,e.clientY,containRect(regionCanvas.getBoundingClientRect(),selection.frozen.width,selection.frozen.height));}
 regionCanvas.onpointerdown=e=>{if(e.button!==0||!selection)return;e.preventDefault();start=sourcePoint(e);if(start)regionCanvas.setPointerCapture(e.pointerId);};
 regionCanvas.onpointermove=e=>{if(!start||!selection)return;const p=sourcePoint(e);if(p){selection.bbox=cropBox(start,p);paintSelection();}};
 regionCanvas.onpointercancel=()=>{start=null;};
 regionCanvas.onpointerup=async e=>{
  if(!start||!selection)return;const p=sourcePoint(e),a=start;start=null;if(!p)return;
  const bbox=cropBox(a,p);if(bbox[2]-bbox[0]<.01||bbox[3]-bbox[1]<.01){toast('请框选稍大的细节区域');return;}
  const frozen=selection,stamp=++epoch;selection=null;regionCanvas.hidden=true;frameButton.textContent='正在保存细节…';frameButton.disabled=true;
  try{
   if(frozen.reference){if(key()===frozen.key)setDetail(frozen.reference,bbox,frozen.frozen);return;}
   const blob=await new Promise(r=>frozen.frozen.toBlob(r,'image/jpeg',.94));if(!blob)throw Error('无法截取这一帧');
   if(stamp!==epoch||key()!==frozen.key)return;
   const ref=await api(`/api/projects/${frozen.projectId}/references`,{method:'POST',headers:{'x-filename':encodeURIComponent(`细节参考 @ ${frozen.time.toFixed(3)}s.jpg`),'x-video-id':frozen.video.id,'x-video-time':String(frozen.time),'x-video-time-basis':frozen.basis},body:blob});
   if(stamp!==epoch||key()!==frozen.key)return;
   state.project.references=[...(state.project.references||[]),ref];renderReferences(ref.id);setDetail(ref,bbox,frozen.frozen);
  }catch(error){toast(error.message);}finally{frameButton.disabled=false;frameButton.textContent='批注原图 · 框 / 箭头';}
 };
 function placeAt(e){
  assertEditable();if(!pending||pending.key!==key())throw Error('项目或版本已变化，请重新选取细节');
  window.spatialSceneAnimation?.pause();draw();
  const rect=renderRect(renderer.domElement.getBoundingClientRect(),renderer.getSize(new THREE.Vector2()),renderer.getViewport(new THREE.Vector4()));
  const p=pointIn(e.clientX,e.clientY,rect);if(!p)throw Error('请放到右侧的 3D 画面内');
  const hit=hitAt(...p);if(!hit&&intent.value==='refine')throw Error('没有命中模型；请选择一个物体，或改为“添加新物体”');
  const at=window.spatialSceneAnimation?.state()?.clip_time_seconds;
  const placement={scene_version:state.project.version,intent:intent.value,method:hit?'surface_hit':'screen_ray',screen:p,ray_origin:raycaster.ray.origin.toArray(),ray_direction:raycaster.ray.direction.toArray(),scene_time_seconds:Number.isFinite(at)?at:null};
  if(hit){placement.point=hit.point.toArray();placement.object=objectRecord(hit.object);}
  window.spatialEvidencePicks.add({reference_id:pending.reference_id,bbox:[...pending.bbox],target:hit?.object.userData.display_name||'新物体',note:$('evidence-note').value.trim(),placement});
  if(hit){highlight([hit.object],hit.point);draw();}
  resetPending();$('instruction').focus();toast('已附上原图细节和 3D 位置。填写要求后点击生成，将更新当前项目的候选版本。');
 }
 preview.ondragstart=e=>{if(!pending)return;e.dataTransfer.setData('application/x-pooh-detail','local');e.dataTransfer.effectAllowed='copy';dragging=true;};
 preview.ondragend=()=>{dragging=false;};
 renderer.domElement.addEventListener('dragover',e=>{if(dragging&&pending){e.preventDefault();e.dataTransfer.dropEffect='copy';}});
 renderer.domElement.addEventListener('drop',e=>{if(!dragging||!pending)return;e.preventDefault();dragging=false;try{placeAt(e);}catch(error){toast(error.message);}});
 renderer.domElement.addEventListener('pointerdown',e=>{if(!armed)return;e.preventDefault();e.stopImmediatePropagation();try{placeAt(e);}catch(error){toast(error.message);}},true);
 document.addEventListener('keydown',e=>{if(e.key==='Escape'&&(pending||selection)){resetPending();e.preventDefault();}});
 window.spatialSourceDetails={submissionRegions(){
  if(frameButton.disabled||selection)throw Error('请先完成画面框选并等待参考帧保存，再提交');
  if(!pending)return [];
  if(pending.key!==key())throw Error('场景版本已变化，请重新框选');
  return [{reference_id:pending.reference_id,bbox:[...pending.bbox],target:'用户框选的图像区域',note:'以此原图选区为主要修改依据；未指定三维放置位置，请结合整帧与场景确定对应区域。'}];
 },updatePins,cancel:resetPending,refresh(){if(projectKey&&projectKey!==key()){projectKey=key();resetPending();}else render();}};
 render();
})();
