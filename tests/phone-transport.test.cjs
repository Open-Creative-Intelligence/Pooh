const assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm'),path=require('node:path');
const sockets=[],timers=[],states=[],messages=[];
class WS{constructor(url){this.url=url;this.readyState=1;this.bufferedAmount=0;this.sent=[];sockets.push(this);}send(x){this.sent.push(JSON.parse(x));}close(){this.onclose?.({code:1000});}}
const ctx={WebSocket:WS,location:{origin:'https://192.168.0.2:8443'},Date,setInterval(){return 1;},clearInterval(){},setTimeout:fn=>timers.push(fn),clearTimeout(){}};vm.createContext(ctx);
vm.runInContext(fs.readFileSync(path.join(__dirname,'../src/spatial_harness/app/web/phone-transport.js'),'utf8'),ctx);
const t=new ctx.PoohPhoneTransport({project:'p',token:'cap'},m=>messages.push(m),(...s)=>states.push(s)),a=sockets[0];a.onopen();
assert.equal(a.url,'wss://192.168.0.2:8443/api/phone/ws');assert.equal(a.sent[0].token,'cap');assert.equal(a.sent[0].type,'hello');
a.onmessage({data:JSON.stringify({v:1,project:'other',token:'cap',type:'status',connected:true})});assert.equal(states.length,0);
a.onmessage({data:JSON.stringify({v:1,project:'p',token:'cap',type:'status',connected:true,name:'Phone'})});assert.equal(states[0][0],true);
a.onclose({code:1006});assert.equal(states.at(-1)[0],false);timers.shift()();sockets[1].onopen();assert.ok(sockets[1].sent[0].seq>a.sent[0].seq);
const n=states.length;t.close();assert.equal(states.length,n,'closing an old transport must not clear the new connection state');
const u=new ctx.PoohPhoneTransport({project:'p',token:'cap'},()=>{},(...s)=>states.push(s));sockets.at(-1).onclose({code:4403});assert.equal(u.closed,true);assert.equal(states.at(-1)[1],true);
console.log('Phone transport: capability filtering, disconnect, reconnect and terminal expiry passed');
const received=[],v=new ctx.PoohPhoneTransport({project:'p',token:'cap'},m=>received.push(m),()=>{}),ws=sockets.at(-1);ws.onopen();
for(const project of ['other','p'])ws.onmessage({data:JSON.stringify({v:1,project,token:'cap',type:'frame',image:'jpeg'})});assert.equal(received.length,1,'Reject frames from another project');
ws.bufferedAmount=1;assert.equal(v.send({type:'frame'}),null,'Preview frames never join an existing send backlog');
console.log('Phone preview: project filtering and frame backpressure passed');

// An unavailable loopback hub must leave the paired cluster connection usable.
ctx.location.origin='http://127.0.0.1:18767';ctx.crypto=require('node:crypto').webcrypto;
const fallback=new ctx.PoohPhoneTransport({project:'z',token:'desktop-only'},()=>{},()=>{});
const cluster=sockets.at(-1);cluster.onopen();
const deliver=m=>cluster.onmessage({data:JSON.stringify({v:1,project:'z',token:'desktop-only',...m})});
deliver({type:'status',connected:true,localAllowed:true,primary:true});
deliver({type:'bridge_offer',secret:'a'.repeat(64)});
const local=sockets.at(-1);assert.equal(local.url,'ws://127.0.0.1:8444/api/phone/local');
local.onopen();assert.equal(local.sent[0].type,'localProbe');assert.ok(!local.sent[0].token);
local.onerror();fallback.send({type:'clock',a:5});
assert.equal(cluster.sent.at(-1).type,'clock');assert.ok(fallback.online&&!fallback.direct);
