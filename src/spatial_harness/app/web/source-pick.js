/* Image clicks use calibrated source rays, never the freely orbiting viewer camera. */
(function(root){
 function intersect(THREE,view,uv,objects){
  const ray=new THREE.Raycaster();ray.setFromCamera(new THREE.Vector2(uv[0]*2-1,1-uv[1]*2),view);
  return ray.intersectObjects(objects,false).find(hit=>{for(let n=hit.object;n;n=n.parent)if(!n.visible||n.userData?.referenceHelper)return false;return true;})||null;
 }
 root.PoohSourcePick={intersect};if(typeof document==='undefined')return;
 const container=document.getElementById('source-video-comparison');if(!container)return;
 const status=document.createElement('span');status.className='source-pick-status';status.textContent='点击画面，定位 3D（相机投影）';container.append(status);
 const marker=document.createElement('span');marker.className='source-pick-marker';marker.hidden=true;marker.textContent='＋';container.append(marker);
 let markerContext=null;
 function clear(){marker.hidden=true;markerContext=null;}
 function reverse(){
  clear();if(container.hidden||!document.body.classList.contains('source-open'))return false;
  const point=state.mark?.samples?.[0]?.point;if(!point)return true;
  try{
   const animation=window.spatialSceneAnimation,source=animation.captureSource();animation.pause();let view;
   if(source.image){const c=source.reference?.calibration;if(!c)throw Error('原图没有配准相机，无法反向定位');const pose=SpatialAnimation.sourceCameraPose(THREE,c);view=new THREE.PerspectiveCamera(50,c.width/c.height,camera.near,camera.far);view.position.copy(pose.position);view.quaternion.copy(pose.quaternion);view.projectionMatrix.copy(SpatialAnimation.projectionMatrix(THREE,c,view.near,view.far));view.projectionMatrixInverse.copy(view.projectionMatrix).invert();view.updateMatrixWorld(true);}
   else{if(!animation.cameraEvidence().length)throw Error('当前版本没有重建相机，无法反向定位');view=animation.shotCamera();}
   const world=new THREE.Vector3(...point),q=world.clone().project(view),uv=[(q.x+1)/2,(1-q.y)/2];
   if(q.z< -1||q.z>1||uv.some(v=>v<0||v>1))throw Error('选中位置在当前原图之外，请切换视角或时间后重试');
   const hit=intersect(THREE,view,uv,meshList);
   if(hit&&hit.point.distanceTo(view.position)+Math.max(span*.0001,.001)<world.distanceTo(view.position))throw Error('此位置在当前机位被白模遮挡，暂不标成可见对应点');
   const media=source.image||source.video,w=media.naturalWidth||media.videoWidth,h=media.naturalHeight||media.videoHeight;
   const r=SpatialSourceDetails.containRect(media.getBoundingClientRect(),w,h),parent=container.getBoundingClientRect();
   marker.style.left=(r.left-parent.left+uv[0]*r.width)+'px';marker.style.top=(r.top-parent.top+uv[1]*r.height)+'px';marker.hidden=false;
   markerContext={project:state.project.id,version:state.project.version,time:animation.state()?.clip_time_seconds,mark:state.mark};
   status.textContent='已在左侧标出对应位置 · 相机投影，待确认';return true;
  }catch(error){status.textContent=error.message;return true;}
 }
 root.poohSourcePick={reverse,clear,refresh(){if(markerContext&&(markerContext.project!==state.project?.id||markerContext.version!==state.project?.version||markerContext.mark!==state.mark||Math.abs((spatialSceneAnimation.state()?.clip_time_seconds??0)-(markerContext.time??0))>.02))clear();}};
 new ResizeObserver(()=>{if(markerContext)reverse();}).observe(container);
 let down=null;
 container.addEventListener('pointerdown',e=>{if(e.button===0&&['VIDEO','IMG'].includes(e.target.tagName))down={x:e.clientX,y:e.clientY,target:e.target};else down=null;});
 container.addEventListener('pointerup',e=>{
  const start=down;down=null;if(!start||start.target!==e.target||Math.hypot(e.clientX-start.x,e.clientY-start.y)>5)return;
  try{
   if(!state.project||state.busy||state.preview||state.layer!=='model')throw Error('请先返回当前白模，再点击原图定位');
   const animation=window.spatialSceneAnimation,source=animation?.captureSource();if(!source)throw Error('输入画面尚未就绪');
   const media=source.image||source.video,w=media.naturalWidth||media.videoWidth,h=media.naturalHeight||media.videoHeight;
   const rect=SpatialSourceDetails.containRect(media.getBoundingClientRect(),w,h),uv=SpatialSourceDetails.pointIn(e.clientX,e.clientY,rect);
   if(!uv)return;animation.pause();let view;
   if(source.image){
    const c=source.reference?.calibration;if(!c)throw Error('这张原图没有配准相机，暂时无法定位 3D');
    const pose=SpatialAnimation.sourceCameraPose(THREE,c);view=new THREE.PerspectiveCamera(50,w/h,camera.near,camera.far);
    view.position.copy(pose.position);view.quaternion.copy(pose.quaternion);view.projectionMatrix.copy(SpatialAnimation.projectionMatrix(THREE,c,view.near,view.far));view.projectionMatrixInverse.copy(view.projectionMatrix).invert();view.updateMatrixWorld(true);
   }else{
    if(!animation.cameraEvidence().length)throw Error('当前画面没有可用的重建相机，暂时无法定位 3D');
    animation.seek(source.clip_time_seconds);view=animation.shotCamera();
   }
   model.updateMatrixWorld(true);const hit=intersect(THREE,view,uv,meshList);
   if(!hit)throw Error('这条视线没有命中白模；此处可能尚未建模或相机未对齐，可框选后要求补建');
   if(!source.image){animation.setFollow(true);}else{releaseViewCamera();target.copy(hit.point);distance=Math.max(camera.near*4,new THREE.Box3().setFromObject(hit.object).getSize(new THREE.Vector3()).length()*1.5);}
   draw();const screen=pointToScreen(hit.point);
   state.mark={mode:'pick',objects:[objectRecord(hit.object)],samples:[recordHit(hit,...screen)],polygon:[],source_image_pick:{method:'calibrated_ray_mesh_intersection',pixel_normalized:uv,reference_id:source.reference?.id||null,video_path:source.path||null,time_seconds:source.time??null,timestamp_basis:source.basis||null,geometry_verified:false}};
   highlight([hit.object],hit.point);updateMark();draw();
   status.textContent='已定位：'+(hit.object.userData.display_name||hit.object.name||'物体')+' · 相机投影，待确认';toast('已在右侧高亮。若不对应，请框选原图反馈错位。');
  }catch(error){status.textContent=error.message;toast(error.message);}
 });
})(globalThis);
