/* Surface brush: paint the part of the model to change directly on its surface. Painted
   triangles are tinted and outlined; the selection is sent as the objects touched, every painted
   triangle (world-space vertices), brush dabs on large faces and sample points, so the agent can
   select exactly the same faces in Blender. */
'use strict';
(()=>{
 if(window.poohSurfaceBrush)return;
 const toolbar=document.querySelector('.toolbar');if(!toolbar)return;
 const brushIcon='<svg class="pooh-icon" viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M14.5 4.5 19.5 9.5 11 18l-5-5z"/><path d="M6 13c-2 0-3 1.4-3 3.2 0 1.2-.6 2.1-1.2 2.8 2.8.6 6.2-.2 7.2-3"/></svg>';
 const button=document.createElement('button');button.type='button';button.id='surface-brush-tool';button.className='tool tool-icon';
 button.title='涂抹选区 · 在模型表面画出要修改的地方';button.setAttribute('aria-label','涂抹选区');button.innerHTML=brushIcon;
 const anchor=$('region-box-tool')||toolbar.querySelector('[data-mode="move"]');if(anchor)anchor.before(button);else toolbar.append(button);

 const bar=document.createElement('div');bar.id='surface-brush-bar';bar.hidden=true;bar.setAttribute('role','toolbar');bar.setAttribute('aria-label','涂抹选区');
 bar.innerHTML='<strong>涂抹选区</strong><span id="surface-brush-count"></span><div role="group"><button type="button" data-brush="paint" class="active">涂抹</button><button type="button" data-brush="erase">擦除</button></div><label class="brush-size">笔刷<input type="range" id="surface-brush-size" min="1" max="20" value="4"></label><button type="button" id="surface-brush-clear">清空</button><button type="button" id="surface-brush-done" class="primary">完成</button><button type="button" id="surface-brush-cancel">取消</button>';
 document.querySelector('.viewport-panel').append(bar);

 const fill=new THREE.MeshBasicMaterial({color:0x9cc97c,transparent:true,opacity:.88,depthWrite:false,polygonOffset:true,polygonOffsetFactor:-2,polygonOffsetUnits:-2,side:THREE.DoubleSide});
 // White models need a darker edge than white; a deep green reads on both light and dark surfaces.
 const edge=new THREE.LineBasicMaterial({color:0x4f7d36,transparent:true,opacity:.95,depthTest:true});
 const cursor=new THREE.Mesh(new THREE.RingGeometry(.92,1,48),new THREE.MeshBasicMaterial({color:0xffffff,transparent:true,opacity:.85,depthTest:false,side:THREE.DoubleSide}));
 cursor.renderOrder=20;cursor.visible=false;cursor.userData.referenceHelper=true;scene.add(cursor);
 const layer=new THREE.Group();layer.name='Pooh surface selection';layer.userData.referenceHelper=true;scene.add(layer);
 const picked=new Map();   // mesh -> Set of triangle indices
 const near=new Map();     // mesh -> Set of large triangles a brush mark can reach
 // Brush marks on large faces are painted onto the surface itself: each fragment of those faces measures its
 // world distance to every mark, so a mark wraps curved surfaces and overlapping marks share one outline
 // (green inside, white rim, faint dark halo that keeps the rim readable on light grey).
 const DAB_ROW=1024,dabColor=new THREE.Color(0x9cc97c);
 function dabMaterial(list){list=list.slice(0,DAB_ROW*16);
  const rows=Math.ceil(list.length/DAB_ROW),data=new Float32Array(DAB_ROW*rows*4);
  list.forEach((d,i)=>data.set([d.point.x,d.point.y,d.point.z,d.r],i*4));
  const tex=new THREE.DataTexture(data,DAB_ROW,rows,THREE.RGBAFormat,THREE.FloatType);tex.needsUpdate=true;
  return new THREE.ShaderMaterial({glslVersion:THREE.GLSL3,transparent:true,depthWrite:false,side:THREE.DoubleSide,
   polygonOffset:true,polygonOffsetFactor:-4,polygonOffsetUnits:-4,
   uniforms:{dabs:{value:tex},count:{value:list.length},fillColor:{value:dabColor}},
   vertexShader:'varying vec3 vWorld;void main(){vec4 w=modelMatrix*vec4(position,1.0);vWorld=w.xyz;gl_Position=projectionMatrix*viewMatrix*w;}',
   // three r128 does not declare a GLSL3 colour output for ShaderMaterial; declare it so the tone-mapping and
   // encoding chunks (which write gl_FragColor) match the other selection materials.
   fragmentShader:`precision highp float;precision highp sampler2D;out highp vec4 pc_fragColor;
#define gl_FragColor pc_fragColor
varying vec3 vWorld;uniform sampler2D dabs;uniform int count;uniform vec3 fillColor;
void main(){float f=1e9;for(int i=0;i<${DAB_ROW*16};i++){if(i>=count)break;vec4 d=texelFetch(dabs,ivec2(i%${DAB_ROW},i/${DAB_ROW}),0);f=min(f,distance(vWorld,d.xyz)/d.w);}
 float aa=max(fwidth(f),1e-4);
 float fill=1.0-smoothstep(1.0-aa,1.0+aa,f),rim=1.0-smoothstep(1.1-aa,1.1+aa,f),halo=1.0-smoothstep(1.18-aa,1.18+aa,f);
 vec4 c=vec4(0.0,0.0,0.0,0.22*halo);c=mix(c,vec4(1.0),rim);c=mix(c,vec4(fillColor,0.92),fill);
 if(c.a<0.005)discard;gl_FragColor=c;
 #include <tonemapping_fragment>
 #include <encodings_fragment>
}`});
 }
 const cache=new WeakMap(); // mesh -> {centroids, count, tri(i)->[a,b,c]}
 let active=false,mode='paint',painting=false,prevMode=null,last=null;

 // The brush is a fixed size on screen (8–160 px); in the world it is smaller up close and larger far away.
 bar.title='涂抹：在模型上拖动 · 旋转：空白处拖动，或按住 Option / 空格再拖动 · 平移：右键拖动 · 缩放：滚轮';
 function brushPixels(){return Number($('surface-brush-size').value)*8;}
 function radius(point){const at=point||(cursor.visible?cursor.position:target);
  const depth=Math.max(camera.position.distanceTo(at),camera.near);
  return brushPixels()*2*depth*Math.tan(THREE.MathUtils.degToRad(camera.fov)/2)/Math.max(viewport.clientHeight,1);}
 function triangles(mesh){
  if(cache.has(mesh))return cache.get(mesh);
  const g=mesh.geometry,pos=g.attributes.position,idx=g.index,count=idx?idx.count/3:pos.count/3;
  const centroids=new Float32Array(count*3),reach=new Float32Array(count),v=new THREE.Vector3();
  const tri=i=>idx?[idx.getX(i*3),idx.getX(i*3+1),idx.getX(i*3+2)]:[i*3,i*3+1,i*3+2];
  for(let i=0;i<count;i++){let x=0,y=0,z=0;const ids=tri(i);for(const k of ids){v.fromBufferAttribute(pos,k);x+=v.x;y+=v.y;z+=v.z;}x/=3;y/=3;z/=3;centroids.set([x,y,z],i*3);
   let r=0;for(const k of ids){v.fromBufferAttribute(pos,k);r=Math.max(r,Math.hypot(v.x-x,v.y-y,v.z-z));}reach[i]=r;}
  const data={centroids,reach,count,tri};cache.set(mesh,data);return data;
 }
 function visibleMeshes(){return meshList.filter(o=>o.isMesh&&o.geometry?.attributes?.position&&(()=>{let p=o;while(p){if(!p.visible)return false;p=p.parent;}return true;})());}
 // Every visible mesh near the brush gets the triangles whose centre lies inside the brush sphere.
 const strokes=[];
 // Is the brushed triangle much bigger than the brush (a floor or wall)? Those get round brush marks instead of a whole-face tint.
 function bigFace(object,face){if(!object||face==null)return false;const {reach}=triangles(object);const sc=new THREE.Vector3().setFromMatrixScale(object.matrixWorld);return reach[face]*Math.max(sc.x,sc.y,sc.z)>radius()*1.5;}
 function stamp(point,object,normal,face,batch){
  const r=radius(point),sphere=new THREE.Sphere(point,r*1.2);
  if(mode==='paint'&&object&&!strokes.some(p=>p.point.distanceTo(point)<r*.35))strokes.push({point:point.clone(),object,normal:(normal||new THREE.Vector3(0,1,0)).clone(),r,big:bigFace(object,face),face});
  if(mode==='erase')for(let i=strokes.length-1;i>=0;i--)if(strokes[i].point.distanceTo(point)<r)strokes.splice(i,1);
  for(const mesh of visibleMeshes()){
   const bounds=new THREE.Box3().setFromObject(mesh);if(!bounds.intersectsSphere(sphere))continue;
   const inv=mesh.matrixWorld.clone().invert(),local=point.clone().applyMatrix4(inv);
   const scale=new THREE.Vector3().setFromMatrixScale(mesh.matrixWorld),lr=r/Math.max(scale.x,scale.y,scale.z,1e-6),lr2=lr*lr;
   const {centroids,reach,count,tri}=triangles(mesh),pos=mesh.geometry.attributes.position;let set=picked.get(mesh);
   const t=new THREE.Triangle(),closest=new THREE.Vector3();
   for(let i=0;i<count;i++){const dx=centroids[i*3]-local.x,dy=centroids[i*3+1]-local.y,dz=centroids[i*3+2]-local.z,lim=lr+reach[i];
    const d2=dx*dx+dy*dy+dz*dz;
    // Large triangles are not tinted whole; remember those the mark (with its rim) reaches so it is drawn on them.
    if(reach[i]>lr*1.5){if(mode==='paint'&&d2<=(lr*1.2+reach[i])**2){const [a,b,c]=tri(i);t.a.fromBufferAttribute(pos,a);t.b.fromBufferAttribute(pos,b);t.c.fromBufferAttribute(pos,c);
      if(t.closestPointToPoint(local,closest).distanceToSquared(local)<=lr2*1.44){let s=near.get(mesh);if(!s)near.set(mesh,s=new Set());s.add(i);}}continue;}
    if(d2>lim*lim)continue;
    // Large triangles (floors, walls) count when any part of them is under the brush, not only their centre.
    if(dx*dx+dy*dy+dz*dz>lr2){const [a,b,c]=tri(i);t.a.fromBufferAttribute(pos,a);t.b.fromBufferAttribute(pos,b);t.c.fromBufferAttribute(pos,c);
     if(t.closestPointToPoint(local,closest).distanceToSquared(local)>lr2)continue;}
    if(mode==='paint'){if(!set){set=new Set();picked.set(mesh,set);}set.add(i);}else set?.delete(i);}
   if(set&&!set.size)picked.delete(mesh);
  }
  if(!batch)rebuild();
 }
 // One tinted mesh plus a white outline per painted object; the outline follows edges used by a single painted triangle.
 function rebuild(){
  for(const c of [...layer.children]){layer.remove(c);c.geometry.dispose();if(c.userData.ownMaterial){c.material.uniforms.dabs.value.dispose();c.material.dispose();}}
  let faces=0;const key=v=>v.x.toFixed(5)+','+v.y.toFixed(5)+','+v.z.toFixed(5);
  for(const [mesh,set] of picked){
   const pos=mesh.geometry.attributes.position,{tri}=triangles(mesh),verts=[],edges=new Map(),a=new THREE.Vector3(),b=new THREE.Vector3();
   for(const i of set){const ids=tri(i);for(const k of ids){a.fromBufferAttribute(pos,k);verts.push(a.x,a.y,a.z);}
    for(let e=0;e<3;e++){a.fromBufferAttribute(pos,ids[e]);b.fromBufferAttribute(pos,ids[(e+1)%3]);const ka=key(a),kb=key(b),k=ka<kb?ka+'|'+kb:kb+'|'+ka;
     const hit=edges.get(k);if(hit)hit.n++;else edges.set(k,{n:1,p:[a.x,a.y,a.z,b.x,b.y,b.z]});}}
   faces+=set.size;
   const g=new THREE.BufferGeometry();g.setAttribute('position',new THREE.Float32BufferAttribute(verts,3));
   const m=new THREE.Mesh(g,fill);m.matrixAutoUpdate=false;m.matrix.copy(mesh.matrixWorld);m.renderOrder=6;layer.add(m);
   const line=[];for(const e of edges.values())if(e.n===1)line.push(...e.p);
   const lg=new THREE.BufferGeometry();lg.setAttribute('position',new THREE.Float32BufferAttribute(line,3));
   const l=new THREE.LineSegments(lg,edge);l.matrixAutoUpdate=false;l.matrix.copy(mesh.matrixWorld);l.renderOrder=7;layer.add(l);
  }
  const dabs=strokes.filter(s=>s.big);
  const byMesh=new Map();for(const d of dabs){if(!byMesh.has(d.object))byMesh.set(d.object,[]);byMesh.get(d.object).push(d);}
  for(const [mesh,list] of byMesh){
   const faceSet=new Set(near.get(mesh));for(const d of list)faceSet.add(d.face);
   const pos=mesh.geometry.attributes.position,{tri}=triangles(mesh),verts=[],a=new THREE.Vector3();
   for(const i of faceSet)for(const k of tri(i)){a.fromBufferAttribute(pos,k);verts.push(a.x,a.y,a.z);}
   const g=new THREE.BufferGeometry();g.setAttribute('position',new THREE.Float32BufferAttribute(verts,3));
   const m=new THREE.Mesh(g,dabMaterial(list));m.userData.ownMaterial=true;m.matrixAutoUpdate=false;m.matrix.copy(mesh.matrixWorld);m.renderOrder=7;layer.add(m);}
  const touched=selectedMeshes();
  $('surface-brush-count').textContent=touched.size?`${touched.size} 个物体 · ${faces+new Set(dabs.map(d=>d.object.uuid+':'+d.face)).size} 个面`:'在模型上拖动涂抹 · 空白处拖动旋转';
  requestDraw();
 }
 // Objects touched either by tinted triangles or by brush marks on large faces.
 function selectedMeshes(){const all=new Map();for(const [mesh,set] of picked)all.set(mesh,set.size);
  for(const d of strokes)if(d.big&&!picked.has(d.object))all.set(d.object,new Set(strokes.filter(x=>x.big&&x.object===d.object).map(x=>x.face)).size);return all;}
 function hitNormal(hit){return hit.face?.normal?hit.face.normal.clone().transformDirection(hit.object.matrixWorld):new THREE.Vector3(0,1,0);}
 function hitAtEvent(e){const [x,y]=localPosition(e);return screenHit(x,y);}
 // Navigation while painting: drag on empty space, or hold Option/Alt or Space, to rotate; right-drag pans;
 // the wheel zooms. The orbit controls handle the gesture; the brush steps aside until the button is released.
 let navigating=false,spaceHeld=false;
 function navigate(){navigating=true;state.mode='orbit';cursor.visible=false;renderer.domElement.style.cursor='grabbing';requestDraw();}
 document.addEventListener('keydown',e=>{if(!active||e.code!=='Space'||e.repeat||e.target.closest?.('input,textarea,select,[contenteditable]'))return;spaceHeld=true;e.preventDefault();if(!painting)renderer.domElement.style.cursor='grab';});
 document.addEventListener('keyup',e=>{if(e.code!=='Space')return;spaceHeld=false;if(active&&!navigating)renderer.domElement.style.cursor='none';});
 function onDown(e){if(!active)return;
  if(e.button!==0||e.altKey||spaceHeld){navigate();return;}
  const hit=hitAtEvent(e);if(!hit){navigate();return;}painting=true;renderer.domElement.setPointerCapture(e.pointerId);stamp(hit.point,hit.object,hitNormal(hit),hit.faceIndex);last={point:hit.point.clone(),object:hit.object,normal:hitNormal(hit)};e.preventDefault();}
 function onMove(e){if(!active||navigating)return;const hit=hitAtEvent(e);
  if(hit){const n=hit.face?.normal?hit.face.normal.clone().transformDirection(hit.object.matrixWorld):new THREE.Vector3(0,1,0);
   cursor.visible=true;const hr=radius(hit.point);cursor.position.copy(hit.point).addScaledVector(n,hr*.02);cursor.lookAt(hit.point.clone().add(n));cursor.scale.setScalar(hr);
   if(painting){
    // Fill the gap from the previous brush point so quick strokes stay continuous on the same surface.
    if(last&&last.object===hit.object&&last.normal.dot(n)>.9){const gap=last.point.distanceTo(hit.point),step=radius(hit.point)*.35;
     for(let d=step;d<gap;d+=step)stamp(last.point.clone().lerp(hit.point,d/gap),hit.object,n,hit.faceIndex,true);}
    stamp(hit.point,hit.object,n,hit.faceIndex);last={point:hit.point.clone(),object:hit.object,normal:n};}
   else requestDraw();}
  else if(cursor.visible){cursor.visible=false;requestDraw();}}
 function onUp(e){if(navigating){navigating=false;if(active){state.mode='brush';renderer.domElement.style.cursor=spaceHeld?'grab':'none';}return;}if(!painting)return;painting=false;last=null;if(renderer.domElement.hasPointerCapture(e.pointerId))renderer.domElement.releasePointerCapture(e.pointerId);}
 renderer.domElement.addEventListener('pointerdown',onDown,true);
 renderer.domElement.addEventListener('pointermove',onMove);
 renderer.domElement.addEventListener('pointerup',onUp);
 renderer.domElement.addEventListener('pointerleave',()=>{if(cursor.visible){cursor.visible=false;requestDraw();}});

 function start(){
  if(!state.project)return toast('先导入素材或打开项目');
  if(state.preview)return toast('请先采用或放弃当前结果');
  if(!visibleMeshes().length)return toast('场景里还没有可以涂抹的模型');
  window.poohRegionBox?.editing?.()&&window.poohRegionBox.cancel();
  clearMark();active=true;prevMode=state.mode;setMode('orbit');state.mode='brush';
  renderer.domElement.style.cursor='none';button.classList.add('active');bar.hidden=false;rebuild();
 }
 function stop(keep){active=false;painting=false;cursor.visible=false;bar.hidden=true;button.classList.remove('active');
  state.mode=prevMode&&prevMode!=='brush'?prevMode:'orbit';renderer.domElement.style.cursor='grab';
  if(!keep){picked.clear();near.clear();strokes.length=0;rebuild();}requestDraw();}
 function finish(){
  const touched=selectedMeshes();
  if(!touched.size){toast('先在模型上涂出要修改的地方');return;}
  const objects=[],samples=[],summary=[],all=[];const v=new THREE.Vector3();
  // Exact painted triangles in world space (so the agent can find the same faces in Blender), plus, on
  // faces much larger than the brush, the brush dabs that cover only part of the face.
  const r5=x=>Math.round(x*1e5)/1e5,MAX_TRIS=20000;let budget=MAX_TRIS,truncated=false;
  const worldTri=(mesh,i)=>{const pos=mesh.geometry.attributes.position,out=[];for(const k of triangles(mesh).tri(i)){v.fromBufferAttribute(pos,k).applyMatrix4(mesh.matrixWorld);out.push(r5(v.x),r5(v.y),r5(v.z));}return out;};
  for(const [mesh,faces] of touched){objects.push(objectRecord(mesh));
   const tris=[];for(const i of picked.get(mesh)||[]){if(budget<=0){truncated=true;break;}tris.push(worldTri(mesh,i));budget--;}
   // A mark is listed on every large face it covers (it wraps across face edges on curved surfaces).
   const partial=new Map(),wt=new THREE.Triangle(),cp=new THREE.Vector3(),cand=[...new Set([...(near.get(mesh)||[]),...strokes.filter(d=>d.big&&d.object===mesh).map(d=>d.face)])];
   const tri3=new Map(cand.map(i=>{const t=worldTri(mesh,i);return [i,{t,tr:new THREE.Triangle(new THREE.Vector3(t[0],t[1],t[2]),new THREE.Vector3(t[3],t[4],t[5]),new THREE.Vector3(t[6],t[7],t[8]))}];}));
   for(const d of strokes)if(d.big&&d.object===mesh)for(const i of cand){const e=tri3.get(i);if(i!==d.face&&e.tr.closestPointToPoint(d.point,cp).distanceTo(d.point)>d.r)continue;
    if(!partial.has(i))partial.set(i,{triangle:e.t,dabs:[]});const p=partial.get(i);if(p.dabs.length<400)p.dabs.push([r5(d.point.x),r5(d.point.y),r5(d.point.z),r5(d.r)]);}
   summary.push({id:mesh.userData.spatial_id,name:mesh.userData.display_name||mesh.name,mesh_name:mesh.name,faces:Math.max(1,faces),triangles:tris,partial:[...partial.values()].slice(0,200)});}
  // Brushed points describe the area precisely; painted triangle centres fill in when strokes are sparse.
  for(const st of strokes)if(touched.has(st.object))all.push({object_id:st.object.userData.spatial_id,point:st.point.toArray()});
  if(all.length<12)for(const [mesh,set] of picked){const {centroids}=triangles(mesh);for(const i of set){v.set(centroids[i*3],centroids[i*3+1],centroids[i*3+2]).applyMatrix4(mesh.matrixWorld);all.push({object_id:mesh.userData.spatial_id,point:v.toArray()});}}
  const stride=Math.max(1,Math.ceil(all.length/240));
  for(let i=0;i<all.length;i+=stride){const p=new THREE.Vector3(...all[i].point);samples.push({...all[i],screen:pointToScreen(p),source:'surface_brush'});}
  const box=new THREE.Box3();for(const s of all)box.expandByPoint(new THREE.Vector3(...s.point));
  stop(true);
  state.mark={mode:'lasso',shape:'surface',polygon:[],objects,samples,
   surface_selection:{objects:summary,bounds:{min:box.min.toArray(),max:box.max.toArray()},coordinates:'glTF world, Y up',truncated},
   coverage:'Painted on the model surface: the listed triangles of each object; edit only the painted area unless the request says otherwise'};
  updateMark();draw();$('instruction')?.focus();
  if(truncated)toast(`涂抹的面超过 ${MAX_TRIS} 个，超出部分只按范围和采样点发送；需要精确的话，分几次涂小一点的区域`);
 }
 for(const b of bar.querySelectorAll('[data-brush]'))b.onclick=()=>{mode=b.dataset.brush;for(const x of bar.querySelectorAll('[data-brush]'))x.classList.toggle('active',x===b);};
 $('surface-brush-size').oninput=()=>{cursor.scale.setScalar(radius());requestDraw();};
 $('surface-brush-clear').onclick=()=>{picked.clear();near.clear();strokes.length=0;rebuild();};
 $('surface-brush-done').onclick=finish;$('surface-brush-cancel').onclick=()=>stop(false);
 button.onclick=()=>active?finish():start();
 document.addEventListener('keydown',e=>{if(!active||e.target.closest?.('input,textarea,select'))return;
  if(e.key==='Escape')stop(false);else if(e.key==='Enter'){e.preventDefault();finish();}
  else if(e.key==='['||e.key===']'){const s=$('surface-brush-size');s.value=String(Number(s.value)+(e.key===']'?1:-1));s.oninput();}
  else if(e.key==='e'){bar.querySelector(`[data-brush="${mode==='paint'?'erase':'paint'}"]`).click();}});
 // The painted overlay belongs to the mark: clearing the mark (or picking another tool) removes it.
 const baseClear=clearMark;clearMark=function(){if(!active){picked.clear();near.clear();strokes.length=0;rebuild();}return baseClear.apply(this,arguments);};
 const baseSetMode=setMode;setMode=function(m,...rest){if(active&&m!=='orbit')stop(false);return baseSetMode.call(this,m,...rest);};
 const baseUpdate=updateMark;updateMark=function(){const r=baseUpdate.apply(this,arguments);
  if(state.mark?.shape==='surface'){const n=state.mark.surface_selection.objects.length;const text=`涂抹选区 · ${n} 个物体`;$('mark-summary').textContent=text;window.poohChat?.sync();}
  return r;};
 window.poohSurfaceBrush={start,finish,cancel:()=>stop(false),active:()=>active,painted:()=>active?selectedMeshes().size:0};
})();
