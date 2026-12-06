/* Project-local director clips. Camera previews never change the edit list. */
(()=>{
 const stage=window.poohStage,shot=window.poohShotMode,launcher=document.getElementById('director-library');
 if(!stage||!shot||!launcher)return;
 const el=(tag,text)=>{const n=document.createElement(tag);if(text!==undefined)n.textContent=text;return n;};
 const button=(text,fn)=>{const b=el('button',text);b.type='button';b.onclick=fn;return b;};
 const toggle=button('片段库',()=>setOpen(panel.hidden));launcher.before(toggle);
 const panel=el('aside');panel.id='clip-library';panel.hidden=true;viewport.append(panel);
 const header=el('header'),title=el('strong','片段库'),close=button('×',()=>setOpen(false));close.setAttribute('aria-label','关闭片段库');header.append(title,close);
 const tabs=el('nav'),search=el('input'),list=el('div');list.className='clips-list';search.type='search';search.placeholder='搜索片段';search.setAttribute('aria-label','搜索片段');
 const bulk=button('一键下载白模',()=>window.poohFilmExport.downloadLibrary(modelClips()));
 bulk.className='clip-bulk';panel.append(header,tabs,search,bulk,list);panel.setAttribute('aria-label','片段库');
 const player=el('dialog'),video=el('video'),caption=el('strong');video.controls=true;video.playsInline=true;player.className='clip-player';player.append(caption,button('关闭',()=>player.close()),video);document.body.append(player);
 player.onclose=()=>{video.pause();video.removeAttribute('src');video.load();};
 let pid='',tab='镜头',files=[],expanded=false,signature='',readSerial=0,readError='',legacyIndex=false;
 let prepared=null;
 const cacheKey=id=>'pooh-clip-exports-'+id;
 function cached(id){try{return JSON.parse(localStorage.getItem(cacheKey(id))||'[]');}catch{return [];}}
 function setOpen(open){panel.hidden=!open;toggle.setAttribute('aria-expanded',String(open));if(open){sync(true);search.focus();}}
 for(const name of ['镜头','视频'])tabs.append(button(name,()=>{tab=name;search.value='';render();}));
 search.oninput=render;
 function play(path,name){caption.textContent=name;video.src=assetURL(path);player.showModal();video.play().catch(()=>{});}
 async function readFiles(id){
  const serial=++readSerial;let rows=[],error='',fallback=false;
  try{const res=await workbenchFetch('/api/projects/'+id+'/clip-library');
   if(res.status===404){fallback=true;const legacy=await fetch(assetURL('evidence/studio/clip-library.json'));if(legacy.ok)rows=await legacy.json();}
   else if(res.ok)rows=await res.json();else throw Error('视频列表读取失败');
  }catch{error='视频列表读取失败，请重新打开片段库。';}
  let manifest=null;
  try{const r=await fetch(assetURL('evidence/studio/white-model-clips.json'),{cache:'no-store'});if(r.ok)manifest=await r.json();}catch{}
  if(serial!==readSerial||id!==state.project?.id)return;
  prepared=manifest;legacyIndex=fallback;files=Array.isArray(rows)?rows:[];readError=error;if(!panel.hidden)render();
 }
 function sources(){return (state.project?.videos||[]).filter(v=>v.path);}
 function jobs(){const g=window.poohGenerate?.info();return g?.id===pid?g.all||[]:[];}
 function modelClips(){
  const clips=[];
  const end=shot.film()?.duration||window.PoohPrevisStage.filmEnd(stage.doc);
  const sameModel=prepared?.style==='clay'&&prepared.version===state.project.version;
  const ready=sameModel&&!stage.dirty&&prepared.revision===stage.revision;
  const original=sameModel?prepared.original:null;
  if(original||window.poohLibrary.originalShots()?.cuts?.length)clips.push({name:'原片机位 · 纯白模',start:0,duration:end,path:original});
  for(const c of [...stage.doc.cameras].reverse()){
   if(/^source-camera-\d+$/.test(c.id))continue;
   clips.push({id:c.id,name:c.name,start:0,duration:end,path:ready?prepared.clips?.[c.id]:null});
  }
  return clips;
 }
 function render(){
  const scroll=list.scrollTop;list.replaceChildren();for(const b of tabs.children)b.setAttribute('aria-pressed',String(b.textContent===tab));
  const q=search.value.trim().toLowerCase(),matches=t=>String(t).toLowerCase().includes(q);
  function row(name,kind,click,thumb,download){
   const b=button('',click);b.className='clip-row';b.title=name;
   const icon=el('span');icon.className='clip-thumb';
   if(thumb)thumb(icon);else icon.textContent='▶';
   const label=el('span');label.append(el('b',name),el('small',kind));b.append(icon,label);const line=el('div');line.className='clip-item';line.append(b);
   if(download){const d=button('↓',download);d.className='clip-download';d.title='下载 '+name;d.setAttribute('aria-label',d.title);line.append(d);}
   list.append(line);return b;
  }
  function direct(path,name){
   const a=el('a');a.href=assetURL(path);const ext=path.split('.').pop();a.download=name.toLowerCase().endsWith('.'+ext.toLowerCase())?name:name+'.'+ext;
   document.body.append(a);a.click();a.remove();
  }
  const models=modelClips();bulk.hidden=tab!=='镜头'||!models.length;bulk.textContent='一键下载白模（'+models.length+'）';
  let originalCuts;
  function camera(c){
   const end=shot.film()?.duration||window.PoohPrevisStage.filmEnd(stage.doc);
   let at=0,until=end;
   if(/^source-camera-\d+$/.test(c.id)){
    originalCuts??=window.poohLibrary.originalShots()?.cuts||stage.doc.cameras
     .filter(cam=>/^source-camera-\d+$/.test(cam.id)&&cam.keys.length)
     .map(cam=>({camera:cam.id,t:cam.keys[0].t})).sort((a,b)=>a.t-b.t);
    const i=originalCuts.findIndex(k=>k.camera===c.id);
    at=i>=0?originalCuts[i].t:c.keys?.[0]?.t||0;
    until=i>=0?Math.min(originalCuts[i+1]?.t??end,end):end;
   }
   const path=models.find(item=>item.id===c.id)?.path;
   row(c.name,c.follow?.mode==='pov'?'人物第一视角 · 纯白模':'机位 · 纯白模',()=>{if(path)return play(path,c.name);shot.setActive(c.id);shot.showPicture(c.id,at,false);setOpen(false);},icon=>{
    const thumb=el('canvas');thumb.width=176;thumb.height=99;icon.append(thumb);
    const pose=shot.poseOf(c.id,at);if(pose)try{window.poohLibrary.paint(pose,thumb,at,true);}catch{icon.textContent='▶';}
   },()=>path?direct(path,c.name):window.poohFilmExport.downloadCamera(c.id,at,until));
  }
  if(tab==='镜头'){
   const cams=stage.doc.cameras,original=cams.filter(c=>/^source-camera-\d+$/.test(c.id)),others=cams.filter(c=>!original.includes(c));
   for(const c of [...others].reverse())if(matches(c.name+' '+(c.follow?.mode==='pov'?'第一视角':'')))camera(c);
   const preview=models.find(m=>!m.id);
   if(preview&&matches(preview.name)){const download=()=>preview.path?direct(preview.path,preview.name):window.poohFilmExport.downloadCamera(null,0,preview.duration);row(preview.name,'整段 MP4',preview.path?()=>play(preview.path,preview.name):download,null,download);}
   const found=original.filter(c=>matches(c.name)),groupMatches=matches('原片');
   if(original.length&&(found.length||groupMatches)){
    const show=expanded||!!q,group=row('原片机位',original.length+' 个原片机位',()=>{expanded=!expanded;render();},null,null);
    group.setAttribute('aria-expanded',String(show));group.firstChild.textContent=show?'▾':'▸';
    if(show)for(const c of groupMatches?original:found)camera(c);
   }
  }else{
   const entries=new Map();
   const add=(path,name,kind)=>{if(path&&!entries.has(path))entries.set(path,{name,kind});};
   for(const j of [...jobs()].reverse())if(j.status==='done')add(j.film,j.name||'生成成片','生成视频');
   for(const f of [...(legacyIndex?cached(pid):[]),...files])add(f.path,f.name,'白模视频');
   add(state.project?.white_model_preview,'白模预览','白模视频');add(state.project?.white_model_comparison,'原片对齐','白模视频');
   for(const v of sources())add(v.path,v.name||'原片','原始素材');
   for(const [path,{name,kind}] of entries)if(matches(name+' '+kind))row(name,kind,()=>play(path,name),null,()=>direct(path,name));
   if(readError)list.append(el('p',readError));
  }
  if(!list.children.length)list.append(el('p',q?'没有匹配的片段':'暂无片段'));list.scrollTop=scroll;
 }
 function sync(force=false){
  if(!shot.active()||!document.body.classList.contains('director-on')){if(!panel.hidden)setOpen(false);return;}
  if(panel.hidden)return;
  const id=state.project?.id;if(!id)return;
  if(id!==pid){if(player.open)player.close();pid=id;prepared=null;files=[];readError='';search.value='';expanded=false;tab='镜头';force=true;}
  if(force)readFiles(id);
  const key=JSON.stringify([stage.doc.cameras.map(c=>[c.id,c.name,c.keys,c.follow]),stage.doc.cuts,jobs().map(j=>[j.id,j.status]),state.project.version,stage.dirty,stage.revision]);
  if(force||key!==signature){signature=key;render();}
 }
 window.addEventListener('pooh-film-exported',({detail:{pid:id,result,name}})=>{
  const paths=[result.film,...(result.shots||[])].filter(Boolean);
  try{const old=cached(id),now=paths.map(path=>({path,name:(name&&path===result.film)?name:(path.endsWith('/film.mp4')?'导演台导出':path.split('/').pop())+' · '+path.split('/').at(-2).slice(0,6)}));localStorage.setItem(cacheKey(id),JSON.stringify([...now,...old.filter(f=>!paths.includes(f.path))]));}catch{}
  if(id===pid&&!panel.hidden)sync(true);
 });
 setInterval(()=>{if(player.open&&pid!==state.project?.id)player.close();sync();},650);
})();
