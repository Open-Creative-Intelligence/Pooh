/* Invoked by scripts/platform_run.py --phone. Only a fresh fixture project. */
const fs=require('node:fs'),path=require('node:path'),assert=require('node:assert/strict'),{spawn,spawnSync}=require('node:child_process');
const {chromium}=require(process.env.POOH_PLAYWRIGHT||'playwright');
const automatic=process.env.POOH_PHONE_ACCEPTANCE_MODE==='automatic';
const [base,pid,out]=process.argv.slice(2),sleep=ms=>new Promise(r=>setTimeout(r,ms));
(async()=>{
 let bridge,browser,phonePage,desktopPage,phoneFramePackets=0;const errors=[];
 try{
  // HTTPS and the raw WebSocket bridge are part of this smoke, even in simulation.
  const bridgePort=19443;
  if(!automatic){bridge=spawn(process.env.POOH_PYTHON||'python3',[path.join(__dirname,'../scripts/phone_bridge.py'),'--listen','127.0.0.1','--ip','127.0.0.1','--upstream',new URL(base).port,'--port',String(bridgePort),'--cert-dir',path.join(out,'certificates')],{stdio:['ignore','pipe','pipe']});
  await new Promise((resolve,reject)=>{const timer=setTimeout(()=>reject(Error('Bridge startup timeout')),15000);bridge.stdout.on('data',b=>{if(b.toString().includes('Pooh phone bridge:')){clearTimeout(timer);resolve();}});bridge.on('exit',c=>reject(Error('Bridge exit '+c)));});}
  browser=await chromium.launch({headless:true,executablePath:process.env.POOH_CHROMIUM||undefined,args:['--no-sandbox','--disable-dev-shm-usage','--use-gl=angle','--use-angle=swiftshader','--enable-unsafe-swiftshader']});
  const desktop=desktopPage=await browser.newPage({viewport:{width:1440,height:1000}});desktop.setDefaultTimeout(45000);desktop.on('pageerror',e=>errors.push(e.message));
  if(process.env.POOH_PHONE_BENCH){
   await desktop.addInitScript(initial=>{
    window.__blockLocal=initial;
    const Native=WebSocket;
    window.WebSocket=class extends Native{
     constructor(url,...args){if(window.__blockLocal&&String(url).endsWith('/api/phone/local'))throw Error('Loopback unavailable in this test');super(url,...args);}
    };
   },process.env.POOH_PHONE_BENCH==='cluster');
  }
  await desktop.addInitScript(()=>localStorage.setItem('pooh-lang','en'));await desktop.goto(base);await desktop.waitForFunction(()=>window.poohPhone&&window.poohHome);
  await desktop.evaluate(async id=>{document.querySelector('.entry-continue')?.click();renderer.setPixelRatio(.35);await openProject(id);},pid);
  await desktop.waitForFunction(()=>window.workbenchReady&&window.poohStage?.ready());
  // Pair from the ordinary 3D viewport before entering the director.
  await desktop.evaluate(()=>{const old=qrcode;window.qrcode=function(...a){const q=old(...a),add=q.addData;q.addData=x=>{window.__phoneQR=x;return add(x);};return q;};});
  // Automatic connection needs POOH_PHONE_PUBLIC_RELAY=1 on the site and explicit consent.
  if(automatic){await desktop.locator('#phone-view-connect').click();await desktop.waitForFunction(()=>!document.querySelector('#phone-relay-box').hidden);await desktop.evaluate(()=>{document.querySelector('#phone-relay-box').open=true;});await desktop.locator('#phone-relay-consent').check();await desktop.locator('#phone-pair').click();}
  else{
   // LAN is the default flow; the automatic provider is never started.
   await desktop.locator('#phone-pair-dialog').evaluate(e=>e.showModal());
   await desktop.locator('#phone-base').fill('https://127.0.0.1:'+bridgePort);await desktop.locator('#phone-lan-pair').click();
  }
  await desktop.waitForFunction(()=>window.__phoneQR,null,{timeout:180000});const firstUrl=await desktop.evaluate(()=>window.__phoneQR);
  await desktop.locator(automatic?'#phone-pair':'#phone-lan-pair').click();
  await desktop.waitForFunction(old=>window.__phoneQR!==old,firstUrl);
  let url=await desktop.evaluate(()=>window.__phoneQR);
  const decoder=process.env.POOH_QR_DECODER_PYTHON;
  if(decoder){
   const qr=await desktop.locator('#phone-qr').screenshot();
   const script=[
    'import cv2,sys,numpy as np',
    'img=cv2.imdecode(np.frombuffer(sys.stdin.buffer.read(),dtype=np.uint8),0)',
    'detector=cv2.QRCodeDetector()',
    'for scale in (1,2,3):',
    ' padded=cv2.copyMakeBorder(img,24,24,24,24,cv2.BORDER_CONSTANT,value=255)',
    ' text=detector.detectAndDecode(cv2.resize(padded,None,fx=scale,fy=scale,interpolation=cv2.INTER_NEAREST))[0]',
    ' if text: print(text); break',
   ].join('\n');
   const scan=spawnSync(decoder,['-c',script],{input:qr});
   const decoded=scan.stdout.toString().trim();
   assert.ok(scan.status===0&&decoded,'The screen QR image must be readable');
   assert.ok(decoded===url,'The scanned QR must contain the current invitation');
   url=decoded;
  }
  await desktop.screenshot({path:path.join(out,'desktop-pairing.png')});
  const context=await browser.newContext({viewport:{width:844,height:390},deviceScaleFactor:3,isMobile:true,hasTouch:true,ignoreHTTPSErrors:!automatic});
  const phone=phonePage=await context.newPage();phone.setDefaultTimeout(45000);phone.on('pageerror',e=>errors.push(e.message));phone.on('websocket',ws=>ws.on('framereceived',e=>{try{if(Buffer.isBuffer(e.payload)||JSON.parse(String(e.payload)).type==='frame')phoneFramePackets++;}catch{}}));
  const traffic={local:{pose:0,jpeg:0,command:0,ack:0},cluster:{pose:0,jpeg:0,command:0,ack:0}};
  phone.on('websocket',ws=>{
   const counter=traffic[new URL(ws.url()).pathname==='/api/phone/local'?'local':'cluster'];
   ws.on('framesent',e=>{if(typeof e.payload==='string'){const m=JSON.parse(e.payload);if(m.type==='pose'||m.type==='command')counter[m.type]++;}});
   ws.on('framereceived',e=>{if(Buffer.isBuffer(e.payload))counter.jpeg++;else if(JSON.parse(e.payload).type==='ack')counter.ack++;});
  });
  await phone.addInitScript(()=>{const NativeSocket=window.WebSocket;window.WebSocket=class extends NativeSocket{constructor(...args){super(...args);if(new URL(this.url).pathname==='/api/phone/local')window.__phoneLocalSocket=this;else window.__phoneTestSocket=this;}};localStorage.setItem('pooh-lang','en');window.DeviceOrientationEvent.requestPermission=async()=> 'granted';});
  await phone.goto(url,{timeout:60000});await phone.waitForFunction(()=>!document.querySelector('[data-action="start"]').disabled);
  await phone.waitForFunction(()=>poohPhoneUI.info().metrics.frames.length>=3);
  await phone.screenshot({path:path.join(out,'phone-permission.png')});
  await phone.locator('#phone-permission').click();
  // Read the decoded phone JPEG itself, excluding controls and overlays.
  const freeView=await phone.evaluate(()=>{
   const img=document.getElementById('phone-preview'),c=document.createElement('canvas');
   c.width=img.naturalWidth;c.height=img.naturalHeight;
   const ctx=c.getContext('2d');ctx.drawImage(img,0,0);
   const data=ctx.getImageData(0,0,c.width,c.height).data,levels=new Set();
   for(let i=0;i<data.length;i+=4)levels.add(data[i]>>3);
   return {width:c.width,height:c.height,levels:levels.size,jpeg:c.toDataURL('image/jpeg').split(',')[1]};
  });
  assert.ok(freeView.levels>3,'decoded free-view preview contains visible scene detail');
  fs.writeFileSync(path.join(out,'phone-free-view.jpg'),Buffer.from(freeView.jpeg,'base64'));
  if(process.env.POOH_PHONE_BENCH){
   const mode=process.env.POOH_PHONE_BENCH;
   await phone.waitForFunction(mode=>poohPhoneUI.diagnostics().link===mode&&poohPhoneUI.diagnostics().rtt!==null,mode);
   await phone.evaluate(()=>{let n=0;window.__motion=setInterval(()=>dispatchEvent(new DeviceOrientationEvent('deviceorientation',{alpha:5*Math.sin(++n/14),beta:90,gamma:0})),33);});
   await phone.waitForFunction(()=>Number.isFinite(poohPhoneUI.diagnostics().pose95)&&Number.isFinite(poohPhoneUI.diagnostics().frame95));
   const counters=JSON.parse(JSON.stringify(traffic));
   const start=await phone.evaluate(()=>poohPhoneUI.info().metrics.frames.at(-1).at);
   await phone.waitForFunction(start=>poohPhoneUI.info().metrics.frames.at(-1).at-start>=12000,start);
   const frames=await phone.evaluate(start=>poohPhoneUI.info().metrics.frames.filter(f=>f.at>start),start);
   assert.ok(frames.length>=2);
   const metrics=await phone.evaluate(()=>{clearInterval(window.__motion);return poohPhoneUI.diagnostics();});
   assert.equal(metrics.link,mode);
   await desktop.locator('.phone-diagnostics summary').click();
   await desktop.locator('.phone-diagnostics').screenshot({path:path.join(out,'desktop-diagnostics.png')});
   await phone.locator('#phone-settings-open').click();
   await phone.locator('.phone-diagnostics summary').click();
   await phone.locator('.phone-diagnostics').screenshot({path:path.join(out,'phone-diagnostics.png')});
   const passed={};
   for(const route of ['local','cluster']){
    passed[route]={pose:traffic[route].pose-counters[route].pose,jpeg:traffic[route].jpeg-counters[route].jpeg};
    if(route===mode)assert.ok(passed[route].pose>0&&passed[route].jpeg>0);
    else assert.deepEqual(passed[route],{pose:0,jpeg:0});
   }
   // Exercise alternate resolutions over the negotiated binary data path.
   for(const edge of [360,720,480]){
    await phone.locator('#phone-resolution').selectOption(String(edge));
    await phone.waitForFunction(edge=>{const f=poohPhoneUI.info().metrics.frames.at(-1);return f&&Math.max(f.width,f.height)===edge;},edge);
   }
   await phone.locator('#phone-settings-close').click();
   await phone.locator('#phone-record').click();
   await phone.waitForFunction(()=>poohPhoneUI.info().recording);
   await sleep(5000);await phone.locator('#phone-record').click();
   await desktop.waitForFunction(()=>poohStage.drafting()&&poohStage.doc.cameras.at(-1).keys.length>1);
   await phone.waitForFunction(()=>!poohPhoneUI.info().recording&&!document.getElementById('phone-record').disabled);
   assert.ok(traffic[mode].command-counters[mode].command>=2&&traffic[mode].ack-counters[mode].ack>=2);
   await phone.locator('#phone-settings-open').click();
   if(mode==='local'){
    await desktop.evaluate(()=>{window.__blockLocal=true;});
    await phone.evaluate(()=>window.__phoneLocalSocket.close());
    await phone.waitForFunction(()=>poohPhoneUI.diagnostics().link==='cluster');
    const seq=await phone.evaluate(()=>poohPhoneUI.info().metrics.frames.at(-1).at);
    await phone.waitForFunction(seq=>poohPhoneUI.info().metrics.frames.at(-1).at>seq,seq);
   }
   await phone.locator('#phone-disconnect').click();await desktop.waitForFunction(()=>!poohPhone.info().connected);
   assert.deepEqual(errors,[]);
   fs.writeFileSync(path.join(out,'browser-result.json'),JSON.stringify({check:'paired latency diagnostics',mode,metrics,traffic:passed,recordedDraft:true,frames:frames.length,
    previewFps:(frames.length-1)*1000/(frames.at(-1).at-frames[0].at),frameBytes:frames.map(f=>f.bytes),fallback:mode==='local',desktopPixelRatio:.35,phoneDpr:3,renderer:'headless Chromium / SwiftShader',real_phone:false}));
   return;
  }
  if(process.env.POOH_PHONE_PREVIEW_CHECK){
   await phone.screenshot({path:path.join(out,'phone-main.png')});
   await phone.evaluate(()=>window.__phoneTestSocket.close());
   await phone.waitForFunction(()=>!poohPhoneUI.info().connected);
   await phone.waitForFunction(()=>poohPhoneUI.info().connected);
   const before=await phone.evaluate(()=>poohPhoneUI.info().metrics.frames.length);
   await phone.waitForFunction(n=>poohPhoneUI.info().metrics.frames.length>=n+10,before);
   const frames=await phone.evaluate(n=>poohPhoneUI.info().metrics.frames.slice(n),before);
   const preview={frames:frames.length,fps:(frames.length-1)*1000/(frames.at(-1).at-frames[0].at),max_bytes:Math.max(...frames.map(f=>f.bytes))};
   await phone.locator('#phone-settings-open').click();await phone.locator('#phone-disconnect').click();
   await desktop.waitForFunction(()=>!poohPhone.info().connected);
   assert.deepEqual(errors,[]);
   fs.writeFileSync(path.join(out,'browser-result.json'),JSON.stringify({check:'free-view preview and reconnect',decoded_qr:!!decoder,free_view_luminance_levels:freeView.levels,reconnect:true,preview,real_phone:false}));
   return;
  }
  await desktop.evaluate(()=>{poohShotMode.enter();document.getElementById('shot-cam-add').click();poohShotMode.showPicture(poohShotMode.activeCamera(),0,false);});
  const angle=await phone.evaluate(()=>screen.orientation?.angle??window.orientation??0);
  const orient=(a,b=90,g=0)=>phone.evaluate(([alpha,beta,gamma])=>dispatchEvent(new DeviceOrientationEvent('deviceorientation',{alpha,beta,gamma})),[a,b,g]);
  await orient(0);await desktop.waitForFunction(angle=>poohPhone.info().pose&&poohPhone.receivedOrientation?.every((x,i)=>Math.abs(x-PoohPhoneCore.orientation(0,90,0,angle)[i])<1e-8),angle);await phone.screenshot({path:path.join(out,'phone-main.png')});
  await phone.locator('#phone-settings-open').click();await sleep(250);await phone.screenshot({path:path.join(out,'phone-settings.png'),animations:'disabled'});await phone.locator('#phone-settings-close').click();
  const before=await desktop.evaluate(()=>poohPhone.info().pose);
  await orient(30);await desktop.waitForFunction(q=>Math.hypot(...poohPhone.info().pose.quaternion.map((x,i)=>x-q[i]))>.05,before.quaternion);
  // Measure event-to-desktop-applied time using the controller host monotonic clock.
  const latency=[];
  // Warm up the software WebGL renderer before steady-state measurements.
  for(let i=0;i<5;i++){await orient(25+i);await sleep(80);}
  for(let i=0;i<24;i++){await orient(31+i);await desktop.waitForFunction(([a,angle])=>{const expected=PoohPhoneCore.orientation(a,90,0,angle);return poohPhone.receivedOrientation?.every((x,j)=>Math.abs(x-expected[j])<1e-8)&&poohPhone.appliedSeq>=poohPhone.receivedSeq;},[31+i,angle],{polling:5});latency.push(await desktop.evaluate(()=>poohPhone.sampleLatency));}
  const rendered=await desktop.evaluate(()=>({actual:poohShotMode.picture().three.quaternion.toArray(),expected:poohPhone.info().pose.quaternion}));assert.ok(Math.hypot(...rendered.actual.map((x,i)=>x-rendered.expected[i]))<.01);
  const steadyStart=await phone.evaluate(()=>poohPhoneUI.info().metrics.frames.length);await sleep(5000);const stableFrames=await phone.evaluate(n=>poohPhoneUI.info().metrics.frames.slice(n),steadyStart);
  const pos0=await desktop.evaluate(()=>poohPhone.info().pose.position);
  await phone.evaluate(()=>{for(const [id,pointerId] of [['phone-move',10],['phone-aim',11]]){const p=document.getElementById(id),r=p.getBoundingClientRect();p.setPointerCapture=()=>{};p.dispatchEvent(new PointerEvent('pointerdown',{pointerId,pointerType:'touch',clientX:r.left+r.width*.75,clientY:r.top+r.height*.25,bubbles:true}));}});
  await sleep(350);
  await phone.evaluate(()=>{for(const [id,pointerId] of [['phone-move',10],['phone-aim',11]])document.getElementById(id).dispatchEvent(new PointerEvent('pointerup',{pointerId,pointerType:'touch',bubbles:true}));const p=document.getElementById('phone-focal'),r=p.getBoundingClientRect(),y=r.top+r.height/2,start=+p.getAttribute('aria-valuenow');p.setPointerCapture=()=>{};for(const [type,dy] of [['pointerdown',0],['pointermove',(start-50)/.35],['pointerup',(start-50)/.35]])p.dispatchEvent(new PointerEvent(type,{pointerId:12,pointerType:'touch',clientX:r.left+20,clientY:y+dy,bubbles:true}));});
  await desktop.waitForFunction(p=>poohPhone.info().pose&&Math.hypot(...poohPhone.info().pose.position.map((x,i)=>x-p[i]))>.1,pos0);
  await phone.waitForFunction(()=>Math.abs(poohPhoneUI.info().focal-50)<2);
  await desktop.waitForFunction(()=>poohPhone.info().pose.fov<25);
  await desktop.locator('#phone-pair-dialog').evaluate(e=>e.close());
  await orient(0);await desktop.waitForFunction(angle=>poohPhone.receivedOrientation?.every((x,i)=>Math.abs(x-PoohPhoneCore.orientation(0,90,0,angle)[i])<1e-8),angle);
  const frameStart=await phone.evaluate(()=>poohPhoneUI.info().metrics.frames.length);
  // Time both button presses on the phone; WebDriver screenshots on a large scene can take seconds.
  await phone.evaluate(()=>{
   const record=document.getElementById('phone-record'),start=performance.now();record.click();
   const timer=setInterval(()=>{
    const t=(performance.now()-start)/1000;
    dispatchEvent(new DeviceOrientationEvent('deviceorientation',{alpha:t*2,beta:90,gamma:Math.sin(t*2)*2}));
    if(t>=5&&record.dataset.action==='stop'&&!record.disabled){clearInterval(timer);record.click();}
   },50);
  });
  await phone.waitForFunction(()=>poohPhoneUI.info().recording,null,{timeout:15000});
  await phone.screenshot({path:path.join(out,'phone-recording.png')});
  const recordFrames=await phone.evaluate(n=>poohPhoneUI.info().metrics.frames.slice(n),frameStart);await desktop.waitForFunction(()=>poohStage.drafting());
  const times=await desktop.evaluate(()=>{const before=poohStage.doc.cameras.at(-1).keys.map(k=>k.t);document.querySelector('#shot-ar-169').click();return {before,after:poohStage.doc.cameras.at(-1).keys.map(k=>k.t)};});assert.deepEqual(times.after,times.before,'editing aspect must preserve recorded frame times');
  const data=await desktop.evaluate(()=>({project:state.project.id,camera:poohStage.doc.cameras.at(-1),draft:poohDirector.info().draft,time:poohShotMode.info().t}));
  fs.writeFileSync(path.join(out,'recorded-camera.json'),JSON.stringify(data,null,2));
  const length=data.camera.keys.length;
  assert.ok(data.draft&&length>=145&&length<=210,`Expected a five-second draft, got ${length} keys`);
  assert.ok(data.camera.keys.at(-1).t>=4.9);
  await phone.locator('#phone-review').click();await desktop.waitForFunction(()=>poohShotMode.info().playing);
  const playback=await desktop.evaluate(()=>{const c=poohStage.doc.cameras.at(-1),a=poohShotMode.poseOf(c.id,c.keys[0].t),b=poohShotMode.poseOf(c.id,c.keys.at(-1).t);poohShotMode.showPicture(c.id,c.keys[0].t,false);poohShotMode.play();return {first:a,last:b};});
  assert.ok(Math.hypot(...playback.first.quaternion.map((x,i)=>x-playback.last.quaternion[i]))>.05);
  await sleep(500);await desktop.screenshot({path:path.join(out,'desktop-draft.png')});await phone.screenshot({path:path.join(out,'phone-controls.png')});
  const previewMetrics=await phone.evaluate(()=>poohPhoneUI.info().metrics.frames);const steady=previewMetrics.slice(3),previewResult={steady_fps:(stableFrames.length-1)*1000/(stableFrames.at(-1).at-stableFrames[0].at),recording_fps:(recordFrames.length-1)*1000/(recordFrames.at(-1).at-recordFrames[0].at),samples:steady,desktop:await desktop.evaluate(()=>poohPhone.previewStats),frames:steady.length,fps:(steady.length-1)*1000/(steady.at(-1).at-steady[0].at),bytes:steady.map(f=>f.bytes),max_bytes:Math.max(...steady.map(f=>f.bytes)),dimensions:[steady.at(-1).width,steady.at(-1).height]};assert.ok(steady.length>10&&previewResult.max_bytes<=60*1024);
  await phone.setViewportSize({width:390,height:844});await sleep(200);await phone.screenshot({path:path.join(out,'phone-portrait.png')});
  const bounds=await phone.evaluate(()=>['phone-move','phone-aim','phone-record','phone-focal'].map(id=>{const r=document.getElementById(id).getBoundingClientRect();return r.left>=0&&r.right<=innerWidth&&r.top>=0&&r.bottom<=innerHeight;}));assert.ok(bounds.every(Boolean),'Portrait controls stay inside viewport');
  await phone.locator('#phone-landscape').click();
  await phone.waitForFunction(()=>document.getElementById('phone-view').clientWidth>document.getElementById('phone-view').clientHeight);
  await phone.screenshot({path:path.join(out,'phone-manual-landscape.png')});
  const stick=phone.locator('#phone-move'),rect=await stick.boundingBox();
  const moveBefore=await phone.evaluate(()=>poohPhoneUI.info().counts.slice());
  await phone.mouse.move(rect.x+rect.width/2,rect.y+rect.height/2);await phone.mouse.down();
  await phone.mouse.move(rect.x+rect.width/2,rect.y+rect.height*.85);await sleep(300);await phone.mouse.up();
  const moveAfter=await phone.evaluate(()=>poohPhoneUI.info().counts);
  assert.ok(Math.abs(moveAfter[0]-moveBefore[0])>.01,'Rotated joystick moves camera laterally');
  await phone.locator('#phone-landscape').click();
  await phone.evaluate(()=>window.__phoneTestSocket.close());
  await phone.waitForFunction(()=>!poohPhoneUI.info().connected);
  await phone.waitForFunction(()=>poohPhoneUI.info().connected);
  const countAfterReconnect=await phone.evaluate(()=>poohPhoneUI.info().metrics.frames.length);
  await phone.waitForFunction(n=>poohPhoneUI.info().metrics.frames.length>n+2,countAfterReconnect);
  let soakMs=0;
  if(process.env.POOH_PHONE_SOAK){
   const first=await phone.evaluate(()=>poohPhoneUI.info().metrics.frames.at(-1).at);
   await phone.waitForFunction(first=>poohPhoneUI.info().connected&&poohPhoneUI.info().metrics.frames.at(-1).at-first>=65000,first,{timeout:90000});
   soakMs=await phone.evaluate(first=>poohPhoneUI.info().metrics.frames.at(-1).at-first,first);
   await phone.evaluate(()=>window.__phoneTestSocket.close());
   await phone.waitForFunction(()=>!poohPhoneUI.info().connected);
   await phone.waitForFunction(()=>poohPhoneUI.info().connected);

  }
  await phone.setViewportSize({width:844,height:390});await phone.locator('#phone-settings-open').click();await phone.locator('#phone-preview-toggle').uncheck();await desktop.waitForFunction(()=>!poohPhone.info().previewEnabled);
  const paused=await desktop.evaluate(()=>poohPhone.previewStats.sent.at(-1));
  await sleep(1200);
  assert.equal(await desktop.evaluate(()=>poohPhone.previewStats.sent.at(-1)),paused,'No new frames after the desktop receives preview-off');
  assert.ok(await phone.locator('#phone-preview').isHidden());await phone.locator('#phone-preview-toggle').check();await phone.waitForFunction(()=>!document.querySelector('#phone-preview').hidden);
  const activeOrigin=await phone.evaluate(()=>new URL(window.__phoneTestSocket.url).origin.replace(/^ws/,'http'));
  await phone.locator('#phone-disconnect').click();await desktop.waitForFunction(()=>!poohPhone.info().connected);
  assert.equal((await context.request.get(activeOrigin+'/api/bootstrap')).status(),403);
  assert.equal((await context.request.get(activeOrigin+'/api/projects/'+pid)).status(),403);
  assert.deepEqual(errors,[]);
  const sorted=latency.slice().sort((a,b)=>a-b),result={decoded_qr:!!decoder,free_view_luminance_levels:freeView.levels,soak_ms:soakMs,manual_landscape:true,reconnect:true,relay_origin_changed:activeOrigin!==new URL(url).origin,connection:automatic?'trusted-https-localhost-run':'local-tls-bridge',certificate_validation:automatic,preview:previewResult,frames:data.camera.keys.length,duration:data.camera.keys.at(-1).t-data.camera.keys[0].t,draft:true,playback,latency_ms:{samples:latency,median:sorted[Math.floor(sorted.length/2)],p95:sorted[Math.ceil(sorted.length*.95)-1],max:sorted.at(-1),method:(automatic?'Public localhost.run HTTPS/WebSocket tunnel; ':'Local TLS bridge; ')+'steady-state (five warm-up poses), simulated DeviceOrientation dispatch to the first application of that sensor sample on a desktop render (smoothing continues), using same-host browser clocks; not physical Wi-Fi'},screenshots:['desktop-pairing.png','desktop-draft.png','phone-main.png','phone-recording.png','phone-settings.png','phone-permission.png'],real_phone:false,ios_permission:automatic?'simulated; real Safari permission prompt requires device testing':'simulated; real Safari prompt and CA trust require device testing',errors};
  fs.writeFileSync(path.join(out,'browser-result.json'),JSON.stringify(result,null,2));console.log(JSON.stringify({frames:result.frames,duration:result.duration,latency:result.latency_ms}));
 }catch(e){
  if(phonePage){await phonePage.screenshot({path:path.join(out,'phone-failure.png'),timeout:5000}).catch(()=>{});fs.writeFileSync(path.join(out,'phone-failure-state.json'),JSON.stringify(await phonePage.evaluate(()=>({status:document.querySelector('#phone-status')?.textContent,message:document.querySelector('#phone-message')?.textContent,permission:document.querySelector('#phone-permission-card')?.hidden,screen:screen.orientation?.angle,ui:window.poohPhoneUI?.info()})).catch(()=>({}))));}
  throw e;
 }finally{await browser?.close();bridge?.kill();}
})().catch(e=>{fs.writeFileSync(path.join(out,'browser-error.txt'),e.stack);console.error(e);process.exitCode=1;});
