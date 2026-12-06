/* Numbered markers let the user point out locations to the director agent. Each marker sits on the 3D model and stays
   put when the view turns, and carries what was hit (object, actor or camera) with world coordinates. Marks live in
   this page, per project, until they are removed; they are never part of the model, the film or an export. */
'use strict';
(()=>{
 const stage=window.poohStage,shot=window.poohShotMode;if(!stage||!shot||window.poohMarks)return;
 const V=(x=0,y=0,z=0)=>new THREE.Vector3(x,y,z),canvas=renderer.domElement,INK=new THREE.Color(0xff2f7b).convertSRGBToLinear(),KINDS={point:'点',arrow:'箭头',area:'圈',line:'线'};
 const group=new THREE.Group();group.name='Pooh marks';group.userData.referenceHelper=true;group.visible=false;scene.add(group);
 let pen=null,drag=null,project='',changed=()=>{};const byProject=new Map();
 const marks=()=>{const id=state.project?.id||'';if(id!==project){project=id;queueMicrotask(()=>{draw_();changed();});}if(!byProject.has(id))byProject.set(id,[]);return byProject.get(id);};
 const symbol=n=>n<=20?String.fromCharCode(0x245f+n):'('+n+')';
 function badge(n){const c=document.createElement('canvas');c.width=c.height=64;const g=c.getContext('2d');g.fillStyle='#ff4d8d';g.beginPath();g.arc(32,32,29,0,7);g.fill();g.lineWidth=4;g.strokeStyle='#fff';g.stroke();g.fillStyle='#fff';g.font='600 '+(n>9?30:36)+'px Inter,sans-serif';g.textAlign='center';g.textBaseline='middle';g.fillText(n,32,34);
  const tex=new THREE.CanvasTexture(c);tex.encoding=THREE.sRGBEncoding;const s=new THREE.Sprite(new THREE.SpriteMaterial({map:tex,depthTest:false,toneMapped:false}));s.renderOrder=16;s.userData.badge=true;return s;}
 function path(points,close){const p=points.map(q=>V(...q));if(close&&p.length)p.push(p[0].clone());const o=new THREE.Line(new THREE.BufferGeometry().setFromPoints(p),new THREE.LineBasicMaterial({color:INK,depthTest:false,toneMapped:false}));o.renderOrder=15;o.frustumCulled=false;return o;}
 function tip(a,b){const m=new THREE.Mesh(new THREE.ConeGeometry(.45,1.3,14),new THREE.MeshBasicMaterial({color:INK,depthTest:false,toneMapped:false}));m.position.set(...b);const d=V(...b).sub(V(...a));if(d.lengthSq()>1e-9)m.quaternion.setFromUnitVectors(V(0,1,0),d.normalize());m.renderOrder=15;m.userData.tip=true;return m;}
 function shapes(m){const out=[];if(m.kind==='arrow')out.push(path(m.points),tip(m.points[0],m.points[1]));if(m.kind==='line'){out.push(path(m.points));const n=m.points.length;out.push(tip(m.points[n-2],m.points[n-1]));}if(m.kind==='area')out.push(path(m.points,true));const s=badge(m.n);s.position.set(...m.points[0]);s.userData.mark=m;out.push(s);return out;}
 function clear3d(){for(const o of [...group.children]){group.remove(o);o.geometry?.dispose?.();o.material?.map?.dispose();o.material?.dispose();}}
 function draw_(){clear3d();for(const m of marks())if(!m.frame)group.add(...shapes(m));if(drag?.points?.length>1&&!drag.picture)group.add(path(drag.points,drag.kind==='area'));requestDraw();}
 // A mark on an actor or camera moves with it.
 function anchor(m){if(m.actor){const f=stage.info().feet.find(f=>f.id===m.actor);if(f)return [f.position[0],f.position[1]+1.95*f.scale,f.position[2]];}if(m.camera){const c=shot.cameraList().find(c=>c.id===m.camera);if(c)return c.position;}return m.points[0];}
 function size(){
  const plan=stage.planView(),per=plan?plan.half*2/Math.max(1,viewport.clientHeight):2*Math.tan(camera.fov*Math.PI/360)/Math.max(1,viewport.clientHeight);
  for(const o of group.children){const k=plan?per:per*Math.max(1e-6,camera.position.distanceTo(o.position));if(o.userData.badge){o.position.set(...anchor(o.userData.mark));o.scale.setScalar(k*26);}else if(o.userData.tip)o.scale.setScalar(k*13);}
 }
 const base=window.draw;
 window.draw=function(){const on=shot.active()&&!shot.info().exporting;group.visible=on&&!shot.info().lookThrough;if(group.visible)size();const out=base.apply(this,arguments);overlay();return out;};
 // Marks drawn on the picture of a camera: an overlay over the viewfinder, shown at their own moment.
 const NS='http://www.w3.org/2000/svg',over=document.createElementNS(NS,'svg');over.id='marks-picture';over.setAttribute('viewBox','0 0 1 1');over.setAttribute('preserveAspectRatio','none');document.body.append(over);
 const labels=document.createElement('div');labels.id='marks-labels';document.body.append(labels);
 function svgPath(points,close){const p=document.createElementNS(NS,'path');p.setAttribute('d','M'+points.map(q=>q.map(v=>v.toFixed(4)).join(' ')).join('L')+(close?'Z':''));return p;}
 function arrowHead(a,b,k){const d=[(b[0]-a[0])*k,b[1]-a[1]],l=Math.hypot(...d)||1,n=[d[0]/l*.03,d[1]/l*.03],s=[-n[1]*.55,n[0]*.55];return svgPath([[b[0]-(n[0]-s[0])/k,b[1]-n[1]+s[1]],b,[b[0]-(n[0]+s[0])/k,b[1]-n[1]-s[1]]]);}
 function strokes(kind,points,k){if(kind==='free')return points.length>1?[svgPath(points)]:[];if(kind==='area')return [svgPath(points,true)];if(kind==='line')return points.length>1?[svgPath(points),arrowHead(points[points.length-2],points[points.length-1],k)]:[];if(kind==='arrow')return points.length>1?[svgPath(points),arrowHead(points[0],points[points.length-1],k)]:[];return [];}
 // Numbers that would cover each other are set side by side.
 function spots(list,k){const out=[];for(const m of list){const q=m.frame.points[0].slice();while(out.some(o=>Math.hypot((o[0]-q[0])*k,o[1]-q[1])<.06))q[0]+=.065/k;out.push(q);}return out;}
 function contains(poly,x,y){let r=false;for(let i=0,j=poly.length-1;i<poly.length;j=i++)if((poly[i][1]>y)!==(poly[j][1]>y)&&x<(poly[j][0]-poly[i][0])*(y-poly[i][1])/(poly[j][1]-poly[i][1])+poly[i][0])r=!r;return r;}
 function overlay(){
  const v=shot.active()?shot.picture():null;over.style.display=labels.style.display=v?'block':'none';if(!v)return;const r=v.rect;for(const e of [over,labels])Object.assign(e.style,{left:r.left+'px',top:r.top+'px',width:r.width+'px',height:r.height+'px'});
  const list=marks().filter(m=>m.frame&&m.frame.camera===v.camera&&Math.abs(m.frame.time-v.t)<.13),key=JSON.stringify([list.map(m=>[m.n,m.frame.points]),drag?.picture?drag.points:null,Math.round(r.width)]);if(key===overlay.key)return;overlay.key=key;over.replaceChildren();labels.replaceChildren();const k=r.width/Math.max(1,r.height);
  const at=spots(list,k);list.forEach((m,i)=>{over.append(...strokes(m.kind,m.frame.points,k));const b=document.createElement('b');b.textContent=m.n;b.style.left=at[i][0]*100+'%';b.style.top=at[i][1]*100+'%';labels.append(b);});
  if(drag?.picture)over.append(...strokes(drag.kind,drag.points,k));
 }
 function add(kind,hits,frame=null){
  const list=marks();if(list.length>=20)return shot.say('最多 20 个标记');const n=Math.max(0,...list.map(m=>m.n))+1,f=hits[0],m={n,kind,frame,points:hits.every(h=>h.p)?hits.map(h=>h.p):[],stand:hits.every(h=>h.p)?hits.map(h=>h.stand):[],object:f.object||null,actor:f.actor||null,camera:f.camera||null,crowd:f.crowd||null,prop:f.prop||null,to:kind==='arrow'?hits[hits.length-1].object||null:null,t:shot.info().t,note:''};
  list.push(m);draw_();changed(m);
 }
 function show(n){const m=marks().find(m=>m.n===n);if(m?.frame)shot.showPicture(m.frame.camera,m.frame.time,m.frame.shot!==null);}
 function remove(n){const list=marks(),i=list.findIndex(m=>m.n===n);if(i>=0)list.splice(i,1);draw_();changed();}
 function clear(){marks().length=0;draw_();changed();}
 function setPen(kind){pen=kind;drag=null;document.body.classList.toggle('marks-pen',!!pen);canvas.style.cursor=pen?'crosshair':'';if(pen)shot.pause();draw_();changed();}
 // Looking through the shot with the director open, no pen has to be picked.
 const free=()=>!pen&&document.body.classList.contains('director-on')&&shot.info().lookThrough;
 /* In the scene a plain click selects what is there (previs-select.js); dragging still turns the view, and a person, crowd or camera
    selects it as before. These listeners only watch, so nothing else changes. */
 let press=null,lastClick=null;
 const watching=e=>!pen&&e.button===0&&e.target===canvas&&shot.active()&&document.body.classList.contains('director-on')&&!shot.info().lookThrough&&!shot.info().exporting;
 window.addEventListener('pointerdown',e=>{
  if(!watching(e)||stage.plan()){
   press=null;
   if(lastClick){clearTimeout(lastClick.timer);lastClick=null;}
   return;
  }
  press={x:e.clientX,y:e.clientY,far:0};
 },true);
 window.addEventListener('pointermove',e=>{if(press)press.far=Math.max(press.far,Math.hypot(e.clientX-press.x,e.clientY-press.y));},true);
 window.addEventListener('pointerup',e=>{
  const p=press;press=null;if(!p||p.far>5||e.button!==0)return;
  // A quick second click is a double-click (Move closer in app.js). It cancels pending selection before the action prompt opens.
  if(lastClick&&performance.now()-lastClick.t<350&&Math.hypot(e.clientX-lastClick.x,e.clientY-lastClick.y)<8){clearTimeout(lastClick.timer);lastClick=null;return;}
  const v=shot.picture();if(v&&inside(v.rect,e))return;
  const hit=stage.pointAt(e),add=e.shiftKey;lastClick={t:performance.now(),x:e.clientX,y:e.clientY,timer:setTimeout(()=>{if(lastClick)lastClick.timer=0;window.poohSelect?.click(hit,add);},280)};
 },true);
 const mine=e=>(pen||free())&&shot.active()&&!shot.info().exporting&&e.target===canvas;
 const inside=(r,e)=>{const x=(e.clientX-r.left)/r.width,y=(e.clientY-r.top)/r.height;return x>=0&&x<=1&&y>=0&&y<=1?[x,y]:null;};
 const stop=e=>{e.preventDefault();e.stopImmediatePropagation();};
 window.addEventListener('pointerdown',e=>{
  if(!mine(e)||e.button!==0)return;stop(e);canvas.setPointerCapture(e.pointerId);
  const v=shot.picture(),q=v&&inside(v.rect,e);
  if(q){shot.pause();drag={free:!pen,kind:pen||'free',picture:v,points:[q],x:e.clientX,y:e.clientY,at:[e.clientX,e.clientY],three:v.three.clone()};overlay();return;}
  if(v?.full||!pen){drag=null;return;}
  const h=stage.pointAt(e);drag={kind:pen,hits:h?[h]:[],points:h?[h.p]:[],x:e.clientX,y:e.clientY,at:[e.clientX,e.clientY]};if(!h)shot.say('这里没有模型，换个地方点');
 },true);
 window.addEventListener('pointermove',e=>{
  if(!drag){if(mine(e)&&!e.buttons){canvas.style.cursor='crosshair';e.stopImmediatePropagation();}return;}stop(e);
  if(drag.picture){if(drag.kind==='point')return;drag.moved=drag.moved||Math.hypot(e.clientX-drag.x,e.clientY-drag.y)>6;const r=drag.picture.rect,q=[Math.max(0,Math.min(1,(e.clientX-r.left)/r.width)),Math.max(0,Math.min(1,(e.clientY-r.top)/r.height))];if(drag.kind==='arrow')drag.points=[drag.points[0],q];else if(Math.hypot(e.clientX-drag.at[0],e.clientY-drag.at[1])>6&&drag.points.length<200){drag.points.push(q);drag.at=[e.clientX,e.clientY];}overlay();return;}
  if(!drag.hits.length||drag.kind==='point')return;
  if(Math.hypot(e.clientX-drag.at[0],e.clientY-drag.at[1])<(drag.kind==='arrow'?3:9))return;drag.at=[e.clientX,e.clientY];
  const h=stage.pointAt(e,{surface:true,y:drag.points[0][1]});if(!h)return;if(drag.kind==='arrow'){drag.hits=[drag.hits[0],h];drag.points=[drag.points[0],h.p];}else if(drag.hits.length<300){drag.hits.push(h);drag.points.push(h.p);}draw_();
 },true);
 const up=e=>{
  if(!drag)return;stop(e);const d=drag;drag=null;
  if(d.picture){
   if(e.type==='pointercancel')return overlay();let p=d.points;
   if(d.kind==='free'){const asp=d.picture.rect.width/Math.max(1,d.picture.rect.height),len=p.slice(1).reduce((s,q,i)=>s+Math.hypot((q[0]-p[i][0])*asp,q[1]-p[i][1]),0),far=Math.hypot((p[p.length-1][0]-p[0][0])*asp,p[p.length-1][1]-p[0][1]);d.kind=!d.moved||p.length<2?'point':len>.06&&far/len>.85?'arrow':'area';if(d.kind==='point')p=[p[0]];if(d.kind==='arrow')p=[p[0],p[p.length-1]];if(d.kind==='area'&&p.length<3)d.kind='point',p=[p[0]];}
   // A click while watching selects who or what is there; only drawing makes a mark.
   if(d.free&&d.kind==='point'){window.poohSelect?.click(stage.pointAt(null,{through:{camera:d.three,x:p[0][0],y:p[0][1]}}),e.shiftKey);overlay.key='';overlay();return;}if(d.kind!=='point'&&p.length<2){shot.say('按住拖动来画');return overlay();}if(d.kind==='area'&&p.length<3)return overlay();
   const every=Math.max(1,Math.ceil(p.length/40));p=p.filter((q,i)=>i%every===0||i===p.length-1);
   const centre=d.kind==='area'?[p.reduce((s,q)=>s+q[0],0)/p.length,p.reduce((s,q)=>s+q[1],0)/p.length]:null,hits=(d.kind==='area'?[centre,...p]:p).map(q=>stage.pointAt(null,{through:{camera:d.three,x:q[0],y:q[1]},surface:false})||{p:null,stand:null});
   // For an area the thing in its middle is what it is about.
   const about=hits[0],use=d.kind==='area'?hits.slice(1):hits;const within=d.kind==='area'?stage.doc.actors.filter(a=>{const s=stage.subject(a.id,d.picture.t);return [.92,.6].some(k=>{const v=V(s.position[0],s.position[1]+s.height*k,s.position[2]).project(d.three);return v.z<1&&contains(p,(v.x+1)/2,(1-v.y)/2);});}).map(a=>a.id):[];
   add(d.kind,[{...use[0],object:within.length===1?null:about.object,actor:within.length===1?within[0]:about.actor,camera:null,crowd:about.crowd,prop:about.prop},...use.slice(1)],{camera:d.picture.camera,camera_name:d.picture.name,shot:d.picture.shot,time:Math.round(d.picture.t*100)/100,points:p.map(q=>q.map(v=>Math.round(v*1000)/1000)),...(within.length?{people_inside:within}:{})});overlay.key='';overlay();return;
  }
  if(e.type==='pointercancel'||!d.hits.length)return draw_();
  const moved=Math.hypot(e.clientX-d.x,e.clientY-d.y)>6;
  if(d.kind==='point')add('point',[d.hits[0]]);
  else if(!moved||d.hits.length<2){shot.say('按住拖动来画');draw_();}
  else if(d.kind==='arrow')add('arrow',d.hits);
  else{const every=Math.max(1,Math.ceil(d.hits.length/48)),keep=d.hits.filter((h,i)=>i%every===0||i===d.hits.length-1);if(d.kind==='area'&&keep.length<3){draw_();return;}add(d.kind,keep);}
 };
 window.addEventListener('pointerup',up,true);window.addEventListener('pointercancel',up,true);
 window.addEventListener('keydown',e=>{if(e.key==='Escape'&&pen&&shot.active()){e.preventDefault();e.stopImmediatePropagation();setPen(null);}},true);
 window.poohMarks={KINDS,spots,symbol,show,list:()=>marks(),add,remove,clear,setPen,pen:()=>pen,refresh:draw_,onChange(f){changed=f;},
  strokes:(m,k)=>strokes(m.kind,m.frame.points,k),export:()=>marks().map(m=>({n:m.n,kind:m.kind,frame:m.frame,points:m.points,stand:m.stand,object:m.object,to_object:m.to,actor:m.actor,camera:m.camera,crowd:m.crowd,prop:m.prop,time:m.t,note:m.note}))};
})();
