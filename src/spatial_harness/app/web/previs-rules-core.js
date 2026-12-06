/* Shot grammar that can be measured (docs/shot-rules.md): the line between two people, cuts that change too little, shots
   too short to read, cameras too fast to follow, and a point of view that misses what the person looks at. Pure.
   shots: [{n,camera,name,start,end,mode,self,frames:[{t,position,target,focal,people:[{id,name,head,x,y,…}]}]}], frames in order of time;
   at(id,t) → where a person stands; changed(shot) → whether the draft made it. hard faults go back to the agent, soft ones to its review. */
(function(root){
 const sub=(a,b)=>a.map((v,i)=>v-b[i]),len=v=>Math.hypot(...v),deg=180/Math.PI;
 const TEXT={
  zh:{axis:'镜头 {} → {}：越过了 {} 和 {} 之间的轴线，左右会对调；把机位放回同一侧，或中间加一个正对轴线的镜头',jump:'镜头 {} → {}：角度只差 {}°，景别也差不多，会像跳了一下；角度差到 30° 以上，或换一级景别',short:'镜头 {}：只有 {} s，看不清',fast:'镜头 {}：机位每秒移动 {} m，太快',turn:'镜头 {}：每秒转 {}°，太快',gaze:'镜头 {}：{} s 原视频里 {} 正看着 {}，但第一视角的画面里看不到',edge:'镜头 {}：{} s {} 偏在画面边上（第一视角，原视频里正看着）',
   where:'开头两个镜头没有一个同时交代 {} 和 {} 的位置',same:'所有镜头景别都差不多，没有起伏',wide:'镜头 {}：{} mm 太近，脸会变形',head:'镜头 {}：{} s {} 的头顶贴着或出了画面上沿；机位退后、抬高一点或换广一点的镜头',owner:'镜头 {}：第一视角前后没有一个镜头拍到 {}，观众不知道是谁在看'},
  en:{axis:'shot {} to {}: crosses the line between {} and {}, so left and right swap; stay on one side or put a neutral shot on the line between them',jump:'shot {} to {}: the angle changes only {}° at almost the same size, which reads as a jump; change 30° or more, or the shot size',short:'shot {}: only {} s, too short to read',fast:'shot {}: the camera moves {} m per second, too fast',turn:'shot {}: turns {}° per second, too fast',gaze:'shot {}: at {} s the original video shows {} looking at {}, but the point of view does not show them',edge:'shot {}: at {} s {} is at the edge of the picture (point of view, looked at in the original video)',
   where:'neither of the first two shots shows where {} and {} are',same:'every shot has about the same size',wide:'shot {}: {} mm this close bends the face',head:'shot {}: at {} s the top of the head of {} touches or leaves the top of the picture; move back, tilt up or use a wider lens',owner:'shot {}: no shot before or after this point of view shows {}'}};
 const TOP=.55;   // from the middle of a head to its top, in heads
 const size=h=>h>.42?4:h>.24?3:h>.13?2:h>.06?1:0;
 function check(shots,{at,changed=()=>true,made=changed,lang='zh',units=1,allow='',watched=[]}){
  // Only heads inside the picture count, and someone passing close to the lens is not the subject for it.
  shots=shots.map(s=>({...s,frames:s.frames.map(f=>({...f,people:f.people.filter(p=>p.x>.01&&p.x<.99&&p.y>-.12&&p.y<1.05)}))}));
  const hard=[],soft=[],L=TEXT[lang]||TEXT.zh,say=(list,key,...v)=>{let s=L[key];for(const x of v)s=s.replace('{}',x);list.push(s);};
  const tight=/特写|切头|close.?up/i.test(allow),free=/越轴|跨轴|轴线|cross(es|ing)? the line/i.test(allow),jumpy=/跳切|jump ?cut/i.test(allow),quick=/快切|快剪|闪|quick cut|montage|蒙太奇/i.test(allow),whip=/甩|whip|急速|快速/i.test(allow);
  const main=f=>f?.people.length?f.people.reduce((a,b)=>Math.min(.6,b.head)*(1-Math.abs(b.x-.5))>Math.min(.6,a.head)*(1-Math.abs(a.x-.5))?b:a):null;
  // The two people the film is about: largest in the pictures, all shots together.
  const weight=new Map(),names=new Map();for(const s of shots)for(const f of s.frames)for(const p of f.people){weight.set(p.id,(weight.get(p.id)||0)+Math.min(.6,p.head));names.set(p.id,p.name);}
  const lead=[...weight].sort((a,b)=>b[1]-a[1]).slice(0,2).map(x=>x[0]);
  shots.forEach((s,i)=>{
   const mine=changed(s),own=made(s),pov=s.mode==='pov',prev=shots[i-1],dur=s.end-s.start;
   if(mine&&dur<.9&&shots.length>1&&!quick)say(hard,'short',s.n,dur.toFixed(1));
   if(own&&s.mode!=='follow'&&!pov&&!whip){let v=0,w=0;for(let k=1;k<s.frames.length;k++){const a=s.frames[k-1],b=s.frames[k],d=b.t-a.t;if(d<.05)continue;v=Math.max(v,len(sub(b.position,a.position))/d/units);const p=sub(a.target,a.position),q=sub(b.target,b.position),c=p.reduce((x,y,j)=>x+y*q[j],0)/((len(p)*len(q))||1);w=Math.max(w,Math.acos(Math.max(-1,Math.min(1,c)))*deg/d);}if(v>4)say(hard,'fast',s.n,v.toFixed(1));if(w>70)say(hard,'turn',s.n,Math.round(w));}
   if(pov&&mine)for(const m of watched){if(m.t<s.start||m.t>s.end)continue;const me=m.people.find(p=>p.who===s.self&&p.looks_at),f=me&&s.frames.find(f=>Math.abs(f.t-m.t)<.02);if(!f||!names.has(me.looks_at)&&!at(me.looks_at,m.t))continue;const seen=f.people.find(p=>p.id===me.looks_at);
    if(!seen)say(hard,'gaze',s.n,m.t.toFixed(1),names.get(s.self)||s.selfName||s.self,names.get(me.looks_at)||at(me.looks_at,m.t).name||me.looks_at);else if(Math.abs(seen.x-.5)>.36)say(soft,'edge',s.n,m.t.toFixed(1),seen.name);}
   if(pov&&mine&&shots.length>1&&s.self&&![shots[i-1],shots[i+1]].some(o=>o&&o.frames.some(f=>f.people.some(p=>p.id===s.self))))say(soft,'owner',s.n,s.selfName||s.self);
   if(own&&!pov){
    const mid=s.frames[s.frames.length>>1],m=main(mid);if(m&&mid.focal&&mid.focal<24&&m.head>.3)say(soft,'wide',s.n,Math.round(mid.focal));
    // Headroom of the two leads, all through the shot; a close-up may cut the hair.
    if(!tight)for(const id of lead){const f=s.frames.find(f=>f.people.some(p=>p.id===id&&p.head<.45&&p.y-p.head*TOP<.02));if(f)say(hard,'head',s.n,f.t.toFixed(1),names.get(id));}
   }
   if(!prev||!(mine||changed(prev))||prev.camera===s.camera)return;
   const a=prev.frames[prev.frames.length-1],b=s.frames[0];if(!a||!b||prev.mode==='pov'||pov)return;
   if(lead.length===2&&!free){
    const P=at(lead[0],s.start)?.position,Q=at(lead[1],s.start)?.position,has=f=>f.people.some(p=>lead.includes(p.id));
    if(P&&Q&&has(a)&&has(b)){const line=[Q[0]-P[0],Q[2]-P[2]],l=Math.hypot(...line),mid=[(P[0]+Q[0])/2,(P[2]+Q[2])/2],side=f=>{const d=[f.position[0]-mid[0],f.position[2]-mid[1]],r=Math.hypot(...d);return l&&r?(line[0]*d[1]-line[1]*d[0])/(l*r):0;},x=side(a),y=side(b);
     if(l>.25*units&&l<6*units&&x*y<0&&Math.min(Math.abs(x),Math.abs(y))>.2)say(hard,'axis',prev.n,s.n,names.get(lead[0]),names.get(lead[1]));}
   }
   const p=main(a),q=main(b);if(p&&q&&p.id===q.id&&!jumpy){const c=at(p.id,s.start)?.position;if(c){const u=sub(a.position,c),v=sub(b.position,c),k=Math.acos(Math.max(-1,Math.min(1,(u[0]*v[0]+u[2]*v[2])/((Math.hypot(u[0],u[2])*Math.hypot(v[0],v[2]))||1))))*deg,ratio=Math.max(p.head,q.head)/Math.max(1e-6,Math.min(p.head,q.head));if(k<30&&ratio<1.45)say(hard,'jump',prev.n,s.n,Math.round(k));}}
  });
  const any=shots.some(changed);
  if(any&&shots.length>=4&&lead.length===2&&!shots.slice(0,2).some(s=>s.frames.some(f=>lead.every(id=>f.people.some(p=>p.id===id)))))say(soft,'where',names.get(lead[0]),names.get(lead[1]));
  const sizes=shots.map(s=>main(s.frames[s.frames.length>>1])).filter(Boolean).map(p=>size(p.head));if(any&&sizes.length>=4&&new Set(sizes).size===1)say(soft,'same');
  return {hard:[...new Set(hard)].slice(0,12),soft:[...new Set(soft)].slice(0,8)};
 }
 /* The lens a point of view needs so that a face near it fits: heads are their shares of the picture height with `focal`. Never longer. */
 function widen(focal,heads,fit=.75){if(heads.length<2)return focal;const h=heads.slice().sort((a,b)=>a-b)[Math.min(heads.length-1,Math.floor(heads.length*.75))];return h<=fit?focal:Math.min(focal,Math.max(18,Math.round(focal*fit/h)));}
 root.PoohRules={check,widen};
})(typeof window!=='undefined'?window:globalThis);
