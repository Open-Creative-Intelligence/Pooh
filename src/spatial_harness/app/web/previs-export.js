/* Film export renders the play frame by frame and saves it. It supports film and shot clips (encoded by film_export.py), the current picture,
   four views, a storyboard sheet, and a pack for AI video tools. Rendering does not depend on playback speed: every
   frame is drawn at its own time. Nothing here calls a model or sends anything outside this workbench. */
'use strict';
(()=>{
 const S=window.PoohPrevisStage,X=window.PoohPrevisExport,C=window.PoohStudioCore,shot=window.poohShotMode,stage=window.poohStage,tools=window.poohSceneTools,$=id=>document.getElementById(id);
 if(!S||!X||!shot||!stage||window.poohFilmExport)return;
 const tr=text=>window.poohI18n?.t(text)??text,lang=()=>window.poohI18n?.lang==='en'?'en':'zh',doc=()=>stage.doc;
 let busy=false,choosing=false,cancelled=false;
 const out=document.querySelector('#shot-panel .shot-out');
 out.innerHTML=`<div class="shot-props" id="film-options"><label>画质</label><div class="shot-seg" role="group" aria-label="画质"><button type="button" data-film-res="1080" aria-pressed="true">1080p</button><button type="button" data-film-res="720" aria-pressed="false">720p</button></div>
  <label for="film-fps">帧率</label><select id="film-fps"><option value="24">24</option><option value="25">25</option><option value="30">30</option></select>
  <label>标注</label><button type="button" class="shot-switch" id="film-burn" role="switch" aria-checked="false" aria-label="在画面上标注时间码和镜头号" title="在画面上标注时间码和镜头号"></button>
  <label id="film-sound-label">原声</label><button type="button" class="shot-switch" id="film-sound" role="switch" aria-checked="true" aria-label="导出时带原视频的声音" title="导出时带原视频的声音"></button></div>
  <button type="button" class="shot-btn" id="film-record">录制白模预演 MP4</button><button type="button" class="shot-btn shot-primary" id="shot-mp4">导出成片 MP4</button>
  <div class="shot-props"><label for="film-guides">控制图</label><button type="button" class="shot-switch" id="film-guides" role="switch" aria-checked="false" aria-label="素材包带深度和法线" title="素材包带深度和法线视频（导出时间约三倍）"></button></div>
  <div class="shot-actions"><button type="button" class="shot-btn" id="film-frame">当前画面</button><button type="button" class="shot-btn" id="film-four">四向图</button><button type="button" class="shot-btn" id="film-board">分镜图</button></div>
  <button type="button" class="shot-btn" id="film-pack" title="白模视频、深度和法线、每个镜头的首尾帧、原片参考、相机数据和镜头说明，打包后可用在视频工具里">AI 视频素材包</button>
  <div class="shot-actions"><button type="button" class="shot-btn" id="shot-light">光照</button><button type="button" class="shot-btn" id="shot-image" title="从选中的关键帧看出去，再打开 AI 出图（用当前场景和原图生成一张真实感图片）">AI 出图 · 选中的关键帧</button></div>`;
 shot.bindOutput();
 const dialog=document.createElement('dialog');dialog.id='film-export-dialog';dialog.style.cssText='width:min(440px,90vw);max-height:85vh;overflow:auto;padding:22px;border:1px solid #ffffff20;border-radius:12px;background:#1c1d1f;color:#eee;font:13px/1.6 var(--p-font)';dialog.setAttribute('aria-labelledby','film-dialog-title');
 dialog.innerHTML='<h2 id="film-dialog-title"></h2><label><input id="film-blocks" type="checkbox">体块</label><p id="film-blocks-status"></p><p id="film-dialog-text" role="status"></p><progress max="1" value="0"></progress><div id="film-links"></div><footer><button type="button" class="shot-btn" id="film-dialog-close"></button></footer>';document.body.append(dialog);
 const bar=dialog.querySelector('progress'),links=$('film-links'),closer=$('film-dialog-close');
 const syncBlocks=()=>{$('film-blocks').checked=!!window.poohBlocks?.info().enabled;$('film-blocks').disabled=busy;$('film-blocks-status').textContent=tr(window.poohBlocks?.message()||'当前为正常显示，导出的预演片也是正常模型');};
 $('film-blocks').onchange=async e=>{await window.poohBlocks?.set(e.target.checked);syncBlocks();};window.addEventListener('pooh-blocks-change',syncBlocks);
 let res=1080;for(const b of out.querySelectorAll('[data-film-res]'))b.onclick=()=>{res=+b.dataset.filmRes;for(const o of out.querySelectorAll('[data-film-res]'))o.setAttribute('aria-pressed',String(o===b));};
 $('film-burn').onclick=e=>e.currentTarget.setAttribute('aria-checked',String(e.currentTarget.getAttribute('aria-checked')!=='true'));
 $('film-sound').onclick=e=>e.currentTarget.setAttribute('aria-checked',String(e.currentTarget.getAttribute('aria-checked')!=='true'));setInterval(()=>{const none=!window.poohSound?.has();$('film-sound').hidden=$('film-sound-label').hidden=none;},1000);
 const size=()=>shot.outputAspect()<1?[res,res*16/9]:[res*16/9,res];

 // ---------------------------------------------------------------- one picture
 const camera_=new THREE.PerspectiveCamera(40,16/9,.01,1e4),paper=document.createElement('canvas'),ink=paper.getContext('2d',{willReadFrequently:false});
 let saved=null;
 function open({hideBlockNames=false}={}){saved={ratio:renderer.getPixelRatio(),hideBlockNames};shot.setExporting(true);}
 function close(){renderer.setPixelRatio(saved.ratio);saved=null;resize();shot.setExporting(false);draw();}
 $('film-guides').onclick=e=>e.currentTarget.setAttribute('aria-checked',String(e.currentTarget.getAttribute('aria-checked')!=='true'));
 function picture(pose,w,h,pass=null){
  if(paper.width!==w||paper.height!==h){paper.width=w;paper.height=h;}
  if(renderer.getPixelRatio()!==1)renderer.setPixelRatio(1);if(renderer.domElement.width!==w||renderer.domElement.height!==h)renderer.setSize(w,h,false);
  shot.applyPose(camera_,pose,w/h);
  const color=renderer.getClearColor(new THREE.Color()),alpha=renderer.getClearAlpha();
  const isClay=pass==='clay',back=isClay?0x303030:pass?poohPasses.BACK[pass]:0x1b1b20;
  try{
   renderer.setScissorTest(false);renderer.setViewport(0,0,w,h);renderer.setClearColor(back,1);renderer.clear();
   stage.without(pose.pov,()=>pass&&!isClay?poohPasses.dressed(pass,camera_,()=>tools.renderShot(renderer,camera_)):tools.renderShot(renderer,camera_,isClay));
  }finally{renderer.setClearColor(color,alpha);}
  if(pose.intr){
   const b=SpatialAnimation.fitSourceFrame(pose.intr,0,0,w,h);
   ink.fillStyle='#'+back.toString(16).padStart(6,'0');ink.fillRect(0,0,w,h);
   ink.drawImage(renderer.domElement,b.left,b.top,b.width,b.height);
  }else ink.drawImage(renderer.domElement,0,0);
 }
 function captureFrame(time,work,pose){
  const blocks=saved?.hideBlockNames&&window.poohBlocks;
  return stage.frame(time,blocks?.withoutNames?()=>blocks.withoutNames(work):work,pose);
 }
 function at(time,pose,w,h,pass=null){shot.seek(time);const p=typeof pose==='function'?pose(time):pose;if(!p)throw Error(tr('No camera is available at this time'));captureFrame(time,()=>picture(p,w,h,pass),p);return p;}
 /* One depth scale for a whole shot, so it does not breathe: the nearest thing over five moments of it. */
 function depthOf(pose,first,count,fps){
  let best=Infinity;for(const k of [0,.25,.5,.75,1]){const t=(first+Math.min(count-1,Math.round(k*(count-1))))/fps;shot.seek(t);const p=pose(t);if(!p)continue;
   captureFrame(t,()=>{shot.applyPose(camera_,p,doc().portrait?9/16:16/9);const d=stage.without(p.pov,()=>poohPasses.nearest(camera_,c=>tools.renderShot(renderer,c)));if(d&&d<best)best=d;},p);}
  return best<Infinity?best:doc().scale.units;
 }
 const blob=(type,q,canvas=paper)=>new Promise((ok,no)=>canvas.toBlob(b=>b?ok(b):no(Error('画面编码失败')),type,q));
 const bytes=async b=>new Uint8Array(await b.arrayBuffer());
 function save(b,name){const url=URL.createObjectURL(b),a=document.createElement('a');a.href=url;a.download=name;a.click();setTimeout(()=>URL.revokeObjectURL(url),20000);}
 const fileName=text=>(state.project?.title||'Pooh').replace(/[\\/:*?"<>|\s]+/g,'-').slice(0,40)+'-'+text;
 function label(text,right,w,h){const s=Math.round(Math.min(w,h)*.026),y=h-Math.round(s*.9);ink.font=`500 ${s}px Inter,-apple-system,"PingFang SC",sans-serif`;ink.textBaseline='alphabetic';ink.fillStyle='rgba(0,0,0,.45)';ink.fillRect(0,h-s*2.2,w,s*2.2);ink.fillStyle='#fff';ink.textAlign='left';ink.fillText(text,s,y);ink.textAlign='right';ink.fillText(right,w-s,y);ink.textAlign='left';}
 const programName=t=>doc().cameras.find(c=>c.id===S.program(doc(),t))?.name||shot.info().camera||'';

 // ---------------------------------------------------------------- running one export at a time
 function show(title){cancelled=false;$('film-dialog-title').textContent=title;$('film-dialog-text').textContent='';bar.hidden=false;bar.value=0;links.replaceChildren();closer.textContent='取消';if(!dialog.open)dialog.showModal();}
 const progress=(text,value)=>{$('film-dialog-text').textContent=text;bar.value=value;};
 const check=scope=>{if(cancelled)throw Error('已取消导出');if(scope!==state.project?.id+':'+state.project?.version||!shot.active())throw Error('项目已切换，导出停止');};
 const stop=()=>{if(busy){cancelled=true;$('film-dialog-text').textContent='正在取消…';}else dialog.close();};
 closer.onclick=stop;dialog.addEventListener('cancel',e=>{e.preventDefault();stop();});
 async function chooseBlocks(title){
  if(!window.poohBlocks)return true;
  $('film-dialog-title').textContent=title;$('film-dialog-text').textContent='';bar.hidden=true;links.replaceChildren();syncBlocks();closer.textContent=tr('取消');
  const go=document.createElement('button');go.type='button';go.className='shot-btn shot-primary';go.textContent=tr('开始导出');links.append(go);dialog.showModal();
  return new Promise(resolve=>{let done=false;const finish=value=>{if(done)return;done=true;dialog.removeEventListener('close',cancel);go.remove();resolve(value);};const cancel=()=>{if(!dialog.open)finish(false);};dialog.addEventListener('close',cancel);go.onclick=async()=>{go.disabled=true;await window.poohBlocks.prepare();finish(true);};});
 }
 async function run(title,work){
  if(busy||choosing)return;if(!stage.ready())return shot.say('演员还没有载入，稍后再导出');
  choosing=true;let choice;try{choice=await chooseBlocks(title);}finally{choosing=false;}if(!choice)return;busy=true;const t=shot.info().t;shot.pause();show(title);syncBlocks();
  try{open({hideBlockNames:true});await work(state.project.id+':'+state.project.version);}
  catch(e){progress(e.message,0);bar.hidden=true;}
  finally{try{close();}catch(e){console.error(e);}busy=false;syncBlocks();shot.seek(t);closer.textContent='关闭';if(!links.children.length&&bar.hidden===false)dialog.close();}
 }
 async function send(path,body){
  for(let tries=0;;tries++){
   try{const r=await workbenchFetch(path,{method:'POST',body});if(r.ok)return await r.json();const e=await r.json().catch(()=>({}));throw Object.assign(Error(e.error||'上传画面失败'),{final:r.status<500});}
   catch(e){if(e.final||tries>=2||cancelled)throw e;await new Promise(ok=>setTimeout(ok,800*(tries+1)));}
  }
 }
 /* Draw and upload every frame; returns the server's result plus the shot ranges. Uploads overlap with drawing. */
 async function film(scope,withShots,share,sound=false,pass=null,from=0,clip=null){
  const plan=clip||shot.film();if(!plan)throw Error('先放一个机位，并让演员或机位动起来，才能导出');
  const fps=+$('film-fps').value,[w,h]=size(),total=X.frameCount(plan.duration,fps),shots=clip?[[0,total]]:X.ranges(doc().cuts,plan.duration,fps),burn=$('film-burn').getAttribute('aria-checked')==='true',pid=state.project.id;
  if(total>1800)throw Error('最多导出 60 秒');
  const session=(await api(`/api/projects/${pid}/film`,{method:'POST',body:JSON.stringify({width:w,height:h,fps,frames:total,...(clip?{clip_name:clip.name}:{}),...(!pass&&!clip?{play:await window.poohStageHealth?.signature()}: {})})})).id,base=`/api/projects/${pid}/film/${session}`;
  let parts=[],start=0,weight=0,pending=Promise.resolve();const began=performance.now();
  const flush=async()=>{if(!parts.length)return;const body=X.batch(parts),from=start;start+=parts.length;parts=[];weight=0;await pending;pending=send(`${base}/frames?start=${from}`,body);pending.catch(()=>{});};
  const scales=pass==='depth'?shots.map(([a,c])=>depthOf(plan.pose,a,c,fps)):null;
  try{
   for(let i=0;i<total;i++){
    check(scope);const t=(clip?.start||0)+i/fps;if(scales)poohPasses.setNear(scales[shots.findIndex(([a,c])=>i>=a&&i<a+c)]);const p=at(t,plan.pose,w,h,pass);
    if(burn&&!pass){const n=shots.findIndex(([a,c])=>i>=a&&i<a+c);label(`${n+1}  ${clip?.name??programName(t)}${p.focal?'  '+Math.round(p.focal)+' mm':''}`,X.timecode(i,fps),w,h);}
    const jpeg=await bytes(await blob('image/jpeg',.92));parts.push(jpeg);weight+=jpeg.length;if(parts.length>=12||weight>6e6)await flush();
    const left=(performance.now()-began)/(i+1)*(total-i-1)/1000;progress(tr(pass==='depth'?'正在导出深度':pass==='normal'?'正在导出法线':'正在逐帧导出')+` ${i+1} / ${total}`+(i>10?' · '+tr('约剩')+` ${Math.ceil(left)} s`:''),from+share*(i+1)/total);
   }
   await flush();await pending;check(scope);progress(tr('正在编码视频…'),from+share);
   const result=await api(`${base}/finish`,{method:'POST',body:JSON.stringify({shots:withShots&&doc().cuts.length>1?shots:[],...(sound?{sound:{origin:Math.max(0,window.spatialSceneAnimation?.info?.().videoOrigin||0)}}:{})})});
   window.dispatchEvent(new CustomEvent('pooh-film-exported',{detail:{pid,result,name:clip?.name}}));
   if(!clip)window.poohStageHealth?.exported(result,plan.duration,fps);return {...result,ranges:shots,fps,plan,w,h,scales};
  }catch(e){await pending.catch(()=>{});workbenchFetch(base,{method:'DELETE'}).catch(()=>{});throw e;}
 }
 function link(path,name,text){const a=document.createElement('a');a.href=`/api/projects/${state.project.id}/files/${path}?download=1`;a.download=name;a.className='shot-btn';a.textContent=text;links.append(a);return a;}
 function exportFilm(clips){return run(clips?'导出成片':'录制白模预演 MP4',async scope=>{
  const r=await film(scope,clips,.95,!!window.poohSound?.has()&&$('film-sound').getAttribute('aria-checked')==='true');progress(tr('已导出')+` ${r.seconds.toFixed(2)} s · ${r.frames} `+tr('帧')+` · ${r.w}×${r.h} · ${r.fps} fps${r.sound?' · '+tr('带原声'):''}`,1);
  link(r.film,fileName('film.mp4'),'下载成片').classList.add('shot-primary');r.shots.forEach((p,i)=>link(p,fileName(`shot-${String(i+1).padStart(2,'0')}.mp4`),tr('镜头')+' '+(i+1)));
 });}
 $('shot-mp4').onclick=()=>exportFilm(true);$('film-record').onclick=()=>exportFilm(false);

 // ---------------------------------------------------------------- pictures
 $('film-frame').onclick=()=>run('当前画面',async()=>{const t=shot.info().t,[w,h]=size();const p=shot.viewPose(t);if(!p)throw Error('先放一个机位');at(t,p,w,h);save(await blob('image/png'),fileName(`frame-${t.toFixed(1)}s.png`));});
 /* Front, left, right and back of the selected actor, or of what the free view is looking at. */
 function fourPoses(t){
  const id=stage.info().selected,a=doc().actors.find(x=>x.id===id),fov=C.verticalFov(50,16/9);
  return [['正面',0],['左侧',90],['右侧',-90],['背面',180]].map(([name,turn])=>{
   let p;if(a){const s=stage.subject(a.id,t);p=S.followPose({...S.newFollow('follow',a.id,s.yaw*180/Math.PI+turn),size:'full',zoom:.9},s,null,doc().scale.units,fov);}
   else{const y=yaw+turn*Math.PI/180,d=distance*Math.tan(camera.fov*Math.PI/360)/Math.tan(fov*Math.PI/360);p={position:[target.x+d*Math.sin(y)*Math.cos(pitch),target.y+d*Math.sin(pitch),target.z+d*Math.cos(y)*Math.cos(pitch)],target:target.toArray()};}
   return {name,pose:{...p,quaternion:C.aim(THREE,p.position,p.target),fov,focal:50}};
  });
 }
 $('film-four').onclick=()=>run('四向图',async()=>{
  const t=shot.info().t,w=1280,h=720,sheet=document.createElement('canvas');sheet.width=w*2;sheet.height=h*2;const c=sheet.getContext('2d');
  fourPoses(t).forEach((v,i)=>{at(t,v.pose,w,h);c.drawImage(paper,(i%2)*w,Math.floor(i/2)*h);c.font='500 26px Inter,-apple-system,"PingFang SC",sans-serif';c.fillStyle='rgba(255,255,255,.9)';c.fillText(tr(v.name),(i%2)*w+24,Math.floor(i/2)*h+44);});
  save(await blob('image/png',undefined,sheet),fileName('four-views.png'));
 });
 function board(scope,done){
  const plan=shot.film();if(!plan)throw Error('先放一个机位，并让演员或机位动起来，才能导出');
  const fps=+$('film-fps').value,list=X.ranges(doc().cuts,plan.duration,fps),[w,h]=size(),cols=w<h?5:3,cw=w<h?300:560,ch=Math.round(cw*h/w),pad=24,text=66,rows=Math.ceil(list.length/cols);
  const sheet=document.createElement('canvas');sheet.width=pad+cols*(cw+pad);sheet.height=72+rows*(ch+text+pad);const c=sheet.getContext('2d');c.fillStyle='#fff';c.fillRect(0,0,sheet.width,sheet.height);
  c.fillStyle='#16161a';c.font='600 26px Inter,-apple-system,"PingFang SC",sans-serif';c.fillText((state.project?.title||'')+' · '+plan.duration.toFixed(1)+' s',pad,46);
  list.forEach(([first,count],i)=>{
   check(scope);const t=(first+Math.floor(count/2))/fps,p=at(t,plan.pose,w,h),x=pad+(i%cols)*(cw+pad),y=72+Math.floor(i/cols)*(ch+text+pad);c.drawImage(paper,x,y,cw,ch);
   c.fillStyle='#16161a';c.font='600 19px Inter,-apple-system,"PingFang SC",sans-serif';c.fillText((i+1)+'  '+programName(t),x,y+ch+26,cw);c.fillStyle='#62626c';c.font='400 16px Inter,-apple-system,"PingFang SC",sans-serif';
   const f=doc().cameras.find(k=>k.id===S.program(doc(),t))?.follow,who=f&&(f.thing?.name||doc().actors.find(a=>a.id===f.actor)?.name);c.fillText([`${(first/fps).toFixed(1)}–${((first+count)/fps).toFixed(1)} s`,p.focal?Math.round(p.focal)+' mm':'',f?.mode==='follow'?X.SIZE[lang()][f.size]+' · '+who:''].filter(Boolean).join(' · '),x,y+ch+50,cw);
   done?.((i+1)/list.length);
  });
  return sheet;
 }
 $('film-board').onclick=()=>run('分镜图',async scope=>save(await blob('image/png',undefined,board(scope,v=>progress('',v))),fileName('storyboard.png')));
 $('film-pack').onclick=()=>run('AI 视频素材包',async scope=>{
  // The pack's video must stay clean: burnt-in text would be copied by a video model.
  const burn=$('film-burn'),was=burn.getAttribute('aria-checked');let r;burn.setAttribute('aria-checked','false');const guides=$('film-guides').getAttribute('aria-checked')==='true'&&!!window.poohPasses,extra={};try{r=await film(scope,true,guides?.3:.8);if(guides){extra.depth=await film(scope,true,.28,false,'depth',.3);extra.normal=await film(scope,true,.26,false,'normal',.58);}}finally{burn.setAttribute('aria-checked',was);}
  const files=[],get=async p=>{const a=await workbenchFetch(`/api/projects/${state.project.id}/files/${p}`);if(!a.ok)throw Error('读取导出视频失败');return new Uint8Array(await a.arrayBuffer());},no=i=>String(i+1).padStart(2,'0');
  progress(tr('正在整理素材包…'),.85);files.push({name:'film.mp4',data:await get(r.film)});for(let i=0;i<r.shots.length;i++)files.push({name:`shots/shot-${no(i)}.mp4`,data:await get(r.shots[i])});
  for(let i=0;i<r.ranges.length;i++){check(scope);const [a,n]=r.ranges[i];for(const [tag,f] of [['first',a],['last',a+n-1]]){at(f/r.fps,r.plan.pose,r.w,r.h);files.push({name:`frames/shot-${no(i)}-${tag}.png`,data:await bytes(await blob('image/png'))});
   if(guides)for(const pass of ['depth','normal']){if(pass==='depth')poohPasses.setNear(extra.depth.scales[i]);at(f/r.fps,r.plan.pose,r.w,r.h,pass);files.push({name:`frames/shot-${no(i)}-${tag}-${pass}.png`,data:await bytes(await blob('image/png'))});}}}
  for(const pass of Object.keys(extra)){files.push({name:`${pass}.mp4`,data:await get(extra[pass].film)});for(let i=0;i<extra[pass].shots.length;i++)files.push({name:`shots/shot-${no(i)}-${pass}.mp4`,data:await get(extra[pass].shots[i])});}
  // What the place and the people looked like, for tools that take a picture of the look.
  try{for(const [i,f] of ((await window.poohWatch?.originals?.())||[]).entries())files.push({name:`reference/original-${no(i)}-${f.t.toFixed(1)}s.png`,data:await bytes(await blob('image/png',undefined,f.canvas))});}catch(e){console.warn(e);}
  const total=Math.max(...r.ranges.map(([a,n])=>a+n)),cams=[];for(let i=0;i<total;i++){const p=r.plan.pose(i/r.fps);if(p)cams.push({frame:i,position:p.position.map(v=>+v.toFixed(5)),quaternion:p.quaternion.map(v=>+v.toFixed(6)),vertical_fov:+p.fov.toFixed(4)});}
  files.push({name:'cameras.json',data:new TextEncoder().encode(JSON.stringify({coordinates:'Y up, camera looks along -Z, quaternion x y z w',fps:r.fps,width:r.w,height:r.h,units_per_metre:doc().scale.units,shots:r.ranges.map(([a,n],i)=>({shot:i+1,first_frame:a,frames:n,...(extra.depth?{depth_white_at:+extra.depth.scales[i].toFixed(4)}:{})})),frames:cams}))});
  files.push({name:'storyboard.png',data:await bytes(await blob('image/png',undefined,board(scope)))});
  const head=lang()==='en'?'White-model previs. film.mp4: motion and camera. depth.mp4: inverse depth, white is near. normal.mp4: view-space normals. frames/: first and last picture of every shot. reference/: the original video, for the look only. cameras.json: every camera.':'白模预演。film.mp4：动作和机位；depth.mp4：逆深度，白色为近；normal.mp4：视空间法线；frames/：每个镜头的首帧和尾帧；reference/：原片截图，只作外观参考；cameras.json：每一帧的相机。';
  let feet=null;try{feet=window.poohStage?.contacts?.(doc())||null;}catch(e){console.warn('physics',e);}
  files.push({name:'shots.txt',data:new TextEncoder().encode([head,'',...r.ranges.map((v,i)=>X.describe(S,doc(),v,i+1,r.fps,lang(),feet)+'\n')].join('\n'))});
  save(new Blob(X.zip(files),{type:'application/zip'}),fileName('ai-video-pack.zip'));progress(tr('素材包已下载'),1);link(r.film,fileName('film.mp4'),'下载成片');
 });
 /* Pictures for the director's review: [{time, pose}] → canvases. Quiet: no dialog, and the view comes back as it was. */
 async function pictures(list,w,h,pass=null){
  if(busy)throw Error('正在导出，稍后再试');busy=true;const t=shot.info().t,out=[];shot.pause();
  try{open();for(const f of list){if(pass==='depth'){const d=depthOf(()=>f.pose,Math.round(f.time*24),1,24);poohPasses.setNear(d);}at(f.time,f.pose,w,h,pass);const c=document.createElement('canvas');c.width=w;c.height=h;c.getContext('2d').drawImage(paper,0,0);out.push(c);await new Promise(ok=>setTimeout(ok));}}
  finally{close();busy=false;shot.seek(t);}
  return out;
 }
 /* The white film as a video model wants it: 24 fps, 720p, nothing written on it. Null when it did not work out. */
 async function white(){
  if(busy||!stage.ready())return null;let out=null;const fps=$('film-fps').value,was=res,burn=$('film-burn').getAttribute('aria-checked');
  try{$('film-fps').value='24';res=720;$('film-burn').setAttribute('aria-checked','false');await run('导出白模影片',async scope=>{out=await film(scope,false,.95);progress('',1);});}
  finally{$('film-fps').value=fps;res=was;$('film-burn').setAttribute('aria-checked',burn);}
  if(out)out.blocks=!!window.poohBlocks?.active();return out;
 }
 function libraryTrack(id){
  if(id)return t=>shot.poseOf(id,t);
  const source=window.poohLibrary.originalShots();
  if(!source?.cuts.length)throw Error('没有找到原片机位');
  const cuts=[...source.cuts].reverse(),cameras=new Map(source.cameras.map(c=>[c.id,c]));
  return t=>shot.sourcePose(cameras.get((cuts.find(k=>k.t<=t)||cuts.at(-1)).camera),t);
 }
 function downloadCamera(id,start,end){
  const c=id?doc().cameras.find(x=>x.id===id):{name:'原片机位 · 纯白模'};
  if(!c||!(end>start))return shot.say('这个镜头没有可导出的时段');
  return run('下载镜头 · '+c.name,async scope=>{
   const clip={name:c.name,start,duration:end-start,pose:libraryTrack(id)};
   const result=await film(scope,false,.95,false,'clay',0,clip);
   const a=link(result.film,c.name+'.mp4','下载 MP4');a.href=assetURL(result.film);a.click();progress('镜头已导出',1);
  });
 }
 function downloadLibrary(clips){
  if(!clips.length)return;
  return run('一键下载白模',async scope=>{
   const files=[];
   for(const [i,clip] of clips.entries()){
    check(scope);progress('正在准备 '+(i+1)+' / '+clips.length+' · '+clip.name,i/clips.length);
    let path=clip.path;
    if(!path){
     const result=await film(scope,false,1/clips.length,false,'clay',i/clips.length,{...clip,pose:libraryTrack(clip.id)});
     path=result.film;
    }
    const response=await workbenchFetch(assetURL(path));
    if(!response.ok)throw Error('读取失败 · '+clip.name);
    const name=String(i+1).padStart(2,'0')+'-'+clip.name.replace(/[\\/:*?"<>|]/g,'-')+'.mp4';
    files.push({name,data:await bytes(await response.blob())});
   }
   check(scope);save(new Blob(X.zip(files),{type:'application/zip'}),fileName('纯白模.zip'));
  });
 }
 window.poohFilmExport={downloadLibrary,downloadCamera,white,pictures,fourPoses,info:()=>({busy,cancelled,text:$('film-dialog-text').textContent})};
})();
