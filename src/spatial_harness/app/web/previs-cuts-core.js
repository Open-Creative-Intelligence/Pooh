/* The edit as data: where an edge may go, splitting, swapping and removing a shot, rulers. The play runs on one clock, so a
   shot is the camera used over a span of it: trimming one shot gives its time to the neighbour and nothing slides. Pure. */
'use strict';
(root=>{
 const MIN=.1,round=t=>Math.round(t*10)/10;
 const blocks=(cuts,end)=>cuts.map((c,i)=>({i,camera:c.camera,start:c.t,end:Math.max(c.t,cuts[i+1]?.t??end)}));
 const blockAt=(cuts,end,t)=>blocks(cuts,end).filter(b=>b.start<=t+1e-6).pop()||null;
 // The nearest of points within reach, else t itself.
 function snap(t,points,reach){let best=t,d=reach;for(const p of points){const x=Math.abs(p-t);if(x<=d){d=x;best=p;}}return best;}
 // The time edge i may have: i = cuts.length is the end of the film.
 function edgeRange(cuts,i,max){const lo=cuts[i-1].t+MIN,hi=i+1<cuts.length?cuts[i+1].t-MIN:max;return [round(lo),round(Math.max(lo,hi))];}
 const clampEdge=(cuts,i,t,max)=>{const [lo,hi]=edgeRange(cuts,i,max);return round(Math.min(hi,Math.max(lo,t)));};
 // Two shots with the same camera at t. Returns the index of the new one, or -1 when t is too near an edge.
 function split(cuts,end,t){
  t=round(t);const b=blockAt(cuts,end,t);if(!b||t-b.start<MIN-1e-6||b.end-t<MIN-1e-6)return -1;
  cuts.splice(b.i+1,0,{t,camera:b.camera});return b.i+1;
 }
 // The shot before takes over its time (the next one when it is the first). The only shot stays.
 function remove(cuts,i){if(cuts.length<2||!cuts[i])return false;cuts.splice(i,1);cuts[0].t=0;return true;}
 function replace(cuts,i,camera){if(!cuts[i]||cuts[i].camera===camera)return false;cuts[i].camera=camera;return true;}
 // Times for a ruler: about px pixels between marks.
 function ticks(from,to,width,px=70){
  const span=Math.max(1e-6,to-from),step=[.1,.2,.5,1,2,5,10,20,30,60].find(s=>s/span*width>=px)||60,out=[];
  for(let k=Math.ceil(from/step-1e-6);k*step<=to+1e-6;k++)out.push(Math.round(k*step*10)/10);return {step,times:out};
 }
 // Zoom by a factor around a time that stays where it is.
 function zoom([a,b],factor,at,max,min=1){
  const span=Math.min(max,Math.max(min,(b-a)*factor)),k=(at-a)/Math.max(1e-6,b-a);let from=at-k*span;from=Math.max(0,Math.min(max-span,from));return [from,from+span];
 }
 function pan([a,b],by,max){const span=b-a,from=Math.max(0,Math.min(Math.max(0,max-span),a+by));return [from,from+span];}
 // Loudest sample of each of n slices, 0–1.
 function peaks(data,n){const out=new Float32Array(n),size=data.length/n;for(let i=0;i<n;i++){let m=0;const to=Math.min(data.length,Math.floor((i+1)*size));for(let k=Math.floor(i*size);k<to;k+=4)m=Math.max(m,Math.abs(data[k]));out[i]=Math.min(1,m);}return out;}
 root.PoohCuts={MIN,blocks,blockAt,snap,edgeRange,clampEdge,split,remove,replace,ticks,zoom,pan,peaks};
})(typeof globalThis!=='undefined'?globalThis:window);
