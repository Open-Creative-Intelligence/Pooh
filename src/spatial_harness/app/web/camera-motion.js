/* Pure motion helpers, shared by the shot editor and deterministic tests. */
(function(root){
 'use strict';
 function validFrame(k){return k&&Number.isFinite(k.time)&&k.time>=0&&k.time<=120&&[k.position,k.target].every(v=>Array.isArray(v)&&v.length===3&&v.every(Number.isFinite))&&Number.isFinite(k.fov)&&k.fov>=10&&k.fov<=120&&Math.hypot(...k.position.map((x,i)=>x-k.target[i]))>1e-8;}
 function sample(keys,time,smooth=true){
  if(!keys.length)return null;const sorted=keys.slice().sort((a,b)=>a.time-b.time);
  if(time<=sorted[0].time)return JSON.parse(JSON.stringify(sorted[0]));
  for(let i=1;i<sorted.length;i++){const b=sorted[i],a=sorted[i-1];if(time<=b.time){let t=(time-a.time)/Math.max(b.time-a.time,1e-9);if(smooth)t=t*t*(3-2*t);const lerp=(x,y)=>x+(y-x)*t;return {time,position:a.position.map((v,j)=>lerp(v,b.position[j])),target:a.target.map((v,j)=>lerp(v,b.target[j])),fov:lerp(a.fov,b.fov)};}}
  return JSON.parse(JSON.stringify(sorted[sorted.length-1]));
 }
 function parse(text){
  const patterns=[['push',/推进|推近|靠近|push\s*in|dolly\s*in/i],['pull',/拉远|后退|pull\s*out|dolly\s*out/i],['orbit',/环绕|绕.{0,12}(?:转|圈)|orbit/i],['left',/向左|左移|truck\s*left/i],['right',/向右|右移|truck\s*right/i],['up',/升高|上升|升起|crane\s*up/i],['down',/降低|下降|俯降|crane\s*down/i],['hold',/静止|固定镜头|停留|hold|static/i]];
  const ops=patterns.map(([op,re])=>({op,index:text.search(re)})).filter(x=>x.index>=0).sort((a,b)=>a.index-b.index).map(x=>x.op);
  if(!ops.length)throw Error('试试「8秒缓慢推进」或「围绕目标环绕半圈」。也可手动添加机位。');
  const m=text.match(/(\d+(?:\.\d+)?)\s*(?:秒|seconds?|s\b)/i),duration=m?Number(m[1]):8;
  if(!Number.isFinite(duration)||duration<1||duration>120)throw Error('镜头时长请设为 1–120 秒');
  const angle=text.match(/(\d+(?:\.\d+)?)\s*(?:度|degrees?)/i);return {ops,duration,angle:angle?Math.min(360,Number(angle[1])): /半圈|half/i.test(text)?180:360};
 }
 function generate(start,aim,recipe){
  let p=start.position.slice(),focus=aim.slice();const frames=[{time:0,position:p.slice(),target:focus.slice(),fov:start.fov}],part=recipe.duration/recipe.ops.length;
  recipe.ops.forEach((op,n)=>{const offset=p.map((x,i)=>x-focus[i]),r=Math.max(Math.hypot(...offset),.001),steps=op==='orbit'?24:1;
   for(let i=1;i<=steps;i++){const t=i/steps;let q=p.slice();
    if(op==='push'||op==='pull'){const scale=1+((op==='push'?.35:1.8)-1)*t;q=focus.map((v,j)=>v+offset[j]*scale);}
    else if(op==='orbit'){const a=recipe.angle*Math.PI/180*t;q=[focus[0]+offset[0]*Math.cos(a)+offset[2]*Math.sin(a),p[1],focus[2]-offset[0]*Math.sin(a)+offset[2]*Math.cos(a)];}
    else if(op==='left'||op==='right'){const h=Math.hypot(offset[0],offset[2])||1,sign=op==='right'?1:-1;q[0]+=offset[2]/h*r*.5*t*sign;q[2]-=offset[0]/h*r*.5*t*sign;}
    else if(op==='up'||op==='down')q[1]+=r*.4*t*(op==='up'?1:-1);
    frames.push({time:n*part+part*t,position:q,target:focus.slice(),fov:start.fov});
   }p=frames[frames.length-1].position.slice();
  });return frames;
 }
 root.SpatialCameraMotion={validFrame,sample,parse,generate};
})(globalThis);
