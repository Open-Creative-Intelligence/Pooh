(function(root){
 'use strict';
 function createRecorder(env){
  let stream=null,recorder=null,chunks=[],bytes=0,phase='idle',disposed=false,timer=null;
  const notify=value=>{phase=value;env.onState(value);};
  function release(){if(timer!==null){env.clearTimeout(timer);timer=null;}stream?.getTracks().forEach(t=>t.stop());stream=null;}
  function stop(){if(recorder&&recorder.state!=='inactive'){notify('stopping');recorder.stop();}}
  async function start(){
   if(phase!=='idle'||disposed)return;
   notify('selecting');
   try{
    stream=await env.getStream();
    if(disposed){release();return;}
    const mime=['video/mp4;codecs=avc1.42E01E','video/mp4','video/webm;codecs=vp9','video/webm;codecs=vp8','video/webm'].find(x=>env.MediaRecorder.isTypeSupported(x));
    recorder=new env.MediaRecorder(stream,mime?{mimeType:mime}:undefined);chunks=[];bytes=0;
    recorder.ondataavailable=e=>{if(e.data?.size){chunks.push(e.data);bytes+=e.data.size;if(bytes>=256*1024*1024){env.onNotice('录制已达到大小上限，正在保存。');stop();}}};
    recorder.onstop=()=>{const type=recorder.mimeType||chunks[0]?.type||'video/webm';release();recorder=null;notify('idle');if(chunks.length&&!disposed)env.onComplete(new env.Blob(chunks,{type}),type.startsWith('video/mp4')?'mp4':'webm');else if(!disposed)env.onNotice('没有录到画面，请重新录制。');chunks=[];};
    recorder.onerror=()=>{env.onNotice('录制中断，将尝试保存已录制的部分。');stop();};
    stream.getVideoTracks().forEach(t=>t.addEventListener('ended',stop));
    recorder.onstart=()=>{if(!disposed&&recorder?.state==='recording')env.onStarted?.();};
    recorder.start(1000);notify('recording');timer=env.setTimeout(()=>{env.onNotice('已录制 10 分钟，正在保存。');stop();},600000);
   }catch(error){release();recorder=null;notify('idle');if(!disposed)env.onNotice(error.name==='NotAllowedError'?'已取消录屏或未允许共享画面。':'无法录屏：'+(error.message||'请使用支持录屏的浏览器'));}
  }
  return {start,stop,get phase(){return phase;},dispose(){disposed=true;stop();release();}};
 }
 async function toMp4(blob,send,signal){
  if(blob.type.startsWith('video/mp4'))return blob;
  const response=await send('/api/export/mp4',{method:'POST',headers:{'Content-Type':blob.type||'video/webm'},body:blob,signal});
  if(!response.ok){let message='MP4 转换失败';try{message=(await response.json()).error||message;}catch(_){}throw Error(message);}
  const result=await response.blob();if(!result.size||!result.type.startsWith('video/mp4'))throw Error('服务器没有返回有效 MP4');return result;
 }
 if(typeof module!=='undefined')module.exports={createRecorder,toMp4};
 if(typeof document==='undefined')return;
 const viewport=document.getElementById('viewport');if(!viewport)return;
 const panel=document.createElement('div');panel.className='screen-recording-controls';panel.innerHTML='<a class="prepared" aria-disabled="true">下载对照 MP4</a><select aria-label="导出画面"><option value="pair">左右对照</option><option value="model">仅白模</option></select><button type="button">导出 MP4</button><a class="original" hidden>下载原视频</a><select class="generation-version" aria-label="生成视频版本" hidden></select><button class="generated-watch" type="button" hidden>▶ 查看生成视频</button><a class="generated" hidden>下载生成视频</a><a class="generated-comparison" hidden>下载三列对照</a><a class="generated-ab" hidden>下载新旧对照</a><span role="status"></span><a class="result" hidden>下载结果</a>';viewport.append(panel);
 const button=panel.querySelector('button'),status=panel.querySelector('span'),download=panel.querySelector('.result'),original=panel.querySelector('.original'),prepared=panel.querySelector('.prepared'),mode=panel.querySelector('select');let url=null,raf=0,exporting=false,closed=false,captureMode='pair';const conversion=new AbortController();
 const compareButton=document.createElement('button');compareButton.type='button';compareButton.textContent='导出对比视频';
 const output=document.createElement('canvas'),ctx=output.getContext('2d');
 const video=document.querySelector('#source-video-comparison video');
 const generationVersion=panel.querySelector('.generation-version');let generationProject=null,selectedGeneration=null,lastDownloadProject=null,generationOptionsSignature=null;
 function updateOriginal(project=typeof state!=='undefined'?state.project:null){
  window.spatialGeneratedResults?.refresh(project);
  panel.querySelector('.generated-watch').hidden=![project?.h3_generation,...(project?.h3_generation_variants||[])].some(v=>v?.video);
  const ready=!!project?.comparison_video;
  prepared.hidden=false;prepared.setAttribute('aria-disabled',String(!ready));
  prepared.textContent='下载对照 MP4';
  prepared.title=ready?'直接下载已生成的左右对照视频（原视频＋白模）':'尚无已生成对照视频，可使用旁边的导出 MP4';
  if(ready){
   const path=project.comparison_video.split('/').map(encodeURIComponent).join('/');
   prepared.href='/api/projects/'+encodeURIComponent(project.id)+'/files/'+path+'?v='+encodeURIComponent(project.version)+'&download=1';
   prepared.download='Spatial-pair.mp4';
  }else{prepared.removeAttribute('href');prepared.removeAttribute('download');}
  if(generationProject!==project?.id){generationProject=project?.id;selectedGeneration=null;}
  lastDownloadProject=project;
  const variants=[project?.h3_generation,...(project?.h3_generation_variants||[])].filter((v,i,a)=>v?.video&&a.findIndex(x=>x?.video===v.video)===i);
  const chosen=variants.find(v=>v.video===selectedGeneration)||variants[0];selectedGeneration=chosen?.video||null;
  generationVersion.hidden=variants.length<2;
  const optionsSignature=JSON.stringify([project?.id,variants.map(v=>[v.video,v.label])]);
  if(optionsSignature!==generationOptionsSignature){
   generationOptionsSignature=optionsSignature;generationVersion.innerHTML='';
   for(const [i,variant] of variants.entries()){const option=document.createElement('option');option.value=variant.video;option.textContent=variant.label||(i===0?'当前视频':'其他候选');generationVersion.append(option);}
  }
  generationVersion.value=selectedGeneration||'';
  for(const [selector,key,label] of [['.generated','video','generated'],['.generated-comparison','triple_comparison','source-white-generated'],['.generated-ab','previous_comparison','previous-vs-new']]){
   const link=panel.querySelector(selector),relative=chosen?.[key];
   link.hidden=!relative;
   if(relative){link.href='/api/projects/'+encodeURIComponent(project.id)+'/files/'+relative.split('/').map(encodeURIComponent).join('/')+'?download=1';link.download='Spatial-'+label+'.mp4';link.title='AI 生成候选 · 效果尚未验收';}
   else{link.removeAttribute('href');link.removeAttribute('download');}
  }
  original.hidden=!video?.getAttribute('src');
  if(!original.hidden){original.href=video.src;const extension=new URL(video.src,location.href).pathname.match(/\.(mp4|webm)$/i)?.[1];original.download='input-video'+(extension?'.'+extension:'');}
 }
 prepared.onclick=e=>{if(prepared.getAttribute('aria-disabled')==='true'){e.preventDefault();toast('还没有已生成的对照视频，请点击“导出 MP4”');}};
 generationVersion.onchange=()=>{selectedGeneration=generationVersion.value;updateOriginal(lastDownloadProject);};
 panel.querySelector('.generated-watch').onclick=()=>window.spatialGeneratedResults?.open(panel.querySelector('.generated-watch'));
 window.spatialVideoDownloads={refresh:updateOriginal,compareButton};
 video?.addEventListener('loadedmetadata',()=>updateOriginal());updateOriginal();
 if(!output.captureStream||!root.MediaRecorder){compareButton.disabled=true;compareButton.title='此浏览器不能录制，已有 MP4 仍可下载';button.disabled=true;mode.disabled=true;status.textContent='此浏览器不能录制，已有 MP4 仍可下载';return;}
 function paint(){
  const tile=640,h=output.height;ctx.fillStyle='#202122';ctx.fillRect(0,0,output.width,h);
  if(captureMode==='pair')ctx.drawImage(video,0,0,tile,h);
  const view=renderer.getCurrentViewport(new THREE.Vector4()),canvas=renderer.domElement;
  const scale=Math.min(tile/view.z,h/view.w),w=view.z*scale,modelHeight=view.w*scale;
  ctx.drawImage(canvas,view.x,canvas.height-view.y-view.w,view.z,view.w,(captureMode==='pair'?tile:0)+(tile-w)/2,(h-modelHeight)/2,w,modelHeight);
  raf=requestAnimationFrame(paint);
 }
 const recording=createRecorder({MediaRecorder:root.MediaRecorder,Blob:root.Blob,getStream:async()=>{
  if(!video||video.readyState<2||!window.spatialSceneAnimation?.state())throw Error('请先打开带原视频和白模的项目，等待视频加载完成');
  captureMode=mode.value;
  await window.spatialSceneAnimation.prepareExport();
  output.width=mode.value==='pair'?1280:640;output.height=Math.max(2,Math.round(640*video.videoHeight/video.videoWidth/2)*2);paint();return output.captureStream(30);
 },onStarted:()=>window.spatialSceneAnimation.exportPlayback(),setTimeout:root.setTimeout.bind(root),clearTimeout:root.clearTimeout.bind(root),onNotice:message=>toast(message),onState:phase=>{
  button.disabled=phase==='selecting'||phase==='stopping';mode.disabled=phase!=='idle';button.textContent=phase==='recording'?'停止并下载':phase==='idle'?'导出 MP4':'正在准备…';status.textContent=phase==='recording'?'正在导出 · 只包含画面，不含声音':'';
  compareButton.disabled=button.disabled;compareButton.textContent=phase==='idle'?'导出对比视频':button.textContent;
  panel.classList.toggle('recording',phase==='recording');
  if(phase==='idle'){cancelAnimationFrame(raf);window.spatialSceneAnimation?.pause();}
 },onComplete:async(blob,extension)=>{
  exporting=true;button.disabled=true;mode.disabled=true;button.textContent='正在生成 MP4…';compareButton.disabled=true;compareButton.textContent=button.textContent;status.textContent=extension==='mp4'?'正在保存 MP4':'正在转换为 MP4…';download.hidden=true;
  let result=blob,format=extension,failed=false;
  try{result=await toMp4(blob,workbenchFetch,conversion.signal);format='mp4';}
  catch(error){if(closed)return;failed=true;toast('MP4 转换失败：'+error.message);status.textContent='未生成 MP4，请重新导出或下载已生成 MP4';}
  finally{exporting=false;if(!closed){button.disabled=false;mode.disabled=false;button.textContent='导出 MP4';compareButton.disabled=false;compareButton.textContent='导出对比视频';}}
  if(closed||failed)return;
  if(url)URL.revokeObjectURL(url);url=URL.createObjectURL(result);download.href=url;download.download='Spatial-'+captureMode+'-'+new Date().toISOString().replace(/[:.]/g,'-')+'.'+format;download.textContent=failed?'下载临时 WebM':'下载 MP4';download.hidden=false;
  if(!failed){download.click();status.textContent='MP4 已生成，可再次下载';}

 }});
 // The model timeline can end before the final source-video frame.
 function finishPlayback(){
  if(!video.paused||recording.phase!=='recording')return;
  // Allow the compositor and captureStream to present the last model/video frame.
  requestAnimationFrame(()=>requestAnimationFrame(()=>{if(video.paused)recording.stop();}));
 }
 video?.addEventListener('pause',finishPlayback);
 compareButton.onclick=()=>{
  if(exporting)return;
  if(recording.phase==='recording'){recording.stop();return;}
  if(recording.phase==='idle'){mode.value='pair';recording.start();}
 };
 video?.addEventListener('ended',finishPlayback);
 video?.addEventListener('emptied',()=>{recording.stop();updateOriginal();original.hidden=true;download.hidden=true;});
 button.onclick=()=>{if(exporting)return;recording.phase==='recording'?recording.stop():recording.start();};
 root.addEventListener('pagehide',()=>{closed=true;conversion.abort();recording.dispose();cancelAnimationFrame(raf);if(url)URL.revokeObjectURL(url);});
})(typeof window==='undefined'?globalThis:window);
