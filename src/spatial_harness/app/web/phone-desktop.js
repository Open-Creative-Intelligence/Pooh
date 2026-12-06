'use strict';
(()=>{
 const C=PoohPhoneCore,$=id=>document.getElementById(id),shot=window.poohShotMode,stage=window.poohStage,tr=s=>window.poohI18n?.t(s)||s;
 if(!shot||!stage)return;
 let pairing=0,busy=false,primary=true,previewEnabled=false,previewPending=new Map(),lastPreview=0,lastTelemetry=0,lastTakeId=null;
 const diag=new PoohDiagnostics.Diagnostics('desktop');
 let resolution=480,encoding=false,renderSerial=0,capturedSerial=-1,renderSample=0,appliedSample=0;
 const previewCanvas=typeof OffscreenCanvas==='function'?new OffscreenCanvas(1,1):document.createElement('canvas'),previewStats={sent:[],ack:[]};
 let session=null,transport=null,pid=null,controller=null,current=null,connected=false,controlling=true,recording=null,previewId=null,last=performance.now(),lastAttach=0;
 const dialog=document.createElement('dialog');dialog.id='phone-pair-dialog';dialog.innerHTML=`<form method="dialog"><button style="float:right" aria-label="关闭">×</button><h2>连接手机</h2></form><p>扫码后点击「允许使用动作与方向」。</p><p>电脑和手机连接同一个 Wi-Fi，先在电脑上启动手机中转（见 docs/INSTALL.md）。</p><label>中转 HTTPS 地址 <input id="phone-base" type="url" placeholder="https://192.168.1.20:8443" style="width:100%"></label><button id="phone-lan-pair">生成配对二维码</button><details id="phone-relay-box" hidden><summary>自动连接（经第三方服务）</summary><p style="font-size:12px">不需要同一个 Wi-Fi，也不用装证书。配对信息、手机动作和取景画面会经过第三方服务 localhost.run，对方可以看到这些内容。</p><label style="font-size:12px"><input id="phone-relay-consent" type="checkbox"> 我了解画面会经过 localhost.run</label><button id="phone-pair">用自动连接生成二维码</button></details><div id="phone-qr"></div><p id="phone-code"></p><p id="phone-desktop-status" role="status">已断开</p><p id="phone-pair-error" role="alert"></p><button id="phone-desktop-disconnect">断开</button>`;document.body.append(dialog);
 PoohDiagnostics.panel(dialog,diag,()=>transport);
 const buttons=[];for(const parent of [$('workspace-views')||$('view-title')?.parentElement,document.querySelector('#shot-finder .finder-bar')]){if(!parent)continue;const b=document.createElement('button');b.type='button';b.className='phone-connect';b.style.cssText='flex:none;width:auto;max-width:240px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;padding:0 10px;min-height:28px;border-radius:8px;font:12px var(--p-font);background:var(--p-control);color:var(--p-text-2)';b.id=buttons.length?'phone-finder-connect':'phone-view-connect';b.textContent='连接手机';b.onclick=open;parent.append(b);buttons.push(b);}
 try{$('phone-base').value=localStorage.getItem('pooh-phone-base')||'';}catch{}
 function display(ok,name){if(ok&&session)session.wasConnected=true;connected=ok;const label=ok?'已连接 · '+name:session?.pair?'等待手机扫码':session?.wasConnected?'手机已离线，等待重连':session&&name?'手机已配对，正在连接取景':'已断开';$('phone-desktop-status').textContent=tr(label);for(const b of buttons){b.textContent=tr(b.id==='phone-finder-connect'?'连接手机':ok?'已连接 · '+name:session?.pair?'等待手机扫码':session?'已断开 · 连接手机':'连接手机');b.title=tr(label);}}
 function initial(){const p=shot.active()&&shot.renderPose(shot.info().t);return p||{position:camera.position.toArray(),quaternion:camera.quaternion.toArray(),fov:camera.fov};}
 function resetPose(){controller=C.create(initial());current=JSON.parse(JSON.stringify(controller.pose));previewId=shot.active()?shot.activeCamera():null;}
 function stop(){if(!recording)return;const r=recording;capture(Math.min(60,r.start+(performance.now()-r.wall)/1000));recording=null;controlling=false;shot.pause();if(r.project!==state.project?.id)return;// Samples carry absolute playhead time; keep a recoverable copy if draft validation fails.
  window.poohPhone.lastTake=JSON.parse(JSON.stringify(r.frames));
  const frames=r.frames;if(!frames.length)return;const id='phone-'+crypto.randomUUID();const next=C.draft(stage.doc,frames,r.smoothing,shot.outputAspect(),id);
  window.poohDirector.phoneDraft(next,id);lastTakeId=id;current=null;controller=null;previewId=null;shot.seek(frames[0].t);
 }
 function capture(t){if(!recording||!current)return;const r=recording;while(r.next<=t+1e-6&&r.next<=60){r.frames.push({...JSON.parse(JSON.stringify(current)),t:Math.round(r.next*1e6)/1e6});r.next=r.start+r.frames.length/30;}}
 function command(m){let error='';try{
  if(m.action==='recenter'){if(stage.drafting())throw Error('请先完成当前草稿或操作');controlling=true;if(controller)C.recenter(controller);}
  else if(m.action==='stop')stop();
  else if(m.action==='review'){if(recording)throw Error('请先停止手机录制');const take=stage.doc.cameras.find(c=>c.id===lastTakeId);if(!take)throw Error('还没有手机机位可回看');controlling=false;current=null;controller=null;shot.showPicture(take.id,take.keys[0].t,false);shot.play();}
  else{
   if(recording||stage.drafting()||window.poohDirector.info().busy||!stage.ready())throw Error('请先完成当前草稿或操作');
   if(!current)resetPose();
   if(m.action==='snapshot'&&window.poohImageCanvas?.phoneSnapshot(current)){current=null;controller=null;controlling=false;}
   else if(m.action==='snapshot'){if(stage.doc.cameras.length>=24)throw Error('机位过多');const id='phone-'+crypto.randomUUID();window.poohDirector.phoneDraft(C.draft(stage.doc,[{...current,t:shot.info().t}],m.smoothing,shot.outputAspect(),id),id);current=null;controller=null;controlling=false;}
   else if(m.action==='start'){if(stage.doc.cameras.length>=24)throw Error('机位过多');controlling=true;
    if(shot.info().t>=59.99)throw Error('请把时间线移到 60 秒之前');
    shot.enter();shot.pause();recording={project:pid,start:shot.info().t,next:shot.info().t,wall:performance.now(),frames:[],smoothing:m.smoothing};capture(recording.start);
   }
  }
 }catch(e){error=e.message;shot.say(error);}
 transport?.send({type:'ack',ref:m.seq,ok:!error,recording:!!recording,message:error||(m.action==='stop'||m.action==='snapshot'?'手机机位已生成草稿':'')});}
 function markApplied(){appliedSample=renderSample;const p=window.poohPhone;p.appliedSeq=p.receivedSeq;if(p.appliedSampleTime!==p.sampleTime){p.appliedSampleTime=p.sampleTime;p.sampleLatency=performance.timeOrigin+performance.now()-p.sampleTime;}}
 function receive(m){
  if(diag.receive(m,transport))return;
  if(m.type==='link'){previewPending.clear();return;}
  if(m.type==='invitation'&&session){
   installInvite(session,m);return;
  }
  if(m.type==='relay_origin'){
   if(session?.pair&&!connected&&/^https:\/\/[a-z0-9.-]+\.(?:lhr\.life|lhr\.rocks|localhost\.run)$/.test(m.origin))showPairingCode(session,m.origin);
   return;
  }
  if(m.type==='pose'){if(!controlling||stage.drafting())return;if(!controller||previewId!==(shot.active()?shot.activeCamera():null)){resetPose();controller.counts=m.gesture.slice();}C.apply(controller,{...m,aspect:shot.outputAspect()},Math.max(.1,stage.doc.scale.units)*3);window.poohPhone.lastReceived=performance.now();window.poohPhone.receivedSeq=m.seq;window.poohPhone.receivedOrientation=m.q.slice();window.poohPhone.sampleTime=m.sampleTime;}
  else if(m.type==='command'&&m.execute)command(m);
  else if(m.type==='preview'){const pending=previewPending.get(m.received);if(pending){previewStats.ack.push(performance.now()-pending.at);if(previewStats.ack.length>600)previewStats.ack.shift();for(const seq of previewPending.keys())if(seq<=m.received)previewPending.delete(seq);}resolution=m.resolution||480;previewEnabled=m.enabled;if(!m.enabled||m.received===undefined)previewPending.clear();}
 }
 function connect(s){transport?.close();controlling=true;session=s;transport=new PoohPhoneTransport(s,receive,(ok,ended,name,isPrimary)=>{primary=isPrimary!==false;display(ok,name||'');
   if(ok||name)$('phone-pair-error').textContent='';
   if((ok||name)&&s.pair){delete s.pair;display(ok,name);$('phone-qr').replaceChildren();$('phone-code').textContent='';}if(!ok){try{stop();}catch(e){shot.say(e.message);}current=null;controller=null;}if(ended){session=null;transport=null;$('phone-pair-error').textContent='';$('phone-qr').replaceChildren();$('phone-code').textContent=tr('连接已结束，请重新生成二维码');display(false);}});}
 async function disconnect(){pairing++;busy=false;$('phone-pair-error').textContent='';$('phone-qr').replaceChildren();$('phone-code').textContent='';if(session){await fetch('/api/phone/disconnect',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(session)});}transport?.close();transport=null;session=null;current=null;controller=null;display(false);}
 $('phone-desktop-disconnect').onclick=()=>disconnect().catch(e=>$('phone-pair-error').textContent=e.message);
 async function open(){
  const project=state.project?.id;
  if(pid!==project){pid=project;session=null;transport?.close();transport=null;}
  dialog.showModal();
  if(session||busy||!project)return;
  const generation=++pairing;busy=true;
  try{
   const existing=await api(`/api/projects/${project}/phone`);
   if(generation!==pairing||project!==state.project?.id)return;
   if(existing){connect(existing);if(existing.pair)installInvite(existing,existing);return;}
   const relay=await api('/api/phone/relay').catch(()=>null);
   if(generation!==pairing||project!==state.project?.id)return;
   $('phone-relay-box').hidden=!relay||relay.state==='disabled';
   busy=false;if($('phone-base').value)await pair(true);
  }catch(e){if(generation===pairing)$('phone-pair-error').textContent=tr(e.message);}
  finally{if(generation===pairing)busy=false;}
 }
 dialog.addEventListener?.('close',()=>{pairing++;busy=false;});
 function installInvite(s,invite,origin=invite.origin||$('phone-base').value){
  Object.assign(s,{pair:invite.pair,code:invite.code});
  const issued=invite.pair;
  if(origin)showPairingCode(s,origin);
  else{$('phone-qr').replaceChildren();$('phone-code').textContent=tr('请重新生成二维码');}
  display(false);
  setTimeout(()=>{if(session===s&&session.pair===issued){$('phone-qr').replaceChildren();$('phone-code').textContent=tr('二维码已过期');}},invite.expires_in*1000);
 }
 function showPairingCode(s,origin){
   const url=origin+'/phone#'+new URLSearchParams({project:s.project,token:s.pair});
   const qr=qrcode(0,'M');qr.addData(url);qr.make();$('phone-qr').innerHTML=qr.createSvgTag({cellSize:4,margin:16,scalable:true});const size=(qr.getModuleCount()+8)*4;
   $('phone-qr').style.cssText=`width:${size}px;max-width:100%;background:white;margin:16px auto;line-height:0;shape-rendering:crispEdges`;
   $('phone-code').textContent=tr('配对码')+' '+s.code+' · '+tr('10 分钟内有效，仅限一次');$('phone-pair-error').textContent='';
 }
 async function pair(lan){
  if(busy)return;
  const generation=++pairing,project=state.project?.id;
  const valid=()=>generation===pairing&&project===state.project?.id;
  if(session&&!session.pair){$('phone-pair-error').textContent=tr('请先断开已连接的手机');return;}
  busy=true;$('phone-pair-error').textContent='';if(!session)$('phone-qr').replaceChildren();
  try{
   let origin;
   if(lan){
    const u=new URL($('phone-base').value);if(u.protocol!=='https:'||u.username||u.password||u.pathname!=='/'||u.search||u.hash)throw Error('请输入中转的 HTTPS 地址');
    origin=u.origin;localStorage.setItem('pooh-phone-base',origin);
   }else{
    if(!$('phone-relay-consent').checked)throw Error('请先确认画面会经过 localhost.run');
    $('phone-code').textContent=tr('正在准备安全连接，首次可能需要一分钟…');
    let relay=await api('/api/phone/relay',{method:'POST',body:'{}'});
    const deadline=Date.now()+180000;
    while(valid()&&relay.state==='starting'&&Date.now()<deadline){
     await new Promise(r=>setTimeout(r,800));if(!valid())return;
     relay=await api('/api/phone/relay');
    }
    if(!valid())return;
    if(relay.state!=='ready'||!relay.url)throw Error('安全连接暂时不可用，请重试或使用局域网连接');
    origin=relay.url;
   }
   if(!valid())return;
   const renewing=session?.token;
   const s=await api(`/api/projects/${project}/phone`,{method:'POST',body:JSON.stringify({relay:!lan,...(renewing?{renew:renewing}:{})})});
   if(!valid()){
    if(!renewing)await fetch('/api/phone/disconnect',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(s)});return;
   }
   if(renewing!==s.token||!session)connect(s);
   installInvite(session,s,s.origin||origin);
  }catch(e){if(valid()){$('phone-code').textContent='';$('phone-pair-error').textContent=tr(e.message);}}
  finally{if(valid())busy=false;}
 }
 $('phone-pair').onclick=()=>pair(false);
 $('phone-lan-pair').onclick=()=>pair(true);
 function viewMetadata(){const info=shot.info(),aspect=shot.outputAspect(),p=current||initial();return {t:Math.max(0,Math.min(60,info.t||0)),duration:Math.max(0,Math.min(60,stage.doc.length||0)),aspect,focal:Math.max(8,Math.min(400,18/(Math.tan(p.fov*Math.PI/360)*Math.max(1,aspect)))),camera:String(info.camera||'自由视图').slice(0,80),shot:String(info.selected||'').slice(0,80),recording:!!recording};}
 function preview(now){
  if(!connected||!primary||typeof renderer==='undefined')return;
  // A frame already contains telemetry. Sending telemetry first makes bufferedAmount
  // nonzero and drops every frame when a large scene renders below two fps.
  if(previewEnabled&&!encoding&&previewPending.size<2&&renderSerial!==capturedSerial&&now-lastPreview>=1000/24){
   lastPreview=now;capturedSerial=renderSerial;encoding=true;
   sendPreview(now).finally(()=>{encoding=false;});return;
  }
  if(now-lastTelemetry>=500){lastTelemetry=now;transport?.send({type:'telemetry',...viewMetadata()});}
 }
 async function sendPreview(now){
  const sender=transport,link=sender.direct,captured=PoohDiagnostics.now();
  try{
   const source=renderer.domElement,r=source.getBoundingClientRect(),picture=shot.picture?.(),meta=viewMetadata();
   const aspect=meta.aspect,w=Math.min(r.width,r.height*aspect),h=w/aspect;
   const crop=picture?.rect||{left:r.left+(r.width-w)/2,top:r.top+(r.height-h)/2,width:w,height:h};
   const width=Math.round(aspect>=1?resolution:resolution*aspect),height=Math.round(aspect>=1?resolution/aspect:resolution);
   if(previewCanvas.width!==width)previewCanvas.width=width;if(previewCanvas.height!==height)previewCanvas.height=height;
   const sx=(crop.left-r.left)*source.width/r.width,sy=(crop.top-r.top)*source.height/r.height;
   previewCanvas.getContext('2d',{willReadFrequently:true}).drawImage(source,sx,sy,crop.width*source.width/r.width,crop.height*source.height/r.height,0,0,previewCanvas.width,previewCanvas.height);
   let jpeg;
   for(const quality of [.62,.45,.28]){jpeg=await C.encodePreview(previewCanvas,quality);if(jpeg.size<=61440)break;}
   if(!previewEnabled||!connected||!primary||sender!==transport||link!==sender.direct||jpeg.size>61440||previewPending.size>=2)return;
   const bytes=jpeg.size,seq=sender.send({type:'frame',...meta,width,height,captured,jpeg});
   if(seq!=null){previewPending.set(seq,{at:now,bytes});previewStats.sent.push(now);if(previewStats.sent.length>600)previewStats.sent.shift();return true;}
  }catch{} // A tainted/unavailable canvas must never interrupt camera control or a take.
 }
 function frame(now){const dt=Math.min(100,now-last);last=now;
  if(current&&controller&&connected){renderSample=window.poohPhone.sampleTime;const a=1-Math.exp(-dt/25);current.position=current.position.map((x,i)=>x+(controller.pose.position[i]-x)*a);current.quaternion=C.slerp(current.quaternion,controller.pose.quaternion,a);current.fov+=(controller.pose.fov-current.fov)*a;
   if(recording){const t=Math.min(60,recording.start+(now-recording.wall)/1000);shot.seek(t);capture(t);if(t>=60)try{stop();}catch(e){shot.say(e.message);}}
   requestDraw();
  }preview(now);requestAnimationFrame(frame);
 }
 window.poohPhone={diagnostics:()=>diag.data(),didDraw(){renderSerial++;if(connected){diag.tick();diag.applied(appliedSample);}},previewStats,lastReceived:0,receivedSeq:0,open,disconnect,
  controlCanvas(on,pose){controlling=!!on;if(on){resetPose();if(pose){controller=C.create(pose);current=JSON.parse(JSON.stringify(controller.pose));}}else{controller=null;current=null;}},
  pose:id=>connected&&current&&id===previewId?{...current,phonePose:true}:null,rendered:p=>{if(p.phonePose)markApplied();},
  applyCamera(){if(connected&&current&&(!shot.active()||!previewId)){markApplied();camera.position.fromArray(current.position);camera.quaternion.fromArray(current.quaternion);camera.fov=current.fov;camera.updateMatrixWorld(true);camera.updateProjectionMatrix();}},
  info:()=>({connected,previewEnabled,recording:!!recording,pose:current&&JSON.parse(JSON.stringify(current))})};
 window.addEventListener?.('beforeunload',e=>{if(recording){e.preventDefault();e.returnValue='';}});
 setInterval(async()=>{const id=state.project?.id;if(id!==pid){pairing++;busy=false;$('phone-qr').replaceChildren();$('phone-code').textContent='';transport?.close();session=null;transport=null;recording=null;controller=null;current=null;lastTakeId=null;previewPending=new Map();previewEnabled=false;pid=id;display(false);lastAttach=0;}
  if(!pid||session||busy||Date.now()-lastAttach<3000)return;lastAttach=Date.now();try{const s=await api(`/api/projects/${pid}/phone`);if(s&&!session&&!busy&&s.project===state.project?.id){connect(s);if(s.pair)installInvite(s,s);}}catch{}
 },500);requestAnimationFrame(frame);
})();
