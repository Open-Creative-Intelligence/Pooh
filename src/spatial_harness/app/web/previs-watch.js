/* The original video for the director agent: twelve moments, each next to the set seen from the source camera at the same
   time, plus who is where in that picture. Every director turn of a project with a video carries this; the server refuses
   a turn without it (app/director.py), and a plan that does not say what it saw is not used (previs-director-core.js). */
'use strict';
(()=>{
 const C=window.PoohStudioCore,stage=window.poohStage,tools=window.poohSceneTools,engine=()=>window.spatialSceneAnimation;if(!stage||!window.PoohReview||window.poohWatch)return;
 const COUNT=12,PER=4,W=640,H=360,HEAD=30;let cached=null,work=null;
 const path=()=>engine()?.info?.().videoPath||null,origin=()=>engine()?.info?.().videoOrigin||0;
 const wait=(target,event,ms)=>new Promise((ok,no)=>{const end=e=>{clearTimeout(timer);target.removeEventListener(event,good);target.removeEventListener('error',bad);e?no(e):ok();},good=()=>end(),bad=()=>end(Error('原视频读不出来，先不排')),timer=setTimeout(bad,ms);target.addEventListener(event,good);target.addEventListener('error',bad);});
 /* Frames of the video at the moments of the play it belongs to. */
 async function frames(url,start){
  const v=document.createElement('video');v.muted=true;v.playsInline=true;v.preload='auto';const ready=wait(v,'loadeddata',30000);v.src=url;v.load();await ready;
  try{
   const end=Math.min(v.duration,start+60),first=Math.max(0,start),span=end-first;if(!(span>.05))throw Error('原视频读不出来，先不排');
   const out=[];
   for(let i=0;i<COUNT;i++){
    const at=first+(i+.5)*span/COUNT;if(Math.abs(v.currentTime-at)>1e-3){const done=wait(v,'seeked',15000);v.currentTime=at;await done;}
    if(v.readyState<2)await wait(v,'canplay',8000);
    const c=document.createElement('canvas');c.width=W;c.height=H;const g=c.getContext('2d'),k=Math.min(W/v.videoWidth,H/v.videoHeight),w=v.videoWidth*k,h=v.videoHeight*k;g.fillStyle='#000';g.fillRect(0,0,W,H);g.drawImage(v,(W-w)/2,(H-h)/2,w,h);out.push({t:Math.round((at-start)*100)/100,canvas:c});
   }
   return {list:out,duration:Math.round(span*100)/100};
  }finally{v.removeAttribute('src');v.load();}
 }
 /* The people (and animals) already in the set. Buildings and the like can have something that reads as a face; people are of one size. */
 let crowd=null;
 function who(){
  const key=[model?.uuid,JSON.stringify(stage.doc.set),stage.doc.scale.units].join('|');if(crowd?.key===key)return crowd.list;
  const u=stage.doc.scale.units,list=[];for(const x of stage.objects().filter(o=>!o.floor).map(o=>stage.thing(o.id)).filter(Boolean)){if(list.length>=14)break;const s=stage.thingAt(x,0);if(s&&s.yaw!==null&&s.height>0)list.push(x);}
  const tall=x=>stage.thingAt(x,0).height,sizes=list.map(tall).filter(h=>h>.8*u&&h<2.6*u).sort((a,b)=>a-b),mid=sizes[sizes.length>>1],out=list.filter(x=>!mid||tall(x)<=1.7*mid);crowd={key,list:out};return out;
 }
 /* Them at a time, as the review measures people. */
 const standing=t=>stage.doc.hide_animated?[]:who().map(x=>({x,s:stage.thingAt(x,t)})).filter(p=>p.s).map(({x,s})=>({id:x.id,name:x.name,position:s.position,height:s.height,size:s.height,yaw:s.yaw??0,eye:s.eye||null}));
 function people(moments,cams){
  return moments.map((m,i)=>{
   const at=who().map(x=>({x,s:stage.thingAt(x,m.t)})).filter(p=>p.s),seen=PoohReview.measure(cams[i],at.map(({x,s})=>({id:x.id,name:x.name,position:s.position,height:s.height,size:s.height,yaw:s.yaw,eye:s.eye||null})),W/H,null).slice(0,6);
   for(const p of seen){const me=at.find(q=>q.x.id===p.id).s;let best=null;for(const q of at)if(q.x.id!==p.id){const dx=q.s.position[0]-me.position[0],dz=q.s.position[2]-me.position[2],off=Math.abs(Math.atan2(Math.sin(Math.atan2(dx,dz)-me.yaw),Math.cos(Math.atan2(dx,dz)-me.yaw)))*180/Math.PI,d=Math.hypot(dx,dz);if(off<25&&(!best||d<best.d))best={id:q.x.id,d};}p.set_faces=best?.id||null;p.yaw=Math.round(me.yaw*180/Math.PI);}
   return {t:m.t,people:seen};
  });
 }
 async function make(){
  const url=path();if(!url)return null;const start=origin(),key=[state.project.id,state.project.version,url,start,model?.uuid,JSON.stringify(stage.doc)].join('|');if(cached?.key===key)return cached.value;
  const vkey=[state.project.id,state.project.version,url,start].join('|'),film=cached?.vkey===vkey?cached.film:await frames(assetURL(url),start);
  const evidence=(tools.evidence?.()||[]).filter(c=>C.validateCamera(c)),cams=evidence.length?film.list.map(m=>{const c=evidence.reduce((a,b)=>Math.abs(b.time-m.t)<Math.abs(a.time-m.t)?b:a);return {position:c.position.slice(),quaternion:c.quaternion.slice(),fov:c.fov};}):null;
  const white=cams?await window.poohFilmExport.pictures(film.list.map((m,i)=>({time:m.t,pose:cams[i]})),W,H):null,facts=cams?people(film.list,cams):film.list.map(m=>({t:m.t,people:[]})),images=[],cols=white?2:2;
  const cw=white?W*2+8:W,row=H+HEAD;
  for(let i=0;i<film.list.length;i+=PER){
   const part=film.list.slice(i,i+PER),c=document.createElement('canvas');c.width=cols*cw+8;c.height=Math.ceil(part.length/cols)*row;const g=c.getContext('2d');g.fillStyle='#fff';g.fillRect(0,0,c.width,c.height);
   part.forEach((m,j)=>{
    const x=(j%cols)*(cw+8),y=Math.floor(j/cols)*row;g.fillStyle='#16161a';g.font='600 19px Inter,-apple-system,sans-serif';g.fillText(`t ${m.t.toFixed(2)} s   ORIGINAL VIDEO`,x+6,y+21);g.drawImage(m.canvas,x,y+HEAD);
    if(white){g.fillText('3D SET, SAME CAMERA',x+W+14,y+21);g.drawImage(white[i+j],x+W+8,y+HEAD);
     for(const p of facts[i+j].people){const px=x+W+8+p.x*W,py=y+HEAD+Math.max(16,Math.min(H-14,(p.y-p.head*.8)*H-10)),label=p.id.replace(/^set:/,'').slice(0,26);g.font='600 14px Inter,-apple-system,sans-serif';const tw=g.measureText(label).width+10,lx=Math.max(x+W+8,Math.min(x+W*2+8-tw,px-tw/2));g.fillStyle='rgba(255,47,123,.92)';g.fillRect(lx,py-11,tw,20);g.fillStyle='#fff';g.fillText(label,lx+5,py+4);}}
   });
   images.push(c.toDataURL('image/jpeg',.8));
  }
  const value={images,facts:{duration:film.duration,paired:!!white,moments:facts}};cached={key,vkey,film,value};return value;
 }
 const look=()=>work||=make().finally(()=>{work=null;});
 window.poohWatch={look,async originals(limit=4){
  if(!path())return [];
  const start=origin(),vkey=[state.project.id,state.project.version,path(),start].join('|');
  const film=cached?.vkey===vkey?cached.film:await frames(assetURL(path()),start);
  const samples=film.list.map((m,index)=>{
   const g=m.canvas.getContext('2d'),rgba=g.getImageData(0,0,m.canvas.width,m.canvas.height);
   return {...m,index,at:m.t,...SpatialVideoQuality.measure(rgba.data,rgba.width,rgba.height)};
  });
  return SpatialVideoQuality.select(samples,limit).selected;
 },standing,needed:()=>!!path()};
})();
