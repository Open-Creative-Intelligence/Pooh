'use strict';
(()=>{
 const $=id=>document.getElementById(id),C=PoohPhoneCore,tr=s=>window.poohI18n?.t(s)||s;
 const defaults={sensitivity:1,smoothing:.4,speed:1,locked:false,grid:true,preview:true,resolution:480};let settings={...defaults};
 try{const saved=JSON.parse(localStorage.getItem('pooh-phone-settings')||'{}');for(const k of Object.keys(defaults))if(typeof saved[k]===typeof defaults[k])settings[k]=saved[k];}catch{}
 for(const k of ['sensitivity','speed'])settings[k]=Number.isFinite(settings[k])?Math.max(.1,Math.min(3,settings[k])):1;
 settings.smoothing=Number.isFinite(settings.smoothing)?Math.max(0,Math.min(1,settings.smoothing)):.4;
 const save=()=>{try{localStorage.setItem('pooh-phone-settings',JSON.stringify(settings));}catch{}};
 let session,transport,connected=false,q=[0,0,0,1],counts=[0,0,0,0,0,0],pending=null,recording=false,orientationReady=false,sensorListening=false,sampleTime=0,focal=null,rawFocal=35,lastStop=null,last=performance.now(),metadata={t:0,duration:0},metaAt=last,drawer=false;
 if(![360,480,720].includes(settings.resolution))settings.resolution=480;
 const diag=new PoohDiagnostics.Diagnostics('phone');
 PoohDiagnostics.panel($('phone-settings'),diag,()=>transport);
 $('phone-resolution').value=settings.resolution;
 $('phone-resolution').onchange=e=>{settings.resolution=Number(e.target.value);save();previewRequest();};
 const metrics={frames:[],rtt:0};const status=s=>$('phone-status').textContent=tr(s),message=s=>$('phone-message').textContent=tr(s);
 const sticks={move:{id:null,value:[0,0]},aim:{id:null,value:[0,0]}};
 function controls(){document.querySelectorAll('[data-action]').forEach(b=>b.disabled=!connected||pending!==null);$('phone-review').disabled=!connected||pending!==null||recording;}
 function setRecording(value){recording=value;document.body.classList.toggle('recording',value);$('phone-record').dataset.action=value?'stop':'start';$('phone-record').setAttribute('aria-label',tr(value?'停止录制':'开始录制'));controls();}
 function syncSettings(){
  for(const k of ['sensitivity','smoothing','speed'])$('phone-'+k).value=settings[k];
  $('phone-lock').checked=settings.locked;$('phone-grid-toggle').checked=settings.grid;$('phone-preview-toggle').checked=settings.preview;
  $('phone-grid').hidden=!settings.grid;$('phone-gyro').setAttribute('aria-pressed',String(!settings.locked));
  $('phone-aim-label').textContent=tr(settings.locked?'转向':'升降 / 摇移');$('phone-aim-hint').textContent=tr(settings.locked?'上下俯仰 · 左右摇移':'上下升降 · 左右摇移');
  if(settings.preview&&$('phone-preview').hidden)$('phone-preview-note').textContent=tr(connected?'等待取景画面':'正在连接电脑取景器');
  if(!settings.preview){$('phone-preview').hidden=true;$('phone-preview-note').hidden=false;$('phone-preview-note').textContent=tr('预览已关闭');}
 }
 function previewRequest(received){if(connected)transport?.send({type:'preview',resolution:settings.resolution,enabled:settings.preview&&!document.hidden,...(received===undefined?{}:{received})});}
 function rotated(){return document.body.classList.contains('manual-landscape')&&window.matchMedia('(orientation: portrait)').matches;}
 function touchPoint(e,el){
  const r=el.getBoundingClientRect();
  return rotated()?[e.clientY-r.top,r.right-e.clientX]:[e.clientX-r.left,e.clientY-r.top];
 }
 $('phone-landscape').onclick=()=>{
  const enabled=!document.body.classList.contains('manual-landscape');
  document.body.classList.toggle('manual-landscape',enabled);
  $('phone-landscape').setAttribute('aria-pressed',String(enabled));
  resetStick('move');resetStick('aim');points.clear();dialPointer=null;
 };
 function resetStick(name){const s=sticks[name];s.id=null;s.value=[0,0];const el=$('phone-'+name);el.classList.remove('active');el.querySelector('.stick-thumb').style.transform='translate(0px,0px)';el.setAttribute('aria-valuenow','0');}
 for(const name of ['move','aim']){
  const el=$('phone-'+name),s=sticks[name];
  function move(e){if(e.pointerId!==s.id)return;const r=el.getBoundingClientRect(),radius=r.width*.36,[px,py]=touchPoint(e,el),x=(px-r.width/2)/radius,y=(py-r.height/2)/radius,n=Math.max(1,Math.hypot(x,y));s.value=C.joystick(x,y);el.querySelector('.stick-thumb').style.transform=`translate(${x/n*radius}px,${y/n*radius}px)`;el.setAttribute('aria-valuenow',String(Math.round(s.value[0]*100)));}
  el.onpointerdown=e=>{if(s.id!==null||!connected)return;e.preventDefault();s.id=e.pointerId;el.setPointerCapture(e.pointerId);el.classList.add('active');move(e);};el.onpointermove=move;
  el.onpointerup=el.onpointercancel=el.onlostpointercapture=e=>{if(e.pointerId===s.id)resetStick(name);};
  el.onkeydown=e=>{const v={ArrowLeft:[-1,0],ArrowRight:[1,0],ArrowUp:[0,-1],ArrowDown:[0,1]}[e.key];if(v&&connected){e.preventDefault();s.value=v;}};el.onkeyup=el.onblur=()=>resetStick(name);
 }
 const points=new Map(),pad=$('phone-pad'),list=()=>[...points.values()];
 pad.onpointerdown=e=>{if(!connected)return;pad.setPointerCapture(e.pointerId);points.set(e.pointerId,touchPoint(e,pad).map((v,i)=>v/(i?pad.clientHeight:pad.clientWidth)));};
 pad.onpointermove=e=>{if(!points.has(e.pointerId))return;const before=list();points.set(e.pointerId,touchPoint(e,pad).map((v,i)=>v/(i?pad.clientHeight:pad.clientWidth)));const d=C.gesture(before,list());for(let i=0;i<4;i++)counts[i]+=d[i];};
 pad.onpointerup=pad.onpointercancel=pad.onlostpointercapture=e=>points.delete(e.pointerId);
 let lastFrame=null,lastDisplayed=null,lastFrameAt=0,decoding=false,nextFrame=null,objectURL=null;
 function resetPreview(){
  decoding=false;nextFrame=null;lastFrame=null;lastDisplayed=null;lastFrameAt=0;
  if(objectURL){URL.revokeObjectURL(objectURL);objectURL=null;}
  const img=$('phone-preview');img.onload=null;img.onerror=null;img.hidden=true;$('phone-preview-note').hidden=false;
 }
 function showFrame(m){
  if(decoding){nextFrame=m;return;}
  decoding=true;
  const img=$('phone-preview'),arrived=performance.now();
  const complete=ok=>{
   if(ok&&connected&&settings.preview&&!document.hidden){
    img.hidden=false;$('phone-preview-note').hidden=true;
    const bytes=m.jpeg?.size??Math.floor((m.image.length-23)*.75);diag.displayed(m.captured,bytes);lastDisplayed=m.seq;
    metrics.frames.push({at:performance.now(),decode:performance.now()-arrived,bytes,width:m.width,height:m.height});
    if(metrics.frames.length>600)metrics.frames.shift();
   }else if(!ok){$('phone-preview-note').textContent=tr('预览暂不可用');}
   decoding=false;previewRequest(m.seq);
   const latest=nextFrame;nextFrame=null;if(latest&&connected&&settings.preview&&!document.hidden)showFrame(latest);
  };
  img.onload=()=>{
   const present=img.onload;
   requestAnimationFrame(()=>{if(img.onload===present)complete(true);});
  };img.onerror=()=>complete(false);if(objectURL)URL.revokeObjectURL(objectURL);objectURL=m.jpeg?URL.createObjectURL(m.jpeg):null;img.src=objectURL||m.image;
 }
 let dialPointer=null,dialY=0,dialStart=35;
 function showFocal(value){$('phone-focal-value').textContent=String(Math.round(value));$('phone-focal').setAttribute('aria-valuenow',String(Math.round(value)));$('phone-focal').querySelector('.focal-index').style.top=(36+(value-14)/71*57)+'%';}
 function changeFocal(value){rawFocal=Math.max(14,Math.min(85,value));const snapped=C.snapFocal(rawFocal);focal=snapped.value;showFocal(focal);if(snapped.stop&&snapped.stop!==lastStop){try{navigator.vibrate?.(8);}catch{}}lastStop=snapped.stop;}
 const dial=$('phone-focal');dial.onpointerdown=e=>{if(dialPointer!==null||!connected)return;e.preventDefault();dialPointer=e.pointerId;dialY=touchPoint(e,dial)[1];dialStart=focal??rawFocal;dial.setPointerCapture(e.pointerId);};
 dial.onpointermove=e=>{if(e.pointerId===dialPointer)changeFocal(dialStart+(dialY-touchPoint(e,dial)[1])*.35);};dial.onpointerup=dial.onpointercancel=dial.onlostpointercapture=e=>{if(e.pointerId===dialPointer)dialPointer=null;};
 dial.onkeydown=e=>{if(e.key==='ArrowUp'||e.key==='ArrowDown'){e.preventDefault();changeFocal((focal??rawFocal)+(e.key==='ArrowUp'?1:-1));}};
 function setDrawer(open){drawer=open;$('phone-settings').hidden=!open;$('phone-settings-backdrop').hidden=!open;$('phone-settings-open').setAttribute('aria-expanded',String(open));resetStick('move');resetStick('aim');if(open)$('phone-settings-close').focus();}
 $('phone-settings-open').onclick=()=>setDrawer(true);$('phone-settings-close').onclick=$('phone-settings-backdrop').onclick=()=>setDrawer(false);
 for(const k of ['sensitivity','smoothing','speed'])$('phone-'+k).oninput=e=>{settings[k]=+e.target.value;save();};
 $('phone-lock').onchange=e=>{settings.locked=e.target.checked;save();syncSettings();if(!settings.locked&&!orientationReady)$('phone-permission-card').hidden=false;};
 $('phone-grid-toggle').onchange=e=>{settings.grid=e.target.checked;save();syncSettings();};
 $('phone-preview-toggle').onchange=e=>{settings.preview=e.target.checked;resetPreview();save();syncSettings();previewRequest();};
 async function allowOrientation(){try{
  if(!isSecureContext)throw Error('请使用 HTTPS 并信任证书');
  if(!window.DeviceOrientationEvent)throw Error('此设备没有方向传感器，可锁定方向后使用手势');
  if(typeof DeviceOrientationEvent.requestPermission==='function'&&await DeviceOrientationEvent.requestPermission()!=='granted')throw Error('未授权动作与方向，请在 Safari 设置中允许');
  if(!sensorListening){window.addEventListener('deviceorientation',e=>{try{q=C.orientation(e.alpha,e.beta,e.gamma,rotated()?90:(screen.orientation?.angle??window.orientation??0));if(!orientationReady)message('');orientationReady=true;sampleTime=e.timeStamp>1e12?e.timeStamp:performance.timeOrigin+(e.timeStamp||performance.now());}catch{if(!orientationReady)message('此设备没有方向传感器，可锁定方向后使用手势');}});sensorListening=true;}
  settings.locked=false;save();syncSettings();$('phone-permission-card').hidden=true;
 }catch(e){$('phone-permission-error').textContent=tr(e.message);$('phone-permission-card').hidden=false;}}
 $('phone-permission').onclick=allowOrientation;$('phone-permission').disabled=false;
 $('phone-gesture-only').onclick=()=>{settings.locked=true;save();syncSettings();$('phone-permission-card').hidden=true;};
 $('phone-gyro').onclick=()=>{if(settings.locked){if(!sensorListening){allowOrientation();return;}settings.locked=false;}else settings.locked=true;save();syncSettings();};
 function received(m){
  if(diag.receive(m,transport))return;
  if(m.type==='link'){previewRequest();return;}
  if(m.type==='relay_origin' && /^https:\/\/[a-z0-9.-]+\.(?:lhr\.life|lhr\.rocks|localhost\.run)$/.test(m.origin)){
   session.relayOrigin=m.origin;
   try{sessionStorage.setItem('pooh-phone',JSON.stringify(session));}catch{}
   return;
  }
  if(m.type==='pong'&&Number.isFinite(m.rtt)){metrics.rtt=diag.data().rtt??m.rtt;$('phone-latency').textContent='RTT '+Math.round(metrics.rtt)+' ms';}
  if(m.type==='ack'&&m.ref===pending){pending=null;setRecording(m.recording);message(m.message||'');}
  if(m.type==='frame'||m.type==='telemetry'){
   metadata=m;metaAt=performance.now();setRecording(m.recording);document.documentElement.style.setProperty('--aspect',String(m.aspect));
   $('phone-camera').textContent=tr(m.camera||'自由视图');$('phone-shot').textContent=m.shot?tr('镜头')+' / '+m.shot:'POOH / VCAM';
   if(focal===null&&dialPointer===null){rawFocal=Math.max(14,Math.min(85,m.focal));showFocal(m.focal);}
  }
  if(m.type==='frame'){
   diag.received();lastFrame=m.seq;lastFrameAt=performance.now();
   if(!settings.preview||document.hidden){previewRequest(m.seq);return;}
   if(!m.jpeg&&(typeof m.image!=='string'||m.image.length>81943||!m.image.startsWith('data:image/jpeg;base64,'))){previewRequest(m.seq);return;}
   showFrame(m);
  }
 }
 document.querySelectorAll('[data-action]').forEach(b=>b.onclick=()=>{if(!connected||pending!==null)return;const ref=pending=transport.send({type:'command',action:b.dataset.action,smoothing:settings.smoothing});controls();setTimeout(()=>{if(pending===ref&&ref!==null){pending=null;message('未收到电脑确认，请检查连接');controls();}},5000);});
 $('phone-disconnect').onclick=async()=>{if(!session)return;try{if(session.relayOrigin&&session.relayOrigin!==location.origin){transport?.send({type:'bye'});}else await fetch('/api/phone/disconnect',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(session)});}finally{transport?.close();try{sessionStorage.removeItem('pooh-phone');}catch{}connected=false;status('已断开');document.body.classList.remove('connected');setRecording(false);setDrawer(false);}};
 async function pair(){try{
  const h=new URLSearchParams(location.hash.slice(1)),token=h.get('token'),project=h.get('project');
  if(token){const r=await fetch('/api/phone/exchange',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({project,token,name:/iPhone|iPad/.test(navigator.userAgent)?'iPhone / iPad':'Android / Browser'})});if(!r.ok)throw Error('配对已失效，请重新扫码');session=await r.json();history.replaceState(null,'',location.pathname);try{sessionStorage.setItem('pooh-phone',JSON.stringify(session));}catch{}}
  else{try{session=JSON.parse(sessionStorage.getItem('pooh-phone')||'null');}catch{}}
  if(!session)throw Error('请扫描电脑上的配对二维码');$('phone-pair-code').textContent=tr('配对码')+' '+session.code;
  transport=new PoohPhoneTransport(session,received,(ok,ended)=>{connected=ok;document.body.classList.toggle('connected',ok);status(ok?'已连接':'已断开');if(!ok){resetPreview();syncSettings();if(ended)$('phone-preview-note').textContent=tr('连接已结束，请扫描电脑上的新二维码');pending=null;setRecording(false);resetStick('move');resetStick('aim');}else{syncSettings();previewRequest();}if(ended){try{sessionStorage.removeItem('pooh-phone');}catch{}message('请扫描电脑上的配对二维码');}controls();},true);
 }catch(e){status(e.message);$('phone-preview-note').textContent=tr(e.message);$('phone-pair-code').textContent=tr(e.message);controls();}}
 function tick(now){const dt=(now-last)/1000;last=now;if(connected&&!drawer&&!document.hidden)counts=C.integrate(counts,sticks.move.value,sticks.aim.value,dt,settings.speed,settings.locked);
  const t=Math.min(60,metadata.t+(recording?(now-metaAt)/1000:0));$('phone-time').textContent=C.timecode(t);$('phone-duration').textContent=C.timecode(Math.max(metadata.duration,recording?t:0));requestAnimationFrame(tick);
 }
 setInterval(()=>{if(connected)transport.send({type:'pose',q,sampleTime,gesture:counts,sensitivity:settings.sensitivity,locked:!orientationReady||settings.locked,lens:'dolly',...(focal===null?{}:{focal})});},1000/30);
 // A busy socket may drop the first subscription. A fresh subscription also
 // releases the desktop's in-flight window if it stalled before an acknowledgement.
 setInterval(()=>{
  if(!connected||document.hidden)return;
  if(!settings.preview){previewRequest();return;}
  const stalled=lastFrame===null||performance.now()-lastFrameAt>2000;
  if(stalled||lastDisplayed!==null)previewRequest(stalled?undefined:lastDisplayed);
 },1000);
 for(const event of ['gesturestart','gesturechange','gestureend','dblclick','contextmenu'])document.addEventListener(event,e=>e.preventDefault(),{passive:false});
 document.addEventListener('visibilitychange',()=>{resetStick('move');resetStick('aim');points.clear();previewRequest();});document.addEventListener('keydown',e=>{if(e.key==='Escape')setDrawer(false);});
 window.poohPhoneUI={diagnostics:()=>diag.data(),info:()=>({poseHz:30,connected,recording,drawer,settings:{...settings},counts:counts.slice(),focal,metrics:{rtt:metrics.rtt,frames:metrics.frames.slice()}})};
 syncSettings();controls();requestAnimationFrame(tick);pair();
})();
