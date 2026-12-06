/* Cluster control socket remains authoritative for pairing, primary desktop and revocation. */
(function(root){
 const hex=b=>Array.from(b,n=>n.toString(16).padStart(2,'0')).join('');
 const random=n=>hex(crypto.getRandomValues(new Uint8Array(n)));
 async function proof(token,message){
  const e=new TextEncoder(),key=await crypto.subtle.importKey('raw',e.encode(token),{name:'HMAC',hash:'SHA-256'},false,['sign']);
  return hex(new Uint8Array(await crypto.subtle.sign('HMAC',key,e.encode(message))));
 }
 function unpack(buffer){
  if(buffer.byteLength<7||buffer.byteLength>61440+2050)return null;
  const n=new DataView(buffer).getUint16(0),raw=new Uint8Array(buffer,2+Math.min(n,buffer.byteLength-2));
  if(!n||n>2048||raw.length<4||raw.length>61440||raw[0]!==255||raw[1]!==216||raw.at(-2)!==255||raw.at(-1)!==217)return null;
  const m=JSON.parse(new TextDecoder('utf-8',{fatal:true}).decode(new Uint8Array(buffer,2,n)));
  if(m.type!=='frame'||!Number.isSafeInteger(m.seq)||m.seq<0||(!Number.isFinite(m.captured)||m.captured<0)||!Number.isFinite(m.aspect)||m.aspect<.1||m.aspect>10||
    ![m.width,m.height].every(x=>Number.isInteger(x)&&x>0&&x<=720)||![m.t,m.duration].every(v=>Number.isFinite(v)&&v>=0&&v<=60)||!Number.isFinite(m.focal)||m.focal<8||m.focal>400||typeof m.camera!=='string'||m.camera.length>80||typeof m.shot!=='string'||m.shot.length>80||typeof m.recording!=='boolean')return null;
  return {...m,jpeg:new Blob([raw],{type:'image/jpeg'})};
 }
 class PhoneTransport{
  constructor(session,onmessage,onstate,verifyPhone=false){Object.assign(this,{session,onmessage,onstate,verifyPhone,seq:0,closed:false,direct:false,online:false,pings:new Map()});this.connect();}
  wire(ws,m){
   if(ws?.readyState!==1||ws.bufferedAmount>(m.type==='frame'?0:16384))return null;
   const seq=++this.seq,{jpeg,...body}=m,packet={...body,v:1,project:this.session.project,token:this.session.token,seq};
   if(jpeg){
    const h=new TextEncoder().encode(JSON.stringify(packet));
    if(h.length>2048||jpeg.type!=='image/jpeg'||jpeg.size>61440)return null;
    ws.send(new Blob([new Uint8Array([h.length>>8,h.length&255]),h,jpeg]));
   }else ws.send(JSON.stringify(packet));
   return seq;
  }
  send(m){
   if(this.verifyPhone&&!this.proved)return null;
   return this.wire(this.direct&&m.type!=='bye'?this.local:this.ws,m);
  }
  switchLink(direct){if(this.direct===direct)return;this.direct=direct;this.onmessage({type:'link'});}
  dropLocal(){const ws=this.local;this.local=null;this.switchLink(false);ws?.close();}
  localConnect(secret){
   if(this.local||!this.online||!this.allowed||this.closed)return;
   const phone=this.verifyPhone;
   if(!phone&&(!secret||!/^http:\/\/(127\.0\.0\.1|localhost):\d+$/.test(location.origin)))return;
   const address=phone?location.origin.replace(/^https:/,'wss:'):'ws://127.0.0.1:8444';
   if(phone&&!address.startsWith('wss:'))return;
   let ws;try{ws=new WebSocket(address+'/api/phone/local');}catch{return;}
   this.local=ws;ws.binaryType='arraybuffer';
   let nonce,hello=false;
   const timer=setTimeout(()=>{if(!hello)ws.close();},3000);
   ws.onopen=()=>{
    if(phone){this.secret=random(32);hello=true;this.wire(ws,{type:'hello',secret:this.secret});}
    else{nonce=random(16);ws.send(JSON.stringify({type:'localProbe',project:this.session.project,nonce}));}
   };
   ws.onmessage=async e=>{
    try{
     if(ws!==this.local)return;
     const m=typeof e.data==='string'?JSON.parse(e.data):unpack(e.data);
     if(!hello){
      if(m?.type!=='localProof'||m.proof!==await proof(secret,'pooh-local:'+nonce)||ws!==this.local){ws.close();return;}
      hello=true;this.wire(ws,{type:'hello'});return;
     }
     if(!this.matches(m))return;
     if(m.type==='localStatus'){this.localRegistered=true;this.switchLink(m.ready===true);if(phone&&!m.ready)this.offer();}
     else if(this.direct)this.onmessage(m);
    }catch{ws.close();}
   };
   ws.onerror=()=>ws.close();
   ws.onclose=()=>{clearTimeout(timer);if(this.local===ws){this.localRegistered=false;this.local=null;this.switchLink(false);}};
  }
  offer(){if(this.localRegistered&&this.secret)this.wire(this.ws,{type:'bridge_offer',secret:this.secret});}
  matches(m){return m&&m.v===1&&m.project===this.session.project&&m.token===this.session.token;}
  connect(){
   if(this.closed)return;
   const ws=this.ws=new WebSocket((this.session.relayOrigin||location.origin).replace(/^http/,'ws')+'/api/phone/ws');
   ws.binaryType='arraybuffer';this.proved=false;let nonce;
   const hello=()=>{this.proved=true;this.wire(ws,{type:'hello'});this.last=Date.now();this.heartbeat=setInterval(()=>{
    if(Date.now()-this.last>30000){ws.close();return;}
    const seq=this.wire(ws,{type:'ping'});if(seq!=null){if(this.pings.size>8)this.pings.clear();this.pings.set(seq,Date.now());}
    if(this.verifyPhone&&this.allowed&&!this.direct){this.localConnect();this.offer();}
   },2000);};
   ws.onopen=()=>{if(!this.verifyPhone){hello();return;}nonce=random(16);ws.send(JSON.stringify({type:'probe',project:this.session.project,nonce}));};
   ws.onmessage=async e=>{try{
    const m=typeof e.data==='string'?JSON.parse(e.data):unpack(e.data);
    if(!this.proved&&this.verifyPhone){if(m?.type==='proof'&&m.proof===await proof(this.session.token,'pooh-phone:'+nonce)&&ws===this.ws&&ws.readyState===1)hello();else ws.close();return;}
    if(!this.matches(m))return;this.last=Date.now();
    if(m.type==='ended'){this.close();this.onstate(false,true);return;}
    if(m.type==='status'){this.online=m.connected;this.allowed=m.localAllowed===true&&this.online;
     if(!this.allowed)this.dropLocal();
     this.onstate(m.connected,false,m.name,m.primary);if(this.verifyPhone&&this.allowed)this.localConnect();return;}
    if(m.type==='bridge_offer'){if(!this.verifyPhone)this.localConnect(m.secret);return;}
    if(m.type==='pong'&&this.pings.has(m.seq)){m.rtt=Date.now()-this.pings.get(m.seq);this.pings.delete(m.seq);}
    this.onmessage(m);
   }catch{if(!this.proved)ws.close();}};
   ws.onclose=e=>{clearInterval(this.heartbeat);this.online=false;this.dropLocal();if(this.closed)return;if(e.code===4403)this.closed=true;this.onstate(false,this.closed);if(!this.closed)this.retry=setTimeout(()=>this.connect(),1000);};ws.onerror=()=>ws.close();
  }
  close(){this.closed=true;this.online=false;this.dropLocal();clearTimeout(this.retry);clearInterval(this.heartbeat);this.ws?.close();}
 }
 root.PoohPhoneTransport=PhoneTransport;
})(globalThis);
