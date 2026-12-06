/* Run the same numerical inspection on the installed GLB and after media loading. */
'use strict';
(()=>{
 const H=window.PoohHealth,S=window.PoohPrevisStage,X=window.PoohPrevisExport;
 const stage=window.poohStage,shot=window.poohShotMode,T=THREE;
 let session=null,pending=null;
 const details=document.createElement('details'),summary=document.createElement('summary'),list=document.createElement('ul');
 details.id='director-stage-health';summary.textContent='导演台体检';details.append(summary,list);
 (document.querySelector('#director-top')||document.querySelector('#shot-panel')||document.body).after(details);
 function display(report){
  const issues=report?.issues||[];summary.textContent='导演台体检 · '+(report?.pending?'正在等资源':issues.length?issues.length+' 项异常':'通过');
  list.replaceChildren();const worst=new Map();
  for(const i of issues){const k=i.name+i.code;if(!worst.has(k)||Math.abs(i.value)>Math.abs(worst.get(k).value))worst.set(k,i);}
  for(const i of worst.values()){const li=document.createElement('li');li.textContent=H.format(i);list.append(li);}
  if(issues.length>worst.size){
   const full=document.createElement('details'),caption=document.createElement('summary'),li=document.createElement('li');
   caption.textContent='所有异常时刻';full.append(caption);
   full.ontoggle=()=>{if(!full.open||full.childElementCount>1)return;const rows=document.createElement('ul');for(const issue of issues){const item=document.createElement('li');item.textContent=H.format(issue);rows.append(item);}full.append(rows);};
   li.append(full);list.append(li);
  }
  const facts=document.createElement('li'),films=report?.films||session?.late?.films||[];
  facts.textContent=(report?.samples?.length||0)+' 个采样时刻 · '+(films.length?'已核验 '+films.length+' 部 MP4':session?.export?'已核验本次 MP4':'当前剧本暂无可核验的 MP4');list.prepend(facts);
 }
 async function signature(){
  const canonical=x=>x&&typeof x==='object'?(Array.isArray(x)?x.map(canonical):Object.fromEntries(Object.keys(x).sort().map(k=>[k,canonical(x[k])]))):x;
  const raw=JSON.stringify(canonical([state.project.version,stage.doc]));
  const bytes=new Uint8Array(await crypto.subtle.digest('SHA-256',new TextEncoder().encode(raw)));
  return Array.from(bytes,n=>n.toString(16).padStart(2,'0')).join('');
 }
 function filmIssues(actual,seconds,fps){
  const expected=X.frameCount(seconds,fps);
  if(actual.frames===expected&&Math.abs(actual.seconds-expected/fps)<=.001)return [];
  return [{name:'导出 MP4 '+(actual.id||''),time:seconds,code:'编码结果与剧本不一致',value:actual.frames-expected,unit:'帧，实测 '+actual.seconds+' s / 预期 '+expected/fps+' s',system:true}];
 }
 async function savedFilms(){
  try{const sig=await signature(),data=await api('/api/projects/'+state.project.id+'/film-health?play='+sig);
   return {films:data.films,issues:data.films.flatMap(f=>filmIssues(f,shot.film()?.duration??S.filmEnd(stage.doc),f.fps))};
  }catch(e){return {films:[],issues:[{name:'导出 MP4',time:0,code:'无法核验已导出的影片 '+e.message,value:1,unit:'项',system:true}]};}
 }
 function measure(){
  if(!stage.ready())return null;
  const geom=stage.healthScene(),anim=window.spatialSceneAnimation,doc=stage.doc,at=anim?.info().time||0,now=shot.info().t,was=geom.root.visible;
  const duration=Math.min(60,doc.length??Math.max(S.filmEnd(doc),0,...(model?.animations||[]).map(clip=>clip.duration))),peopleIndex=geom.bodies;
  
  // Keep the person's stature fixed through crouches, rolls and jumps. Older GLBs have no stature metadata.
  const nativeFrames=new Map(),statures=new Map();
  function sampleNative(){
   for(const t of H.times(doc,duration)){
    anim?.sampleModel(t);model?.updateMatrixWorld(true);
    const row=new Map();
    geom.withSet(()=>{for(const g of peopleIndex.by.values()){
     const b=H.body(T,g.meshes);if(!b)continue;
     row.set(g.id,{...b,name:g.name,meshes:g.meshes});
     const known=g.root?.userData.motion_height;
     statures.set(g.id,known>0?known:Math.max(statures.get(g.id)||0,b.height));
    }});
    nativeFrames.set(t,row);
   }
  }
  function sample(t,read){
   anim?.sampleModel(t);geom.poseAll(t);geom.root.visible=true;geom.root.updateMatrixWorld(true);
   return geom.withSet(()=>{
    const people=new Map(nativeFrames.get(t));for(const [id,b] of people)b.stature=statures.get(id);
    for(const a of doc.actors){const fig=geom.figures.get(a.id);if(!fig)continue;
     const meshes=[];fig.traverse(o=>{if(o.isMesh&&o!==fig.userData.pick)meshes.push(o);});const j=fig.userData.parts;
     const b=H.body(T,meshes,j.head.children[0],[j.lo.children[0],j.ro.children[0]]);
     if(b)people.set(a.id,{...b,stature:a.height*doc.scale.units,name:a.name,meshes});}
    for(const crowd of doc.crowds){
     const entry=geom.crowds.get(crowd.id);let member=0;
     for(const g of entry?.groups||[])for(let i=0;i<g.list.length;i++){
      const joints=g.rig.userData.parts;
      const parts=g.parts.map((part,n)=>{
       const matrixWorld=new T.Matrix4();g.meshes[n].getMatrixAt(i,matrixWorld);
       return {geometry:part.geometry,name:part.name,userData:part.userData,matrixWorld};
      });
      const at=joint=>parts[g.parts.indexOf(joint.children[0])];
      const b=H.body(T,parts,at(joints.head),[at(joints.lo),at(joints.ro)]);
      const number=g.list[i].ordinal||++member;
      if(b)people.set(crowd.id+'/'+number,{...b,name:crowd.name+' #'+number,stature:g.list[i].height*doc.scale.units});
     }
    }
    return read(people);
   });
  }
  function subject(f,people){
   if(!f.thing)return people.get(f.actor);
   const nodes=f.thing.nodes.map(n=>model?.getObjectByName(n)||window.poohMotion?.oldPart(n)).filter(Boolean);
   const meshes=[];for(const n of nodes)n.traverse(o=>{if(o.isMesh&&!meshes.includes(o))meshes.push(o);});
   for(const m of meshes){const g=peopleIndex.owner.get(m);if(g)return people.get(g.id);}
   const b=H.body(T,meshes);return b&&{...b,name:f.thing.name,meshes};
  }
  try{sampleNative();return H.capture({T,doc,duration,sample,subject,pose:(c,t)=>shot.poseOf(c.id,t),
   solidCheck:()=>geom.withSet(()=>{const moving=geom.moving.slice();for(const prop of geom.props.values())prop.group.traverse(o=>{if(o.isMesh)moving.push(o);});return H.colliders(T,geom.solids,moving);}),
   floor:(p,h)=>{const hs=geom.ground?.heights(p.x,p.z)||[];let best=null;for(const y of hs)if(y<=p.y+.35*h&&(best===null||Math.abs(p.y-y)<Math.abs(p.y-best)))best=y;return best;},
   blocker:(eye,p)=>stage.between(eye.toArray(),p.toArray()),
   exposed:(pose,b)=>stage.without(pose.pov,()=>b.meshes.filter(H.visible).length),
   ranges:fps=>X.ranges(doc.cuts,duration,fps),frameCount:fps=>X.frameCount(duration,fps),program:t=>shot.programAt(t),sourceCut:(t)=>doc.cameras.find(c=>c.id===shot.programAt(t))?.keys.some((k,i,l)=>i&&Math.abs(k.t-t)<.011&&k.t-l[i-1].t<=.011)});
  }finally{anim?.sampleModel(at);geom.poseAll(now);geom.root.updateMatrixWorld(true);geom.root.visible=was;}
 }
 function safe(){try{const r=measure();if(!r)throw Error(stage.info().error||'场景或剧本未就绪');return r;}catch(e){return {samples:[],issues:[{code:'体检执行失败 '+e.message,name:'导演台',time:0,value:1,unit:'项',system:true}]};}}
 async function begin(m){
  if(!state.project)return;
  const gen=session={model:m,project:state.project.id,early:null,late:null,issues:[]};pending=gen;
  await stage.load();if(session!==gen||model!==m)return;
  window.poohLibrary?.seed(true);gen.early=safe();if(gen.early){const media=await savedFilms();gen.early.films=media.films;gen.early.issues.push(...media.issues);if(session===gen)display({...gen.early,pending:true});}
 }
 async function end(m){
  const gen=session;if(!gen||gen.model!==m||!gen.early)return;
  const late=safe();if(!late)return;const media=await savedFilms();late.films=media.films;gen.films=media.issues;if(session!==gen||model!==m)return;late.issues.push(...gen.films);gen.late=late;gen.issues=[...late.issues,...H.compare(gen.early,late)];pending=null;display({...late,issues:gen.issues});
 }
 function review(){const r=safe();if(!r)return [];return [...(session?.issues||[]).filter(i=>i.code.startsWith('加载前后')),...(session?.films||[]),...(session?.export?.issues||[]),...r.issues];}
 function system(issues=review(),before=[]){return H.systemIssue(issues,before);}
 function exported(actual,seconds,fps){const expected=X.frameCount(seconds,fps),issues=filmIssues(actual,seconds,fps);
  if(session){session.export={actual,expected,issues};session.issues.push(...issues);display({samples:session.late?.samples,issues:session.issues});}
  if(issues.length)throw Error(H.format(issues[0]));
 }
 window.poohStageHealth={signature,begin,end,review,system,exported,report:()=>session&&({project:session.project,early:session.early,late:session.late,issues:session.issues,export:session.export,pending:!!pending})};
})();
