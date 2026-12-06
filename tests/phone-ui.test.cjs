const assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm'),path=require('node:path');
const elements=new Map(),raf=[],intervals=new Map(),listeners={};let now=0,live,serial=0;
function element(){const classes=new Set();return {append(){},hidden:false,disabled:false,value:'',checked:false,textContent:'',dataset:{},style:{setProperty(){}},classList:{toggle(k,v){v?classes.add(k):classes.delete(k);},add:k=>classes.add(k),remove:k=>classes.delete(k),contains:k=>classes.has(k)},setAttribute(k,v){this[k]=v;},getBoundingClientRect:()=>({left:0,top:0,width:100,height:100}),querySelector(){return this.child||(this.child=element());},setPointerCapture(){},focus(){}};}
const get=id=>{if(!elements.has(id))elements.set(id,element());return elements.get(id);};
const actions=['phone-record','snapshot','recenter','phone-review'].map((id,i)=>{const e=get(id);e.dataset.action=['start','snapshot','recenter','review'][i];return e;});
const ctx={console,URLSearchParams,performance:{now:()=>now,timeOrigin:100000},requestAnimationFrame:f=>raf.push(f),setInterval(fn,ms){intervals.set(ms,fn);},setTimeout(){},isSecureContext:true,screen:{orientation:{angle:0}},navigator:{userAgent:'test'},history:{replaceState(){}},location:{hash:'#project=p&token=pair',pathname:'/phone'},
 localStorage:{getItem(){throw Error('Unavailable');},setItem(){throw Error('Unavailable');}},sessionStorage:{getItem(){throw Error('Unavailable');},setItem(){throw Error('Unavailable');},removeItem(){}},
 document:{createElement:element,hidden:false,body:element(),documentElement:element(),getElementById:get,querySelectorAll:()=>actions,addEventListener:(k,f)=>listeners[k]=f},addEventListener:(k,f)=>listeners[k]=f,
 fetch:async()=>({ok:true,json:async()=>({project:'p',token:'cap',code:'123456'})}),
 DeviceOrientationEvent:{requestPermission:async()=> 'granted'},
 PoohPhoneTransport:class{constructor(s,receive,status){this.receive=receive;this.status=status;live=this;}send(m){this.sent=m;return ++serial;}close(){}}
};ctx.window=ctx;vm.createContext(ctx);for(const file of ['phone-core.js','phone.js'])vm.runInContext(fs.readFileSync(path.join(__dirname,'../src/spatial_harness/app/web',file),'utf8'),ctx);
(async()=>{
 await new Promise(r=>setImmediate(r));live.status(true,false);assert.equal(ctx.poohPhoneUI.info().connected,true);
 // Lose the initial preview request; the phone must retry before receiving frame one.
 live.sent=null;intervals.get(1000)();assert.equal(live.sent?.type,'preview');assert.equal(live.sent.enabled,true);
 const img=get('phone-preview');
 const frame=n=>({type:'frame',seq:n,image:'data:image/jpeg;base64,'+n,aspect:1,focal:35,t:0,duration:1});
 live.receive(frame(1));live.receive(frame(2));live.receive(frame(3));
 assert.equal(img.src,frame(1).image,'A new packet cannot interrupt a slow first decode');
 img.onload();raf.pop()(now);assert.equal(img.src,frame(3).image,'Only the newest waiting frame is decoded');img.onload();raf.pop()(now);
 assert.equal(ctx.poohPhoneUI.info().metrics.frames.length,2);
 const event=(id,x,y)=>({pointerId:id,clientX:x,clientY:y,preventDefault(){}});
 get('phone-move').onpointerdown(event(1,86,14));get('phone-aim').onpointerdown(event(2,86,14));now=50;raf.shift()(now);
 let c=ctx.poohPhoneUI.info().counts;assert.ok(c[0]<0&&c[1]>0&&c[2]>0&&c[4]<0,'Both sticks integrate simultaneously');
 get('phone-move').onpointerup(event(1,86,14));const old=c.slice();now=100;raf.shift()(now);c=ctx.poohPhoneUI.info().counts;assert.equal(c[0],old[0]);assert.ok(c[4]<old[4],'Releasing left does not cancel right');
 get('phone-settings-open').onclick();assert.equal(ctx.poohPhoneUI.info().drawer,true);get('phone-settings-close').onclick();assert.equal(ctx.poohPhoneUI.info().drawer,false);
 get('phone-sensitivity').oninput({target:{value:'1.5'}});assert.equal(ctx.poohPhoneUI.info().settings.sensitivity,1.5,'Blocked localStorage never breaks controls');
 get('phone-record').onclick();assert.equal(live.sent.action,'start');live.receive({type:'ack',ref:serial,recording:true});assert.equal(ctx.poohPhoneUI.info().recording,true);assert.equal(get('phone-record').dataset.action,'stop');assert.equal(ctx.document.body.classList.contains('recording'),true);
 get('phone-record').onclick();live.receive({type:'ack',ref:serial,recording:false});assert.equal(get('phone-record').dataset.action,'start');
 get('phone-preview-toggle').onchange({target:{checked:false}});assert.equal(live.sent.type,'preview');assert.equal(live.sent.enabled,false);
 await get('phone-permission').onclick();assert.equal(get('phone-permission-card').hidden,true);
 console.log('Phone pro UI: simultaneous pointers, release, drawer, record states and unavailable storage passed');
})().catch(e=>{console.error(e);process.exitCode=1;});
