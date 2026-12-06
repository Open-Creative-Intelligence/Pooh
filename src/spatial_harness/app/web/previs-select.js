/* Selecting in the director: one click selects what is there, whatever it is: a person, crowd, prop, a thing of the set, or a
   place on the ground. Shift adds. Clicking the same thing again goes to its part; empty space or Esc clears. Nothing is
   numbered or written into the message; the selection travels with the next message (previs-director.js). */
'use strict';
(()=>{
 const stage=window.poohStage,shot=window.poohShotMode;if(!stage||!shot||window.poohSelect)return;
 const V=(x=0,y=0,z=0)=>new THREE.Vector3(x,y,z),PINK=new THREE.Color(0xff2f7b).convertSRGBToLinear();
 const group=new THREE.Group();group.name='Pooh selection';group.userData.referenceHelper=true;group.visible=false;scene.add(group);
 let items=[],changed=()=>{};
 const boxOf=g=>{
  if(g.person){const live=stage.personBounds(g);if(!live.isEmpty())return live;}
  const e=stage.moved(g.id),m=e?e.move:[0,0,0];return new THREE.Box3(V(...g.min.map((v,i)=>v+m[i])),V(...g.max.map((v,i)=>v+m[i])));};
 function draw_(){
  for(const o of [...group.children]){group.remove(o);o.geometry.dispose();o.material.dispose();}
  for(const x of items){
   if(x.kind==='thing'||x.kind==='scene_actor'){const h=new THREE.Box3Helper(boxOf(x.group),PINK);h.userData.selectionGroup=x.group;h.material.toneMapped=false;h.material.transparent=true;h.material.opacity=.95;group.add(h);}
   if(x.kind==='camera'){const u=stage.doc.scale.units,c=shot.cameraList().find(c=>c.id===x.id);if(c){const r=.35*u,h=new THREE.Box3Helper(new THREE.Box3(V(c.position[0]-r,c.position[1]-r,c.position[2]-r),V(c.position[0]+r,c.position[1]+r,c.position[2]+r)),PINK);h.material.toneMapped=false;group.add(h);}}
   if(x.kind==='place'){const u=stage.doc.scale.units,r=new THREE.Mesh(new THREE.RingGeometry(.16*u,.2*u,32),new THREE.MeshBasicMaterial({color:PINK,toneMapped:false,side:THREE.DoubleSide,depthWrite:false}));r.rotation.x=-Math.PI/2;r.position.set(x.p[0],x.p[1]+.02*u,x.p[2]);group.add(r);}
  }
  requestDraw();
 }
 const same=(a,b)=>a.kind===b.kind&&a.id===b.id&&a.kind!=='place';
 function set(next){items=next;draw_();changed();}
 function make(h){
  const s=stage.doc,who=(kind,list,id)=>({kind,id,name:list.find(x=>x.id===id)?.name||'',p:h.p,stand:h.stand});
  if(h.actor)return who('actor',s.actors,h.actor);if(h.crowd)return who('crowd',s.crowds,h.crowd);if(h.prop)return who('prop',s.props,h.prop);
  const g=h.group;if(g?.person){const o=model.getObjectByName(g.nodes[0]);if(o)g.person=window.poohMotion.describe(o);}if(!g||h.floor)return {kind:'place',id:'place',name:'',p:h.stand||h.p,stand:h.stand||h.p};
  return {kind:g.person?'scene_actor':'thing',id:g.id,name:g.name,group:g,levels:h.levels,p:h.p,stand:h.stand};
 }
 function click(h,add=false){
  if(!h){if(!add)clear();return;}
  if(h.camera){if(!add)return camera_(h.camera);const c=camItem(h.camera);if(c&&!items.some(y=>same(y,c)))set([...items,c]);return;}
  let x=make(h);
  if(!add&&items.length===1&&x.kind==='thing'&&items[0].kind==='thing'&&h.levels.some(l=>l.id===items[0].id)){const i=h.levels.findIndex(l=>l.id===items[0].id),g=h.levels[(i+1)%h.levels.length];x={...x,id:g.id,name:g.name,group:g};}
  if(x.kind==='scene_actor'||x.kind==='thing'||x.kind==='place')stage.deselect();
  if(!add)return set([x]);
  const i=items.findIndex(y=>same(x,y));set(i>=0?items.filter((_,k)=>k!==i):[...items,x].slice(-8));
 }
 const camItem=id=>{const c=shot.cameraList().find(c=>c.id===id);return c&&{kind:'camera',id,name:c.name,p:c.position.slice(),stand:c.position.slice()};};
 function camera_(id){const c=camItem(id);if(!c)return;stage.deselect();shot.setActive(id);set([c]);}
 /* Take away what is selected: people, crowds, props and cameras are deleted; things of the set are hidden in this play. */
 function remove_(){
  const S=window.PoohPrevisStage,list=items.filter(x=>x.kind!=='place'&&!(x.kind==='thing'&&x.group.floor));if(!list.length)return 0;
  stage.edit(()=>{const d=stage.doc;for(const x of list){if(x.kind==='actor')S.removeActor(d,x.id);if(x.kind==='crowd')d.crowds=d.crowds.filter(c=>c.id!==x.id);if(x.kind==='camera')S.removeCamera(d,x.id);
   if(x.kind==='prop'){d.props=d.props.filter(p=>p.id!==x.id);for(const c of d.cameras)if(c.follow?.look===x.id)c.follow.look=null;}
   if(x.group){let e=d.set.find(e=>e.id===x.id);if(!e){if(d.set.length>=80)throw Error('布景设置无效');const g=x.group;e={id:g.id,name:g.name,nodes:g.nodes.slice(),pivot:[(g.min[0]+g.max[0])/2,g.min[1],(g.min[2]+g.max[2])/2],move:[0,0,0],yaw:0,hidden:false};d.set.push(e);}e.hidden=true;}}});
  const names=list.map(x=>x.name).join('、'),hidden=list.every(x=>x.group);clear();return {names,hidden};
 }
 function clear(){if(!items.length)return;stage.deselect();set([]);}
 // What the next message is about, as marks the agent can refer to; numbers follow any drawn marks.
 function marks(from){return items.map((x,i)=>({n:from+i+1,kind:'point',selected:true,points:[x.p],stand:[x.stand],object:x.group?{id:x.id,name:x.name}:null,group:x.group?{id:x.group.id,name:x.group.name,nodes:x.group.nodes,min:x.group.min,max:x.group.max,floor:x.group.floor,person:x.group.person}:null,actor:x.kind==='actor'?x.id:null,crowd:x.kind==='crowd'?x.id:null,prop:x.kind==='prop'?x.id:null,camera:x.kind==='camera'?x.id:null,frame:null,to_object:null,t:shot.info().t,time:shot.info().t,note:''}));}
 function top(){
  const x=items[items.length-1];if(!x)return null;const s=stage.doc,u=s.scale.units;
  if(x.kind==='camera'){const c=shot.cameraList().find(c=>c.id===x.id);return c?[c.position[0],c.position[1]+.5*u,c.position[2]]:null;}
  if(x.group){const b=group.children.find(h=>h.userData.selectionGroup===x.group)?.box||boxOf(x.group),c=b.getCenter(V());return [c.x,b.max.y+.08*u,c.z];}if(x.kind==='place')return [x.p[0],x.p[1]+.25*u,x.p[2]];return stage.selection()?.point||x.p;
 }
 const base=window.draw;
 window.draw=function(){group.visible=shot.active()&&!shot.info().lookThrough&&!shot.info().exporting;if(group.visible)for(const h of group.children){if(h.userData.selectionGroup)h.box.copy(boxOf(h.userData.selectionGroup));}return base.apply(this,arguments);};
 window.addEventListener('keydown',e=>{if(!window.poohBack&&!e.isComposing&&e.key==='Escape'&&items.length&&shot.active()&&!window.poohMarks?.pen()&&!e.target.closest?.('input,textarea')){clear();}},true);
 window.poohSelect={camera:camera_,removeSelected:remove_,click,clear,list:()=>items,movableGroup:()=>items.length===1&&items[0].group&&!items[0].group.floor?items[0].group:null,thing:()=>items.length===1&&items[0].kind==='thing'&&!items[0].group.floor?items[0].group:null,remove(i){const x=items[i];set(items.filter((_,k)=>k!==i));if(x&&stage.selection()?.id===x.id)stage.deselect();},marks,top,refresh:draw_,onChange(f){changed=f;},
  names:(here='')=>items.map(x=>x.name||here)};
})();
