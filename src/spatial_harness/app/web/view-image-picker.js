/* Project-scoped reference picker. Video previews remain local; the server freezes the chosen frame. */
'use strict';
window.poohViewReferencePicker=(()=>{
 const ROLES=window.poohI18n?.viewImageRoles||{identity:'认人图',expression:'表情和动作细节',setting:'布景图',prop:'道具参考',style:'风格参考',lighting:'光线参考',base:'编辑底图','design-card':'物体外观卡'};
 const tr=s=>window.poohI18n?.t(s)||s;
 const node=(tag,text)=>{const e=document.createElement(tag);if(text)e.textContent=tr(text);return e;};
 function cropBox(a,b){return [Math.min(a[0],b[0]),Math.min(a[1],b[1]),Math.max(a[0],b[0]),Math.max(a[1],b[1])];}
 async function open({catalogue,file,objects,onselect,initial=null}){
  const dialog=node('dialog');dialog.id='vi-picker';dialog.style.cssText='width:min(820px,90vw);max-height:90vh;overflow:auto;background:#202329;color:white';
  const title=node('h3','选择参考图'),tabs=node('nav'),body=node('div'),preview=node('div'),image=node('img'),box=node('div'),form=node('div'),error=node('p');
  preview.style.cssText='position:relative;max-width:620px;touch-action:none';image.style.cssText='display:block;width:100%;user-select:none';image.draggable=false;
  box.style.cssText='position:absolute;border:2px solid #ffd44a;pointer-events:none;display:none';preview.append(image,box);
  const role=node('select');role.id='vi-picker-role';for(const [k,v] of Object.entries(ROLES))role.append(new Option(tr(v),k));
  const who=node('select');who.id='vi-picker-who';who.setAttribute('aria-label',tr('对应人物或物体'));
  const note=node('input');note.id='vi-picker-note';note.placeholder=tr('参考说明，例如只参考衣服');note.maxLength=500;
  const clear=node('button','使用整张'),use=node('button','加入参考图'),close=node('button','取消');use.id='vi-picker-use';use.disabled=true;
  const help=node('p','拖动框选参考区域，不框选则使用整张');
  form.append(role,who,note,help,clear,use,close);dialog.append(title,tabs,body,preview,form,error);document.body.append(dialog);
  let selection=null,region=null,anchor=null,video=null,disposed=false,thumbVideo=null,thumbnailEpoch=0;
  const stopThumbnails=()=>{thumbnailEpoch++;if(thumbVideo){thumbVideo.pause();thumbVideo.removeAttribute('src');thumbVideo.load();thumbVideo=null;}};
  const cleanup=()=>{disposed=true;stopThumbnails();if(video){video.pause();video.removeAttribute('src');video.load();}dialog.remove();};
  close.onclick=cleanup;dialog.addEventListener('cancel',cleanup);
  function subjects(){
   const previous=who.value;who.replaceChildren(new Option(tr('请选择对应人物或物体'),''));
   for(const obj of objects.filter(o=>['identity','expression'].includes(role.value)?(o.person||o.animal):role.value==='design-card'?true:role.value==='prop'?!(o.person||o.animal):false)){
    const option=new Option(obj.asset_label,String(obj.id));option.dataset.user='1';who.append(option);
   }
   who.value=previous;who.hidden=!['identity','expression','prop','design-card'].includes(role.value);
  }
  role.onchange=subjects;subjects();
  function select(value,src){selection=value;image.src=src;region=null;box.style.display='none';use.disabled=false;}
  const position=e=>{const r=preview.getBoundingClientRect();return [Math.max(0,Math.min(1,(e.clientX-r.left)/r.width)),Math.max(0,Math.min(1,(e.clientY-r.top)/r.height))];};
  preview.onpointerdown=e=>{if(!selection)return;anchor=position(e);preview.setPointerCapture(e.pointerId);};
  preview.onpointermove=e=>{if(!anchor)return;region=cropBox(anchor,position(e));const [x,y,r,b]=region;Object.assign(box.style,{display:'block',left:100*x+'%',top:100*y+'%',width:100*(r-x)+'%',height:100*(b-y)+'%'});};
  preview.onpointerup=()=>{anchor=null;if(region&&(region[2]-region[0]<.005||region[3]-region[1]<.005)){region=null;box.style.display='none';}};
  clear.onclick=()=>{region=null;box.style.display='none';};
  use.onclick=()=>{
   if(!selection)return;
   if(['identity','expression','prop','design-card'].includes(role.value)&&!who.value){error.textContent=tr('请选择对应人物或物体');return;}
   const object=objects.find(o=>String(o.id)===who.value);
   onselect({...selection,manual:true,purpose:role.value,person:object?.asset_label,object_id:object?.id,note:note.value,crop_fraction:region,src:image.src});cleanup();
  };
  function gallery(rows,generated=false){
   const grid=node('div');grid.style.cssText='display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:8px';body.append(grid);
   for(const r of rows){
    const b=node('button'),thumb=node('img');thumb.src=file(r.source_path);thumb.loading='lazy';thumb.style.width='100%';
    const label=node('span');label.textContent=r.name+(r.accepted?' · '+tr('已采用'):'');b.append(thumb,label);
    b.onclick=()=>select({source:generated?{task_id:r.task_id,result_index:r.result_index}:r.reference_id?{reference_id:r.reference_id}:{sample_index:r.sample_index},name:r.name},file(r.source_path));grid.append(b);
   }
   if(!rows.length)body.append(node('p','暂无可用图片'));
  }
  function videos(){
   const selectVideo=node('select');selectVideo.id='vi-picker-video';selectVideo.hidden=true;body.append(selectVideo);const videoGrid=node('div');videoGrid.style.cssText='display:flex;gap:8px;overflow:auto';body.append(videoGrid);
   for(const r of catalogue.videos){const o=new Option(r.name||r.path,r.id);o.dataset.user='1';selectVideo.append(o);}
   if(!catalogue.videos.length){body.append(node('p','项目没有原视频'));return;}
   video=node('video');video.controls=true;video.preload='metadata';video.style.cssText='width:100%;max-height:300px';body.append(video);
   const range=node('input');range.type='range';range.min=0;range.step=.001;range.id='vi-frame-time';
   const time=node('output'),prev=node('button','上一帧'),next=node('button','下一帧'),pick=node('button','用这一帧');pick.id='vi-use-frame';body.append(range,time,prev,next,pick);
   const strip=node('div');strip.style.cssText='display:flex;overflow-x:auto;gap:3px';body.append(strip);
   const current=()=>catalogue.videos.find(v=>v.id===selectVideo.value);
   const seek=t=>{video.pause();video.currentTime=Math.max(0,Math.min(Number.isFinite(video.duration)?video.duration:0,t));};
   const frameStep=()=>1/(Number(current()?.fps)||25);
   prev.onclick=()=>seek(video.currentTime-frameStep());next.onclick=()=>seek(video.currentTime+frameStep());range.oninput=()=>seek(Number(range.value));
   video.onloadedmetadata=()=>{range.max=video.duration;range.value=0;};
   video.ontimeupdate=()=>{range.value=video.currentTime;time.textContent=video.currentTime.toFixed(3)+' s';};
   pick.onclick=()=>{if(video.readyState<2)return;video.pause();const cv=node('canvas');cv.width=video.videoWidth;cv.height=video.videoHeight;cv.getContext('2d').drawImage(video,0,0);
    const r=current(),t=video.currentTime;select({source:{video_id:r.id,time_seconds:t},name:(r.name||'Video')+' @ '+t.toFixed(3)+'s'},cv.toDataURL('image/png'));};
   const load=()=>{stopThumbnails();video.src=file(current().path);strip.replaceChildren();
    const frames=catalogue.images.filter(r=>r.kind==='keyframe'&&r.time_seconds!=null&&(!r.origin_video_id&&catalogue.videos.length===1||r.origin_video_id===current().id));
    for(const r of frames.filter((_,i)=>i%Math.max(1,Math.ceil(frames.length/24))===0)){
     const b=node('button'),img=node('img');img.src=file(r.source_path);img.style.width='90px';img.loading='lazy';b.title=r.time_seconds.toFixed(3)+' s';b.append(img);b.onclick=()=>seek(r.time_seconds);strip.append(b);
    }
    if(!frames.length){
     const probe=node('video'),epoch=thumbnailEpoch;thumbVideo=probe;probe.muted=true;probe.preload='auto';
     const wait=event=>new Promise((ok,no)=>{probe.addEventListener(event,ok,{once:true});probe.addEventListener('error',no,{once:true});});
     const ready=wait('loadeddata');probe.src=file(current().path);
     (async()=>{try{
      await ready;
      for(let i=0;i<12&&!disposed&&epoch===thumbnailEpoch;i++){
       const at=probe.duration*(i+.5)/12,seeked=wait('seeked');probe.currentTime=at;await seeked;
       if(disposed||epoch!==thumbnailEpoch)return;
       const canvas=node('canvas');canvas.width=128;canvas.height=Math.max(1,Math.round(128*probe.videoHeight/probe.videoWidth));canvas.getContext('2d').drawImage(probe,0,0,canvas.width,canvas.height);
       const b=node('button'),img=node('img');img.src=canvas.toDataURL('image/png');img.style.width='90px';b.title=at.toFixed(3)+' s';b.append(img);b.onclick=()=>seek(at);strip.append(b);
      }
     }catch{}finally{if(thumbVideo===probe){probe.removeAttribute('src');probe.load();thumbVideo=null;}}})();
    }
   };selectVideo.onchange=load;for(const r of catalogue.videos){const b=node('button',r.name||r.path);const thumb=catalogue.images.find(i=>i.kind==='keyframe'&&(!i.origin_video_id||i.origin_video_id===r.id));if(thumb){const img=node('img');img.src=file(thumb.source_path);img.style.cssText='width:100px;display:block';b.append(img);}b.onclick=()=>{selectVideo.value=r.id;load();};videoGrid.append(b);}load();
  }
  function upload(){
   const input=node('input');input.type='file';input.accept='image/*';input.id='vi-picker-upload';body.append(input);
   input.onchange=async()=>{try{const f=input.files[0];if(!f)return;const bitmap=await createImageBitmap(f),cv=node('canvas'),scale=Math.min(1,2048/Math.max(bitmap.width,bitmap.height));
    cv.width=Math.round(bitmap.width*scale);cv.height=Math.round(bitmap.height*scale);cv.getContext('2d').drawImage(bitmap,0,0,cv.width,cv.height);bitmap.close();
    if(disposed)return;const src=cv.toDataURL('image/png');select({source:{upload:src,name:f.name},name:f.name},src);
   }catch(e){error.textContent=e.message;}};
  }
  for(const [name,show] of [['视频帧',videos],['项目图片',()=>gallery(catalogue.images)],['之前的生成图',()=>gallery(catalogue.generated,true)],['从电脑上传',upload]]){
   const b=node('button',name);b.dataset.sourceTab=name;b.onclick=()=>{stopThumbnails();if(video){video.pause();video=null;}body.replaceChildren();show();};tabs.append(b);
  }
  dialog.showModal();tabs.firstChild.click();
  if(initial){select(initial,initial.src);role.value=initial.purpose in ROLES?initial.purpose:'setting';subjects();who.value=String(objects.find(o=>o.asset_label===initial.person)?.id||initial.object_id||'');note.value=initial.note||'';}
 }
 return {open,cropBox,roles:ROLES};
})();
