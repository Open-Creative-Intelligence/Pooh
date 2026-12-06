/* Pure phone math. glTF world: Y up; quaternion arrays: x,y,z,w.
   DeviceOrientation intrinsic Z-X-Y, followed by screen rotation. */
(function(root){
 'use strict';
 const rad=Math.PI/180,clone=x=>JSON.parse(JSON.stringify(x));
 const norm=q=>{const n=Math.hypot(...q);return q.map(x=>x/n);};
 const inverse=q=>[-q[0],-q[1],-q[2],q[3]];
 function mul(a,b){const [x,y,z,w]=a,[X,Y,Z,W]=b;return [w*X+x*W+y*Z-z*Y,w*Y-x*Z+y*W+z*X,w*Z+x*Y-y*X+z*W,w*W-x*X-y*Y-z*Z];}
 const axis=(i,a)=>{const q=[0,0,0,Math.cos(a/2)];q[i]=Math.sin(a/2);return q;};
 function orientation(alpha,beta,gamma,screen=0){
  if(![alpha,beta,gamma,screen].every(Number.isFinite))throw Error('Orientation unavailable');
  return norm(mul(mul(mul(axis(2,alpha*rad),axis(0,beta*rad)),axis(1,gamma*rad)),axis(2,-screen*rad)));
 }
 function rotate(v,q){return mul(mul(q,[...v,0]),inverse(q)).slice(0,3);}
 function slerp(a,b,t){let d=a.reduce((v,x,i)=>v+x*b[i],0);if(d<0){b=b.map(x=>-x);d=-d;}d=Math.min(1,d);if(d>.9995)return norm(a.map((x,i)=>x+(b[i]-x)*t));const h=Math.acos(d),s=Math.sin(h);return a.map((x,i)=>(x*Math.sin((1-t)*h)+b[i]*Math.sin(t*h))/s);}
 function gesture(before,after){
  if(before.length!==after.length||!before.length)return [0,0,0,0];
  if(after.length===1)return [after[0][0]-before[0][0],after[0][1]-before[0][1],0,0];
  const dist=p=>Math.hypot(p[0][0]-p[1][0],p[0][1]-p[1][1]);
  return [0,0,(before[0][1]+before[1][1]-after[0][1]-after[1][1])/2,Math.log(Math.max(.001,dist(after))/Math.max(.001,dist(before)))];
 }
 function create(initial){return {pose:clone(initial),base:clone(initial.quaternion),zero:null,counts:[0,0,0,0,0,0],locked:false,yaw:0,pitch:0};}
 function recenter(s){s.zero=null;s.base=s.pose.quaternion.slice();s.yaw=0;s.pitch=0;}
 function apply(s,m,scale=1){
  if(!s.zero||s.locked!==m.locked){s.zero=m.q.slice();s.base=s.pose.quaternion.slice();s.yaw=0;s.pitch=0;}s.locked=m.locked;
  const d=Array.from({length:6},(_,i)=>(m.gesture[i]||0)-(s.counts[i]||0));s.counts=m.gesture.slice();
  s.yaw+=d[4]*m.sensitivity;s.pitch=Math.max(-Math.PI*.48,Math.min(Math.PI*.48,s.pitch+d[5]*m.sensitivity));
  const aim=m.locked?s.base:mul(s.base,slerp([0,0,0,1],mul(inverse(s.zero),m.q),m.sensitivity));
  s.pose.quaternion=norm(mul(mul(axis(1,s.yaw),aim),axis(0,s.pitch)));
  const f=rotate([0,0,-1],s.pose.quaternion),h=Math.hypot(f[0],f[2]);const forward=h>.001?[f[0]/h,0,f[2]/h]:[0,0,-1],right=[-forward[2],0,forward[0]];
  for(let i=0;i<3;i++)s.pose.position[i]+=scale*m.sensitivity*(-d[0]*right[i]+d[1]*forward[i]+(m.lens==='dolly'?d[3]*f[i]:0)+(i===1?d[2]:0));
  if(m.lens==='focal')s.pose.fov=Math.max(12,Math.min(100,s.pose.fov*Math.exp(-d[3]*m.sensitivity)));
  if(Number.isFinite(m.focal))s.pose.fov=2*Math.atan(18/(m.focal*Math.max(1,m.aspect||16/9)))/rad;
  return s.pose;
 }
 function joystick(x,y,dead=.12){const length=Math.hypot(x,y);if(length<=dead)return [0,0];const gain=((Math.min(1,length)-dead)/(1-dead))**1.7;return [x/length*gain,y/length*gain];}
 function integrate(counts,left,right,dt,speed,locked){const next=counts.slice();while(next.length<6)next.push(0);dt=Math.min(.05,Math.max(0,dt));next[0]-=left[0]*dt*speed;next[1]-=left[1]*dt*speed;next[4]-=right[0]*dt*1.2;if(locked)next[5]-=right[1]*dt;else next[2]-=right[1]*dt*speed;return next;}
 function snapFocal(value){value=Math.max(14,Math.min(85,value));const stop=[14,24,35,50,85].find(n=>Math.abs(value-n)<Math.max(.65,n*.022));return {value:stop??value,stop:stop??null};}
 function timecode(t){t=Math.max(0,Number.isFinite(t)?t:0);return String(Math.floor(t/60)).padStart(2,'0')+':'+String(Math.floor(t)%60).padStart(2,'0')+':'+String(Math.floor(t*30)%30).padStart(2,'0');}
 function smooth(frames,strength){
  if(!frames.length)return [];const out=clone(frames),a=Math.max(0,Math.min(1,strength))*.5;
  // Symmetric three-frame filter: no phase delay; retain endpoints and hand-held low frequencies.
  for(let i=1;i<out.length-1;i++){for(const k of ['position'])out[i][k]=frames[i][k].map((x,j)=>(1-a)*x+a*(frames[i-1][k][j]+frames[i+1][k][j])/2);
   out[i].fov=(1-a)*frames[i].fov+a*(frames[i-1].fov+frames[i+1].fov)/2;
   out[i].quaternion=slerp(frames[i].quaternion,slerp(frames[i-1].quaternion,frames[i+1].quaternion,.5),a);
  }return out;
 }
 function keys(frames,strength,aspect=16/9){
  return smooth(frames,strength).map((p,i)=>{
   const f=rotate([0,0,-1],p.quaternion),up=rotate([0,1,0],p.quaternion),h=Math.hypot(f[0],f[2]);
   const right=h>1e-8?[-f[2]/h,0,f[0]/h]:[1,0,0],baseUp=[right[1]*f[2]-right[2]*f[1],right[2]*f[0]-right[0]*f[2],right[0]*f[1]-right[1]*f[0]];
   const dot=(a,b)=>a.reduce((s,x,j)=>s+x*b[j],0),roll=Math.atan2(-dot(up,right),dot(up,baseUp))/rad;
   return {id:'phone-'+i,name:'',t:p.t,position:p.position.slice(),target:p.position.map((x,j)=>x+f[j]),
    focal:Math.max(8,Math.min(400,18/(Math.tan(p.fov*rad/2)*(aspect>=1?aspect:1)))),roll,ease:'linear'};
  });
 }
 function draft(doc,frames,strength,aspect,id){const next=clone(doc);next.cameras.push({id,name:'手持 '+(1+doc.cameras.filter(c=>/^手持 |^Handheld /.test(c.name)).length),follow:null,keys:keys(frames,strength,aspect)});next.length=Math.max(next.length||0,frames.at(-1).t,.1);return next;}
 async function encodePreview(canvas,quality){
  try{
   if(canvas.convertToBlob)return await canvas.convertToBlob({type:'image/jpeg',quality});
   if(canvas.toBlob)return await new Promise((resolve,reject)=>canvas.toBlob(blob=>blob?resolve(blob):reject(Error('JPEG encode failed')),'image/jpeg',quality));
  }catch{}
  // Older canvas implementations, and browsers that reject asynchronous encoding.
  const fallback=canvas.toDataURL?canvas:document.createElement('canvas');
  if(fallback!==canvas){fallback.width=canvas.width;fallback.height=canvas.height;fallback.getContext('2d').drawImage(canvas,0,0);}
  const encoded=fallback.toDataURL('image/jpeg',quality).split(',')[1];
  return new Blob([Uint8Array.from(atob(encoded),ch=>ch.charCodeAt(0))],{type:'image/jpeg'});
 }
 root.PoohPhoneCore={encodePreview,joystick,integrate,snapFocal,timecode,orientation,mul,inverse,rotate,slerp,gesture,create,recenter,apply,smooth,keys,draft};
})(globalThis);

/* Times are milliseconds. Offset is remote clock minus local clock. */
(function(root){
 const now=()=>performance.timeOrigin+performance.now();
 function quantile(values,q){if(!values.length)return null;const sorted=values.slice().sort((a,b)=>a-b);return sorted[Math.ceil(q*sorted.length)-1];}
 function push(list,value){if(Number.isFinite(value)){list.push(value);if(list.length>120)list.shift();}}
 function rate(times,t){const recent=times.filter(v=>v>=t-5000);return recent.length<2?0:1000*(recent.length-1)/(recent.at(-1)-recent[0]||1);}
 class Diagnostics{
  constructor(role){this.role=role;this.reset();}
  reset(){this.clocks=[];this.render=[];this.frames=[];this.arrivals=[];this.poses=[];this.images=[];this.sizes=[];this.peer={};this.lastSample=0;this.pending=null;}
  clock(a,b,c,d){const rtt=(d-a)-(c-b);if(rtt<0||rtt>10000||c<b||d<a)return;
   this.clocks.push({rtt,offset:((b-a)+(c-d))/2});if(this.clocks.length>24)this.clocks.shift();}
  best(){return this.clocks.slice().sort((a,b)=>a.rtt-b.rtt).slice(0,3);}
  latency(remote,t){const best=this.best();if(!best.length||!remote)return null;return Math.max(0,t-remote+quantile(best.map(v=>v.offset),.5));}
  applied(sample,t=now()){if(sample>0&&sample!==this.lastSample){this.lastSample=sample;push(this.poses,this.latency(sample,t));}}
  received(t=now()){push(this.arrivals,t);}
  displayed(captured,size,t=now()){push(this.frames,t);push(this.sizes,size);push(this.images,this.latency(captured,t));}
  tick(t=now()){push(this.render,t);}
  local(t=now()){const desk=this.role==='desktop',m=desk?{renderFps:rate(this.render,t),pose50:quantile(this.poses,.5),pose95:quantile(this.poses,.95)}:{receivedFps:rate(this.arrivals,t),previewFps:rate(this.frames,t),frame50:quantile(this.images,.5),frame95:quantile(this.images,.95),bytes:quantile(this.sizes,.5)};
   return {...m,ua:navigator.userAgent.slice(0,220)};}
  data(t=now()){const local=this.local(t),{ua:peerUA,...peer}=this.peer;return {...peer,...local,rtt:quantile(this.best().map(v=>v.rtt),.5),desktopUA:this.role==='desktop'?local.ua:peerUA,phoneUA:this.role==='phone'?local.ua:peerUA,link:this.link||'offline'};}
  update(transport){const link=transport?.online?(transport.direct?'local':'cluster'):'offline';if(this.link!==link){this.reset();this.link=link;}
   if(link==='offline')return;
   this.pending=now();transport.send({type:'clock',a:this.pending});transport.send({type:'diagnostics',...this.local()});}
  receive(m,transport){const t=now();if(m.type==='clock'){transport?.send({type:'clockReply',a:m.a,b:t,c:now()});return true;}
   if(m.type==='clockReply'){if(m.a===this.pending)this.clock(m.a,m.b,m.c,t);return true;}
   if(m.type==='diagnostics'){const {ua,renderFps,pose50,pose95,receivedFps,previewFps,frame50,frame95,bytes}=m;this.peer=this.role==='phone'?{ua,renderFps,pose50,pose95}:{ua,receivedFps,previewFps,frame50,frame95,bytes};return true;}return false;}
 }
 function panel(container,diag,getTransport){
  const tr=s=>root.poohI18n?.t(s)||s,box=document.createElement('details'),title=document.createElement('summary'),output=document.createElement('pre'),copy=document.createElement('button');
  title.textContent=tr('连接诊断');copy.type='button';copy.textContent=tr('复制诊断结果');output.style.cssText='white-space:pre-wrap;overflow-wrap:anywhere;font:12px/1.45 monospace;user-select:text';
  box.className='phone-diagnostics';box.append(title,output,copy);container.append(box);
  const format=n=>Number.isFinite(n)?n.toFixed(1):'—';
  function report(){const d=diag.data();return [tr(({local:'本机直连',cluster:'经集群中转',offline:'已断开'})[d.link]),'RTT  '+format(d.rtt)+' ms',tr('电脑渲染')+'  '+format(d.renderFps)+' fps',tr('姿态到相机')+'  P50 / P95  '+format(d.pose50)+' / '+format(d.pose95)+' ms',tr('截取到显示')+'  P50 / P95  '+format(d.frame50)+' / '+format(d.frame95)+' ms',tr('手机接收 / 显示')+'  '+format(d.receivedFps)+' / '+format(d.previewFps)+' fps · '+format(d.bytes/1024||null)+' KiB',tr('电脑浏览器')+'  '+(d.desktopUA||'—'),tr('手机浏览器')+'  '+(d.phoneUA||'—')].join('\n');}
  copy.onclick=async()=>{const value=report();try{await navigator.clipboard.writeText(value);}catch{const area=document.createElement('textarea');container.append(area);area.value=value;area.select();document.execCommand('copy');area.remove();}};
  box.ontoggle=()=>{output.textContent=report();};
  setInterval(()=>{diag.update(getTransport());if(box.open)output.textContent=report();},1000);
 }
 root.PoohDiagnostics={Diagnostics,panel,now,quantile,rate};
})(globalThis);
