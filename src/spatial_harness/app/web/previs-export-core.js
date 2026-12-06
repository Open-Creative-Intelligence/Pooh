/* Pure parts of the previs export (previs-export.js): frame ranges, timecode, frame batches, ZIP and the shot text. */
(function(root){
 const frameCount=(seconds,fps)=>Math.max(1,Math.round(seconds*fps));
 /* Shots as [first frame, count]; together they cover the film exactly. */
 function ranges(cuts,seconds,fps){
  const total=frameCount(seconds,fps),starts=[...new Set((cuts.length?cuts.map(c=>Math.ceil((c.t-1e-6)*fps)):[0]).filter(f=>f<total))];
  return starts.map((f,i)=>[f,(starts[i+1]??total)-f]);
 }
 /* Every real cut as a first frame: the edit's own, and those inside a camera that was taken from an edited video, where it
    jumps from one frame to the next. pose(frame) → {position, quaternion}; units: scene units per metre. */
 function hardCuts(starts,total,pose,units=1){
  const out=new Set(starts);let a=null;
  for(let i=0;i<total;i++){const b=pose(i);if(a&&b){const d=Math.hypot(...b.position.map((v,k)=>v-a.position[k]))/units,q=Math.min(1,Math.abs(b.quaternion.reduce((s,v,k)=>s+v*a.quaternion[k],0))),turn=2*Math.acos(q)*180/Math.PI;if(d>.5||turn>14)if(![...out].some(s=>Math.abs(s-i)<3))out.add(i);}a=b;}
  return [...out].sort((x,y)=>x-y);
 }
 const pad=(n,w=2)=>String(n).padStart(w,'0');
 const timecode=(frame,fps)=>{const s=Math.floor(frame/fps);return pad(Math.floor(s/3600))+':'+pad(Math.floor(s/60)%60)+':'+pad(s%60)+':'+pad(frame%fps);};
 /* Frames for film_export.py: 4-byte big-endian length, then the JPEG. */
 function batch(parts){
  const out=new Uint8Array(parts.reduce((n,p)=>n+4+p.length,0)),view=new DataView(out.buffer);let at=0;
  for(const p of parts){view.setUint32(at,p.length);out.set(p,at+4);at+=4+p.length;}return out;
 }
 let table=null;
 function crc32(bytes){
  if(!table){table=new Uint32Array(256);for(let i=0;i<256;i++){let c=i;for(let k=0;k<8;k++)c=c&1?0xedb88320^(c>>>1):c>>>1;table[i]=c;}}
  let c=0xffffffff;for(let i=0;i<bytes.length;i++)c=table[(c^bytes[i])&255]^(c>>>8);return (c^0xffffffff)>>>0;
 }
 /* A plain ZIP without compression (video and pictures are compressed already). files: [{name, data: Uint8Array}] */
 function zip(files){
  const enc=new TextEncoder(),parts=[],dir=[];let at=0;
  for(const f of files){
   const name=enc.encode(f.name),crc=crc32(f.data),h=new DataView(new ArrayBuffer(30)),d=new DataView(new ArrayBuffer(46));
   h.setUint32(0,0x04034b50,true);h.setUint16(4,20,true);h.setUint16(6,0x800,true);h.setUint16(12,0x21,true);h.setUint32(14,crc,true);h.setUint32(18,f.data.length,true);h.setUint32(22,f.data.length,true);h.setUint16(26,name.length,true);
   d.setUint32(0,0x02014b50,true);d.setUint16(4,20,true);d.setUint16(6,20,true);d.setUint16(8,0x800,true);d.setUint16(14,0x21,true);d.setUint32(16,crc,true);d.setUint32(20,f.data.length,true);d.setUint32(24,f.data.length,true);d.setUint16(28,name.length,true);d.setUint32(42,at,true);
   parts.push(new Uint8Array(h.buffer),name,f.data);dir.push(new Uint8Array(d.buffer),name);at+=30+name.length+f.data.length;
  }
  const size=dir.reduce((n,p)=>n+p.length,0),e=new DataView(new ArrayBuffer(22));
  e.setUint32(0,0x06054b50,true);e.setUint16(8,files.length,true);e.setUint16(10,files.length,true);e.setUint32(12,size,true);e.setUint32(16,at,true);
  return [...parts,...dir,new Uint8Array(e.buffer)];
 }
 const SIZE={zh:{wide:'远景',full:'全景',mid:'中景',close:'近景',over:'过肩'},en:{wide:'wide shot',full:'full shot',mid:'medium shot',close:'close-up',over:'over-the-shoulder'}};
 /* What each shot shows, for a video model or a crew: lens, framing, camera move, who does what. Only facts of the play. */
 /* ground (optional): actor id → contacts (previs-stage-core.js): what is underfoot, said for the part inside the shot. */
 function underfoot(spans,a,b,zh){
  const m=v=>(Math.round(v*10)/10).toFixed(1),d=v=>v<1?v.toFixed(2):m(v),t=x=>x.kind==='fall'?(zh?`${m(x.t0)} s `:`at ${m(x.t0)} s `):`${m(Math.max(a,x.t0))}–${m(Math.min(b,x.t1))} s `;
  return spans.filter(x=>x.t1>=a-1e-6&&x.t0<=b+1e-6).map(x=>t(x)+(x.kind==='water'?(zh?`在约 ${d(x.depth)} m 深的水里`:`in water about ${d(x.depth)} m deep`):x.kind==='sand'?(zh?'在沙地上':'on sand'):x.kind==='ice'?(zh?'在冰面上':'on ice'):(zh?`从 ${m(x.height)} m 高处跳下`:`jumps down ${m(x.height)} m`)));
 }
 function describe(S,doc,[first,count],n,fps,lang='zh',ground=null){
  const zh=lang!=='en',a=first/fps,b=(first+count)/fps,mid=(a+b)/2,id=S.program(doc,a)??doc.cameras[0]?.id,c=doc.cameras.find(x=>x.id===id),name=x=>(x===null?c?.follow?.thing?.name:doc.actors.find(k=>k.id===x)?.name)||'';
  const keys=(c?.keys||[]).filter(k=>k.t>a-1e-6&&k.t<b+1e-6),at=(c?.keys||[]).filter(k=>k.t<=mid).pop()||c?.keys?.[0],focal=c?.follow&&c.follow.mode!=='aim'?c.follow.focal:at?.focal,f=c?.follow;
  const before=(c?.keys||[]).some(k=>k.t<a-1e-6),after=(c?.keys||[]).some(k=>k.t>b+1e-6),moves=f?.mode!=='follow'&&(keys.length>1||before&&(after||keys.length)||keys.length&&after);
  const lines=[zh?`镜头 ${n}（${(b-a).toFixed(1)} 秒，${a.toFixed(1)}–${b.toFixed(1)} s，机位「${c?.name||''}」${focal?`，${Math.round(focal)} mm`:''}）`:`Shot ${n} (${(b-a).toFixed(1)} s, ${a.toFixed(1)}–${b.toFixed(1)} s, camera "${c?.name||''}"${focal?`, ${Math.round(focal)} mm`:''})`];
  if(f?.mode==='pov')lines.push(zh?`镜头：${name(f.actor)}的主观视角`:`Camera: through the eyes of ${name(f.actor)}`);
  else if(f?.mode==='follow')lines.push(zh?`镜头：${SIZE.zh[f.size]}，跟着${name(f.actor)}移动${f.size==='over'&&f.over?`，从${name(f.over)}肩后拍`:''}`:`Camera: ${SIZE.en[f.size]}, travelling with ${name(f.actor)}${f.size==='over'&&f.over?`, over ${name(f.over)}'s shoulder`:''}`);
  else lines.push(zh?`镜头：${moves?'机位移动':'固定机位'}${f?`，始终对着${name(f.actor)}`:''}`:`Camera: ${moves?'moving':'static'}${f?`, aimed at ${name(f.actor)}`:''}`);
  for(const x of doc.actors){
   const acts=[];
   for(let i=0;i<x.keys.length;i++){
    const k=x.keys[i],q=x.keys[i+1];if(k.t>b||q&&q.t<a)continue;
    if(q&&S.dist(k.position,q.position)>.08*doc.scale.units&&q.t>a+1e-6&&k.t<b-1e-6){const v=S.legSpeed(x,i+1,doc.scale.units);acts.push(v>S.RUN?(zh?'跑':'runs'):(zh?'走':'walks'));}
    else acts.push(zh&&k.act==='stand'?(k.hands?'':'站着'):zh&&k.act==='sit'?'坐着':k.act==='stand'&&k.hands?'':S.ACT_NAMES[zh?'zh':'en'][k.act]);
    if(k.hands)acts.push(acts.length?(acts.pop()+(zh?'':' ')+S.ACT_NAMES[zh?'zh':'en'][k.hands]).trim():S.ACT_NAMES[zh?'zh':'en'][k.hands]);
   }
   const list=acts.filter((v,i)=>v!==acts[i-1]);if(list.length)lines.push((zh?x.name+'：':x.name+': ')+list.join(zh?'，然后':', then '));
   const feet=ground?.[x.id]?underfoot(ground[x.id],a,b,zh):[];if(feet.length)lines.push((zh?x.name+' 脚下：':x.name+' underfoot: ')+feet.join(zh?'，':', '));
  }
  if(doc.props.length)lines.push((zh?'道具：':'Props: ')+doc.props.map(p=>p.name).join(zh?'、':', '));
  const people=doc.crowds.reduce((s,c)=>s+c.rows*c.cols,0);if(people)lines.push(zh?`群众：约 ${people} 人`:`Extras: about ${people} people`);
  return lines.join('\n');
 }
 root.PoohPrevisExport={hardCuts,frameCount,ranges,timecode,batch,crc32,zip,describe,SIZE};
})(typeof window!=='undefined'?window:globalThis);
