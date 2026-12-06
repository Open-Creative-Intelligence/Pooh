const assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm'),path=require('node:path');
const els=new Map(),intervals=[],frames=[];let uuid=0,now=0,live,lastDraft=null,playhead=2;
function element(){return {getContext:()=>({drawImage(){}}),toDataURL:()=>'data:image/jpeg;base64,/9j/2Q==',style:{},textContent:'',value:'',append(){},replaceChildren(){},showModal(){},classList:{toggle(){}},parentElement:{append(){}},setAttribute(){}};}
const get=id=>{if(!els.has(id))els.set(id,element());return els.get(id);};
const vec={fromArray(v){this.value=v;},toArray(){return [0,0,10];}};
const stage={doc:null,ready:()=>true,drafting:()=>!!lastDraft};
const ctx={console,Blob,atob,Uint8Array,navigator:{userAgent:"test"},performance:{now:()=>now},setInterval:fn=>intervals.push(fn),setTimeout(){},requestAnimationFrame:fn=>frames.push(fn),URL,URLSearchParams,crypto:{randomUUID:()=> 'unit-test-'+(++uuid)},localStorage:{getItem(){return '';},setItem(){}},
 document:{getElementById:get,createElement:element,body:{append(){}},querySelector:()=>element()},state:{project:{id:'test'}},
 camera:{position:vec,quaternion:{fromArray(v){this.value=v;},toArray(){return [0,0,0,1];}},fov:45,updateMatrixWorld(){},updateProjectionMatrix(){}},requestDraw(){},
 poohShotMode:{active:()=>false,activeCamera:()=>null,info:()=>({t:playhead}),renderPose:()=>null,outputAspect:()=>16/9,enter(){},pause(){},seek:t=>playhead=t,say(){}},poohStage:stage,
 poohDirector:{info:()=>({busy:false}),phoneDraft(doc,id){lastDraft=doc;stage.doc=doc;}},
 api:async()=>({project:'test',token:'test-token'}),fetch:async()=>({ok:true}),
 PoohPhoneTransport:class{constructor(s,receive,status){this.receive=receive;this.status=status;live=this;}send(m){this.sent=m;}close(){}},
};ctx.window=ctx;vm.createContext(ctx);
for(const file of ['phone-core.js','previs-stage-core.js','phone-desktop.js']){if(file==='phone-desktop.js')stage.doc=ctx.PoohPrevisStage.empty();vm.runInContext(fs.readFileSync(path.join(__dirname,'../src/spatial_harness/app/web',file),'utf8'),ctx);}
(async()=>{
 await intervals.at(-1)();live.status(true,false,'Unit phone');assert.equal(get('phone-desktop-status').textContent,'已连接 · Unit phone');
 const m={type:'pose',q:[0,0,0,1],gesture:[0,0,0,0],sensitivity:1,lens:'dolly',locked:false,seq:1};live.receive(m);live.receive({...m,seq:2,gesture:[.3,0,0,0]});
 now=100;frames.shift()(now);ctx.poohPhone.applyCamera();assert.ok(vec.value[0]<-.8,'real camera moves after a simulated sync message');
 live.receive({type:'command',execute:true,action:'start',smoothing:.4,seq:3});assert.equal(live.sent.recording,true);
 now=5100;frames.shift()(now);live.receive({type:'command',execute:true,action:'stop',smoothing:.4,seq:4});
 assert.equal(lastDraft.cameras.length,1);assert.ok(lastDraft.cameras[0].keys.length>=150);assert.equal(lastDraft.cameras[0].keys[0].t,2);ctx.PoohPrevisStage.validate(lastDraft);
 live.status(false,false,'Unit phone');assert.equal(get('phone-desktop-status').textContent,'手机已离线，等待重连');assert.equal(ctx.poohPhone.info().connected,false);
 lastDraft=null;live.status(true,false,'Unit phone');live.receive({...m,seq:5});live.receive({type:'command',execute:true,action:'snapshot',smoothing:0,seq:6});assert.equal(lastDraft.cameras.at(-1).keys.length,1);ctx.PoohPrevisStage.validate(lastDraft);
 // Slow scene: each draw is overdue for both telemetry and a JPEG. The socket
 // buffers its first send until the next tick, just as a real WebSocket does.
 ctx.renderer={domElement:{width:480,height:270,getBoundingClientRect:()=>({left:0,top:0,width:480,height:270})}};
 live.receive({type:'preview',enabled:true});
 let wire=[];
 live.send=m=>{if(wire.length&&m.type==='frame')return null;wire.push(m.type);return 1;};
 now+=600;ctx.poohPhone.didDraw();frames.shift()(now);await new Promise(setImmediate);assert.deepEqual(wire,['frame'],'telemetry cannot starve the JPEG');
 live.receive({type:'preview',enabled:false});
 wire=[];now+=600;frames.shift()(now);assert.deepEqual(wire,['telemetry']);
 await ctx.poohPhone.disconnect();
 let calls=[],encoded;ctx.qrcode=()=>({addData:u=>encoded=u,make(){},getModuleCount:()=>49,createSvgTag:()=>'<svg></svg>'});
 ctx.api=async(url,opts)=>{calls.push([url,opts]);return url==='/api/phone/relay'?{state:'ready',url:'https://unit-test.app.lhr.life'}:{project:'test',token:'new-token',pair:'single-use',code:'123456',origin:'https://unit-test.app.lhr.life'};};
 await get('phone-pair').onclick();assert.equal(calls.length,0,'Public relay needs explicit consent');
 assert.ok(get('phone-pair-error').textContent.includes('localhost.run'));
 get('phone-relay-consent').checked=true;
 await get('phone-pair').onclick();
 assert.equal(new URL(encoded).origin,'https://unit-test.app.lhr.life');
 assert.equal(new URLSearchParams(new URL(encoded).hash.slice(1)).get('token'),'single-use');
 assert.deepEqual(calls.map(c=>c[0]),['/api/phone/relay','/api/projects/test/phone']);
 assert.equal(JSON.parse(calls[1][1].body).relay,true);
 assert.equal(get('phone-desktop-status').textContent,'等待手机扫码');
 await get('phone-pair').onclick();
 assert.equal(JSON.parse(calls.at(-1)[1].body).renew,'new-token');
 live.status(false,false,'Unit phone');
 assert.equal(get('phone-desktop-status').textContent,'手机已配对，正在连接取景');
 const called=calls.length;await get('phone-pair').onclick();assert.equal(calls.length,called);
 await ctx.poohPhone.disconnect();calls=[];
 ctx.api=async(url)=>{calls.push(url);return {state:'failed'};};
 await get('phone-pair').onclick();assert.equal(calls.length,1,'No pair token before trusted HTTPS is ready');
 assert.ok(get('phone-pair-error').textContent.includes('安全连接暂时不可用'));
 let ready;calls=[];
 ctx.api=url=>{calls.push(url);return new Promise(r=>ready=r);};
 const pending=get('phone-pair').onclick();ctx.state.project.id='switched';
 ready({state:'ready',url:'https://unit-test.app.lhr.life'});await pending;
 assert.equal(calls.length,1,'Changing project cancels in-flight pairing');
 console.log('Phone desktop: pose, draft, automatic HTTPS, failure and project-switch cancellation passed');
})().catch(e=>{console.error(e);process.exitCode=1;});
