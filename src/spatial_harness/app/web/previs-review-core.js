/* What can be measured about a shot without judging it: who is in the picture, how large, from which side, what is in
   front, how much of the picture is empty. Facts for the director agent's own review; the judging is its job. */
(function(root){
 const round=(v,d=2)=>Math.round(v*10**d)/10**d;
 const SIDE=a=>a<30?'front':a<65?'three-quarter':a<115?'profile':a<150?'three-quarter back':'back';
 /* shots: up to `limit` shots of the film as {n,camera,start,end,times:[3]}; only: ids of cameras to keep (null = all). */
 function shots(S,doc,only=null,limit=9){
  const end=S.filmEnd(doc),list=(doc.cuts.length?doc.cuts:doc.cameras.length?[{t:0,camera:doc.cameras[0].id}]:[]).map((c,i,a)=>({n:i+1,camera:c.camera,start:c.t,end:a[i+1]?.t??end})).filter(s=>s.end-s.start>.01);
  return list.filter(s=>!only||only.has(s.camera)).slice(0,limit).map(s=>({...s,times:[.06,.5,.94].map(k=>round(s.start+(s.end-s.start)*k))}));
 }
 /* pose: camera at a time; people: [{id,name,position,height,size,yaw,eye?}] (eye: where the eyes really are, when the set tells); blocked(from,to)→name|null. Head height is about 0.145 of a person's size. */
 function measure(pose,people,aspect,blocked){
  const sub=(a,b)=>a.map((v,i)=>v-b[i]),dot=(a,b)=>a.reduce((s,v,i)=>s+v*b[i],0),[x,y,z,w]=pose.quaternion;
  const right=[1-2*(y*y+z*z),2*(x*y+z*w),2*(x*z-y*w)],up=[2*(x*y-z*w),1-2*(x*x+z*z),2*(y*z+x*w)],back=[2*(x*z+y*w),2*(y*z-x*w),1-2*(x*x+y*y)],half=Math.tan(pose.fov*Math.PI/360),out=[];
  for(const p of people){
   const head=p.eye||[p.position[0],p.position[1]+p.height*.92,p.position[2]],d=sub(head,pose.position),depth=-dot(d,back);if(depth<=.02)continue;
   const sx=dot(d,right)/(depth*half*aspect),sy=dot(d,up)/(depth*half),share=.145*p.size/(2*depth*half);
   if(Math.abs(sx)>1+share||Math.abs(sy)>1+2*share)continue;
   const to=Math.atan2(pose.position[0]-p.position[0],pose.position[2]-p.position[2]),turn=Math.abs(Math.atan2(Math.sin(to-p.yaw),Math.cos(to-p.yaw)))*180/Math.PI,hit=blocked?blocked(pose.position,head):null;
   out.push({id:p.id,name:p.name,head:round(share,3),x:round((sx+1)/2),y:round((1-sy)/2),seen_from:SIDE(turn),depth:round(depth),...(hit?{hidden_by:hit}:{})});
  }
  return out.sort((a,b)=>a.depth-b.depth);
 }
 /* Share of a picture that shows nothing: pixels of the clear colour. */
 function empty(data,r=27,g=27,b=32){let n=0,total=0;for(let i=0;i<data.length;i+=4){total++;if(Math.abs(data[i]-r)<9&&Math.abs(data[i+1]-g)<9&&Math.abs(data[i+2]-b)<9)n++;}return total?round(n/total):0;}
 const FACE={front:1,'three-quarter':.95,profile:.6,'three-quarter back':.25,back:0};
 /* One number per picture, only for comparing two versions of the same shot: readable faces, minus emptiness, heads that
    merge, and a near back of a head filling the middle. */
 function score(frame){
  const seen=frame.people.filter(p=>!p.hidden_by),face=frame.people.length?frame.people.reduce((s,p)=>s+(p.hidden_by?0:FACE[p.seen_from]),0)/frame.people.length:0;let merge=0,block=0;
  for(let i=0;i<seen.length;i++)for(let j=0;j<i;j++)if(Math.abs(seen[i].x-seen[j].x)<(seen[i].head+seen[j].head)*.22&&Math.abs(seen[i].y-seen[j].y)<(seen[i].head+seen[j].head)*.45)merge=1;
  for(const p of seen)if(p.head>.28&&FACE[p.seen_from]<.3&&p.x>.2&&p.x<.8)block=1;
  return face-frame.empty-.5*merge-.6*block;
 }
 /* Cameras whose pictures got clearly worse, from the facts alone. */
 function worse(before,after,limit=.12){
  const mean=list=>{const m=new Map();for(const s of list)for(const f of s.frames){const v=m.get(s.camera)||[0,0];m.set(s.camera,[v[0]+score(f),v[1]+1]);}return m;},a=mean(before),b=mean(after),out=[];
  for(const [id,[s,n]] of a){const v=b.get(id);if(v&&v[0]/v[1]<s/n-limit)out.push(id);}return out;
 }
 root.PoohReview={score,worse,shots,measure,empty,SIDE};
})(typeof window!=='undefined'?window:globalThis);
