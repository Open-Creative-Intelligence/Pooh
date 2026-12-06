/* 3D region selection: an oriented box in world space marks the part of the scene to refine.
   Unlike screen lasso sampling, it includes occluded geometry and empty space inside the box. */
'use strict';
(()=>{
 if(!THREE.TransformControls||window.poohRegionBox)return;
 const toolbar=document.querySelector('.toolbar');if(!toolbar)return;
 const button=document.createElement('button');button.type='button';button.className='tool tool-icon';button.id='region-box-tool';
 button.title='3D 选区';button.setAttribute('aria-label','3D 选区');button.innerHTML=window.poohIcon('box3d');
 const lasso=toolbar.querySelector('[data-mode="lasso"]');if(lasso)lasso.after(button);else toolbar.append(button);

 const bar=document.createElement('div');bar.id='region-box-bar';bar.hidden=true;bar.setAttribute('role','toolbar');bar.setAttribute('aria-label','3D 选区');
 bar.innerHTML='<strong>3D 选区</strong><span id="region-box-count"></span><div role="group"><button data-gizmo="translate" class="active">移动</button><button data-gizmo="scale">缩放</button><button data-gizmo="rotate">旋转</button></div><button id="region-box-fit">贴合选中物体</button><button id="region-box-done" class="primary">完成</button><button id="region-box-cancel">取消</button>';
 document.querySelector('.viewport-panel').append(bar);

 const material=new THREE.MeshBasicMaterial({color:0x8b7dff,transparent:true,opacity:.1,depthWrite:false});
 const box=new THREE.Mesh(new THREE.BoxGeometry(1,1,1),material);box.name='Pooh region box';box.renderOrder=8;box.userData.referenceHelper=true;
 const edges=new THREE.LineSegments(new THREE.EdgesGeometry(new THREE.BoxGeometry(1,1,1)),new THREE.LineBasicMaterial({color:0x8b7dff,depthTest:false,transparent:true,opacity:.95}));
 edges.renderOrder=9;box.add(edges);box.visible=false;scene.add(box);
 const gizmo=new THREE.TransformControls(camera,renderer.domElement);gizmo.setSpace('local');gizmo.setSize(.8);scene.add(gizmo);
 let editing=false,dragMode=null,countTimer=0;

 const unit=new THREE.Box3(new THREE.Vector3(-.5,-.5,-.5),new THREE.Vector3(.5,.5,.5));
 function corners(b){const out=[];for(const x of [b.min.x,b.max.x])for(const y of [b.min.y,b.max.y])for(const z of [b.min.z,b.max.z])out.push(new THREE.Vector3(x,y,z));return out;}
 function inverse(){box.updateMatrixWorld(true);return box.matrixWorld.clone().invert();}
 // Conservative test: an object counts when its world bounds overlap the oriented box.
 function overlaps(obj,inv){const b=new THREE.Box3().setFromObject(obj);if(b.isEmpty())return false;const local=new THREE.Box3().setFromPoints(corners(b).map(p=>p.applyMatrix4(inv)));return local.intersectsBox(unit);}
 function visibleMeshes(){return meshList.filter(o=>{let p=o;while(p){if(!p.visible)return false;p=p.parent;}return true;});}
 function contents(){
  const inv=inverse(),objects=new Map(),samples=[];
  if(state.layer==='cloud'&&cloud){
   const positions=cloud.geometry.attributes.position,p=new THREE.Vector3(),hits=[];
   const toLocal=inv.clone().multiply(cloud.matrixWorld);
   for(let i=0;i<positions.count;i++){p.fromBufferAttribute(positions,i).applyMatrix4(toLocal);if(Math.abs(p.x)<=.5&&Math.abs(p.y)<=.5&&Math.abs(p.z)<=.5)hits.push(i);}
   const stride=Math.max(1,Math.ceil(hits.length/256));
   for(let k=0;k<hits.length;k+=stride){const world=new THREE.Vector3().fromBufferAttribute(positions,hits[k]).applyMatrix4(cloud.matrixWorld);samples.push({object_id:'reference-cloud',point:world.toArray(),screen:pointToScreen(world),vertex_index:hits[k],source:'region_box_cloud_point'});}
   if(hits.length)objects.set('reference-cloud',cloud);
   return {objects,samples,pointCount:hits.length};
  }
  const center=box.getWorldPosition(new THREE.Vector3());
  for(const obj of visibleMeshes()){if(!overlaps(obj,inv))continue;objects.set(obj.userData.spatial_id,obj);
   if(samples.length<256){const b=new THREE.Box3().setFromObject(obj),c=b.getCenter(new THREE.Vector3());
    // Anchor each object at its bounds centre, clamped into the box so the sample lies inside the region.
    const local=c.clone().applyMatrix4(inv).clamp(unit.min,unit.max).applyMatrix4(box.matrixWorld);
    samples.push({object_id:obj.userData.spatial_id,point:local.toArray(),screen:pointToScreen(local),source:'region_box_object_overlap'});}}
  if(!samples.length)samples.push({object_id:null,point:center.toArray(),screen:pointToScreen(center),source:'region_box_center'});
  return {objects,samples,pointCount:null};
 }
 function hull(points){const p=[...points].sort((a,b)=>a[0]-b[0]||a[1]-b[1]);if(p.length<3)return p;const cross=(o,a,b)=>(a[0]-o[0])*(b[1]-o[1])-(a[1]-o[1])*(b[0]-o[0]);const lower=[],upper=[];for(const q of p){while(lower.length>=2&&cross(lower.at(-2),lower.at(-1),q)<=0)lower.pop();lower.push(q);}for(const q of p.reverse()){while(upper.length>=2&&cross(upper.at(-2),upper.at(-1),q)<=0)upper.pop();upper.push(q);}return lower.slice(0,-1).concat(upper.slice(0,-1));}
 function region(){
  box.updateMatrixWorld(true);
  const world=corners(unit).map(p=>p.applyMatrix4(box.matrixWorld)),aabb=new THREE.Box3().setFromPoints(world);
  return {type:'oriented_box',coordinates:'glTF world, Y up',center:box.position.toArray(),size:box.scale.toArray().map(Math.abs),quaternion:box.quaternion.toArray(),corners:world.map(p=>p.toArray()),aabb:{min:aabb.min.toArray(),max:aabb.max.toArray()}};
 }
 function refreshCount(){
  clearTimeout(countTimer);countTimer=setTimeout(()=>{if(!editing)return;const c=contents();
   $('region-box-count').textContent=c.pointCount!=null?`框内 ${c.pointCount} 个点`:`框内 ${c.objects.size} 个对象`;
   highlight([...c.objects.values()].filter(o=>o!==cloud));draw();},60);
 }
 function fitTo(objects){
  const b=new THREE.Box3();for(const o of objects)b.expandByObject(o);if(b.isEmpty())return false;
  const size=b.getSize(new THREE.Vector3()),pad=Math.max(span*.01,size.length()*.05);
  box.position.copy(b.getCenter(new THREE.Vector3()));box.quaternion.identity();box.scale.set(size.x+pad,size.y+pad,size.z+pad);return true;
 }
 function selectedObjects(){const ids=new Set((state.mark?.objects||[]).map(o=>o.id));return meshList.filter(o=>ids.has(o.userData.spatial_id));}
 function start(){
  if(!state.project)return toast('先导入素材或打开项目');
  if(state.preview)return toast('请先接受修改或返回当前场景');
  if(window.poohSurfaceBrush?.active())window.poohSurfaceBrush.cancel();
  const picked=selectedObjects();clearMark();
  // Start on whatever object sits under the centre of the view, so the box begins around real geometry.
  const centre=typeof screenHit==='function'?screenHit(.5,.5):null;
  // Floors and walls are too big to wrap; for those, set a medium box down on the surface that was hit.
  const large=o=>new THREE.Box3().setFromObject(o).getSize(new THREE.Vector3()).length()>span*.45;
  const under=centre?.object&&!large(centre.object)?[centre.object]:[];
  if(!fitTo(picked)&&!fitTo(under)){const s=Math.max(span*.15,.05);box.quaternion.identity();box.scale.set(s,s,s);
   if(centre?.point){box.position.copy(centre.point);box.position.y+=s/2;}else box.position.copy(target);}
  editing=true;box.visible=true;gizmo.attach(box);setGizmo('translate');setMode('orbit');
  button.classList.add('active');bar.hidden=false;refreshCount();draw();
 }
 function stop(keepBox){editing=false;gizmo.detach();bar.hidden=true;button.classList.remove('active');if(!keepBox)box.visible=false;draw();}
 function finish(){
  const c=contents(),objects=[...c.objects.values()];
  const polygon=hull(corners(unit).map(p=>pointToScreen(p.applyMatrix4(box.matrixWorld))));
  stop(true);
  state.mark={mode:'lasso',shape:'box3d',polygon,objects:objects.map(objectRecord),samples:c.samples,region_3d:region(),
   coverage:'3D oriented box: objects whose bounds overlap the box (including occluded parts) and the empty space inside it; not a segmentation mask'};
  highlight(objects.filter(o=>o!==cloud));updateMark();draw();$('instruction').focus();
  if(!objects.length)toast('框内没有对象；会把这块空间交给 Agent，请描述需要补全或新增的内容');
 }
 function setGizmo(mode){gizmo.setMode(mode);for(const b of bar.querySelectorAll('[data-gizmo]'))b.classList.toggle('active',b.dataset.gizmo===mode);}
 for(const b of bar.querySelectorAll('[data-gizmo]'))b.onclick=()=>setGizmo(b.dataset.gizmo);
 $('region-box-fit').onclick=()=>{if(!fitTo(selectedObjects()))return toast('先用点选选中物体，或直接拖动选区');refreshCount();};
 $('region-box-done').onclick=finish;$('region-box-cancel').onclick=()=>{stop(false);removeHelpers();draw();};
 button.onclick=()=>editing?finish():start();
 // While the gizmo drags, a non-navigation mode keeps the camera still (same approach as the object tools).
 gizmo.addEventListener('dragging-changed',e=>{if(e.value){dragMode=state.mode;state.mode='transform';}else{state.mode=dragMode||'orbit';refreshCount();}});
 // Dragging a scale handle past the centre would flip or flatten the box; keep a usable minimum.
 gizmo.addEventListener('change',()=>{const min=Math.max(span*.01,1e-3);for(const k of ['x','y','z'])box.scale[k]=Math.max(min,Math.abs(box.scale[k]));requestDraw();});
 document.addEventListener('keydown',e=>{if(!editing||e.target.closest?.('input,textarea,select'))return;
  if(e.key==='Escape'){stop(false);removeHelpers();}else if(e.key==='Enter'){e.preventDefault();finish();}});
 // A finished box belongs to the mark: clearing or replacing the mark removes it.
 const baseClear=clearMark;
 clearMark=function(){if(!editing)box.visible=false;return baseClear.apply(this,arguments);};
 const baseSetMode=setMode;
 setMode=function(mode,...rest){if(editing&&['pick','rect','lasso','move'].includes(mode)){stop(false);removeHelpers();}return baseSetMode.call(this,mode,...rest);};
 const baseUpdate=updateMark;
 updateMark=function(){const result=baseUpdate.apply(this,arguments);if(state.mark?.shape==='box3d'){const text=`3D 选区 · ${state.mark.objects.length} 个对象`;$('mark-summary').textContent=text;}else if(!editing)box.visible=false;return result;};
 window.poohRegionBox={start,finish,cancel:()=>{stop(false);removeHelpers();draw();},region,editing:()=>editing};
})();
