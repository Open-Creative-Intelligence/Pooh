const assert=require('assert'),fs=require('fs'),path=require('path'),vm=require('vm'),test=require('node:test');
vm.runInThisContext(fs.readFileSync(path.resolve(__dirname,'../src/spatial_harness/app/web/previs-stage-core.js'),'utf8'));
const S=globalThis.PoohPrevisStage;
const key=(t,x,y=0,z=0,more={})=>({t,position:[x,y,z],act:'stand',hands:null,look:null,yaw:null,...more});
const actor=(id,...keys)=>({id,name:id,color:'#5fb7e8',height:1.7,body:'man',keys});
const quad=(x0,z0,x1,z1,y)=>[x0,y,z0,x1,y,z0,x1,y,z1,x0,y,z0,x1,y,z1,x0,y,z1];
const near=(a,b,e=1e-6)=>assert(Math.abs(a-b)<=e,a+' vs '+b);

test('document rules',()=>{
 const doc={...S.empty(),actors:[actor('a',key(0,0),key(2,1,0,0,{look:'b'})),actor('b',key(0,3))]};S.validate(doc);
 const bad=f=>{const d=JSON.parse(JSON.stringify(doc));f(d);assert.throws(()=>S.validate(d));};
 bad(d=>d.schema='x');bad(d=>d.scale.units=0);bad(d=>d.actors[0].keys[1].t=0);bad(d=>d.actors[0].keys[1].look='zzz');bad(d=>d.actors[0].keys[1].look='a');
 bad(d=>d.actors[1].id='a');bad(d=>d.actors[0].keys=[]);bad(d=>d.actors[0].keys[0].position[0]=null);bad(d=>d.actors[0].keys[0].act='fly');
 S.removeActor(doc,'b');assert.equal(doc.actors[0].keys[1].look,null);S.validate(doc);
});
test('a walk starts and ends at its keys, is continuous and never goes back',()=>{
 const a=actor('a',key(0,0),key(4,6));near(S.track(a.keys,0).position[0],0);near(S.track(a.keys,4).position[0],6);
 let last=-1;for(let t=0;t<=4;t+=.02){const x=S.track(a.keys,t).position[0];assert(x>=last-1e-9&&x-last<.06+1);last=x;}
 assert.equal(S.track(a.keys,2).act,'walk');assert.equal(S.track(a.keys,5).act,'stand');near(S.track(a.keys,-1).position[0],0);
 near(S.track(a.keys,0).walk,0);near(S.track(a.keys,2).walk,1);
 for(const d of [.1,.5,3])for(const s of [0,d])near(S.travel(d,s),s?1:0);
 assert.equal(S.track([key(0,0),key(2,.02)],1).act,'stand');
});
test('facing: along the walk, then at the person looked at, turning the short way',()=>{
 const a=actor('a',key(0,0),key(2,4,0,0,{look:'b'})),resolve=()=>[4,0,5];
 near(S.heading(a,1,resolve),Math.PI/2);near(S.heading(a,3,resolve),0,1e-6);
 const turn=S.heading(a,2,resolve);assert(turn>0&&turn<Math.PI/2);
 near(S.heading(actor('b',key(0,0,0,0,{yaw:90})),0),Math.PI/2);
 const back=actor('c',key(0,0),key(2,0,0,4));near(S.heading(back,5),0);
});
test('a standing foot does not slide',()=>{
 const L=.7,stride=2*L,world=p=>{const f=S.foot(p,-1);return {x:p*stride+f.forward*stride/2*1,f};};
 // stance lasts half a stride: the body moves L while the foot goes from +L/2 to -L/2
 const xs=[];for(let p=0;p<.5;p+=.05)xs.push(p*stride+S.foot(p,-1).forward*L);
 for(const x of xs)near(x,xs[0],1e-9);
 for(let p=.5;p<1;p+=.05)assert(!S.foot(p,-1).stance);assert(S.foot(.75,-1).lift>.9);
 assert(S.foot(.1,-1).stance!==S.foot(.1,1).stance);
});
test('dragging at a time moves the key there or adds one',()=>{
 const a=actor('a',key(0,0,0,0,{act:'sit'}));S.blockAt(a,0,[1,0,0]);assert.equal(a.keys.length,1);near(a.keys[0].position[0],1);
 const k=S.blockAt(a,3,[5,0,0]);assert.equal(a.keys.length,2);assert.equal(k.act,'stand');S.blockAt(a,1.52,[2,0,0]);assert.deepEqual(a.keys.map(x=>x.t),[0,1.5,3]);
 assert.equal(S.retime(a,a.keys[1],9),2.9);assert.equal(S.retime(a,a.keys[1],-3),.1);S.validate({...S.empty(),actors:[a]});
 near(S.legSpeed(a,2,2),3/2.9/2);assert.equal(S.endTime({actors:[a],props:[]}),3);assert.equal(S.endTime({actors:[],props:[]}),0);
});
test('ground: nearest surface, steps, flipped faces, walls ignored, nothing outside',()=>{
 const wall=[0,0,0,0,3,0,0,0,1],flip=quad(-5,-5,5,5,0),table=quad(1,-1,2,1,.75),step=quad(3,-1,5,1,.17);
 const down=[];for(let i=0;i<flip.length;i+=9)down.push(...flip.slice(i,i+3),...flip.slice(i+6,i+9),...flip.slice(i+3,i+6));
 const g=new S.Ground(Float32Array.from([...wall,...down,...table,...step]));
 near(g.nearest(0,0,.1,1),0);near(g.nearest(1.5,0,0,1),0);near(g.nearest(1.5,0,.7,1),.75);near(g.nearest(4,0,.15,.5),.17);
 assert.equal(g.nearest(9,0,0,1),null);assert.equal(g.nearest(0,0,4,1),null);assert.equal(new S.Ground([]).nearest(0,0,0,9),null);
});
test('ground agrees with a direct triangle test on a bumpy field',()=>{
 const n=40,h=(i,j)=>Math.sin(i*.3)*.4+Math.cos(j*.2)*.3,T=[];
 for(let i=0;i<n;i++)for(let j=0;j<n;j++)T.push(i,h(i,j),j,i+1,h(i+1,j),j,i+1,h(i+1,j+1),j+1,i,h(i,j),j,i+1,h(i+1,j+1),j+1,i,h(i,j+1),j+1);
 const g=new S.Ground(T);for(let k=0;k<200;k++){const x=(k*7.31)%n,z=(k*3.77)%n;assert.equal(g.heights(x,z).length>0,true);near(g.heights(x,z)[0],h(x,z),.2);}
});
test('sitting finds the chair from the floor or from its top',()=>{
 const g=new S.Ground([...quad(-5,-5,5,5,0),...quad(-.25,-.25,.25,.25,.45)]);
 assert.deepEqual(g.seat(0,0,0,0,1),{seat:.45,floor:0});assert.deepEqual(g.seat(0,.45,0,0,1),{seat:.45,floor:0});assert.deepEqual(g.seat(3,0,0,0,1),{seat:.45,floor:0});
});
test('leg reach puts the foot where asked',()=>{
 for(const [f,d] of [[0,.8],[.3,.75],[-.3,.7],[.5,.2]]){const r=S.reach(f,d,.43,.43),x=Math.sin(r.hip)*.43+Math.sin(r.hip-r.knee)*.43,y=Math.cos(r.hip)*.43+Math.cos(r.hip-r.knee)*.43;near(x,f,1e-6);near(y,d,1e-6);}
});
test('a new model version reports moved and missing floors',()=>{
 const doc={...S.empty(),actors:[actor('a',key(0,0),key(1,1,.5),key(2,50))]},r=S.recheck(doc,new S.Ground(quad(-5,-5,5,5,0)));
 assert.deepEqual(r.map(x=>[x.key.t,x.y]),[[1,0],[2,null]]);
});

const cam=(id,more={})=>({id,name:id,keys:[],follow:null,...more});
test('v2 plays are upgraded and keep their actors',()=>{
 const old={schema:'pooh.previs.v2',scale:{units:1,calibrated:true},hide_animated:false,checked_version:'v',actors:[actor('a',key(0,0))]},doc=S.migrate(old);
 S.validate(doc);assert.equal(doc.actors.length,1);assert.deepEqual(doc.cameras,[]);assert.equal(doc.scale.calibrated,true);
});
test('cuts choose the camera, can move, and always start at zero',()=>{
 const d={...S.empty(),cameras:[cam('x'),cam('y')]};assert.equal(S.program(d,1),null);
 S.cutAt(d,2,'y');assert.deepEqual(d.cuts,[{t:0,camera:'x'},{t:2,camera:'y'}]);S.validate(d);
 assert.equal(S.program(d,1.9),'x');assert.equal(S.program(d,2),'y');S.cutAt(d,2,'x');assert.equal(d.cuts.length,2);assert.equal(S.program(d,2),'x');S.cutAt(d,4,'y');
 assert.equal(S.moveCut(d,1,9),3.9);assert.equal(S.moveCut(d,0,3),0);S.removeCut(d,0);assert.equal(d.cuts[0].t,0);S.validate(d);
 S.removeCamera(d,'x');assert(d.cuts.every(c=>c.camera==='y'));S.validate(d);assert.equal(S.filmEnd({...d,length:7}),7);
});
test('follow framing: the chosen size fills the picture at any lens, and moves with the actor',()=>{
 const sub=(x)=>({position:[x,0,0],height:1.7,yaw:0});
 for(const [size,s] of Object.entries(S.SIZES))for(const focal of [24,85]){if(size==='over')continue;
  const fov=2*Math.atan(18/focal/(16/9))*180/Math.PI,f={...S.newFollow('follow','a',30),size,focal},p=S.followPose(f,sub(0),null,1,fov),d=Math.hypot(...p.position.map((v,i)=>v-p.target[i]));
  near(2*d*Math.tan(fov*Math.PI/360),s.frame,1e-6);
  const q=S.followPose(f,sub(5),null,1,fov);near(q.position[0]-p.position[0],5);near(q.target[0]-p.target[0],5);}
 const f={...S.newFollow('follow','a'),size:'over'},o=S.followPose(f,sub(0),{position:[0,0,3],height:1.7,yaw:0},1,30);assert(o.position[2]>3.5&&Math.abs(o.position[0])>.3);
 const twice=S.followPose(S.newFollow('follow','a'),{position:[0,0,0],height:3.4,yaw:0},null,2,40),once=S.followPose(S.newFollow('follow','a'),sub(0),null,1,40);near(twice.position[2],2*once.position[2],1e-6);
});
test('removing an actor frees the cameras that used them',()=>{
 const d={...S.empty(),actors:[actor('a',key(0,0)),actor('b',key(0,1))],cameras:[cam('x',{follow:S.newFollow('follow','a')}),cam('y',{follow:{...S.newFollow('follow','b'),over:'a'}})]};
 S.validate(d);S.removeActor(d,'a');assert.equal(d.cameras[0].follow,null);assert.equal(d.cameras[1].follow.over,null);S.validate(d);
});

test('v3 plays are upgraded with a body type',()=>{const a=actor('a',key(0,0));delete a.body;const d=S.migrate({...S.empty(),schema:'pooh.previs.v3',actors:[a]});S.validate(d);assert.equal(d.actors[0].body,'man');assert.deepEqual(d.crowds,[]);});
test('a key in the middle of a walk is walked through at an even speed, without a jump in the steps',()=>{
 const a=actor('a',key(0,0),key(3,4),key(6,8)),v=t=>(S.track(a.keys,t+.01).position[0]-S.track(a.keys,t-.01).position[0])/.02;
 assert(v(2.9)>1.2&&v(3.05)>1.2&&v(3)>1.2);near(S.track(a.keys,3).position[0],4,1e-6);near(S.track(a.keys,6).position[0],8);
 near(S.track(a.keys,2.999).strides,S.track(a.keys,3.001).strides,.01);assert.equal(S.track(a.keys,3).act,'walk');
 const stop=actor('b',key(0,0),key(3,4,0,0,{act:'wave'}),key(6,8));assert(Math.abs((S.track(stop.keys,3.01).position[0]-4)/.01)<.2);
 const wait=actor('c',key(0,0),key(3,4),key(5,4),key(8,8));assert(S.track(wait.keys,2.99).walk<.1);assert.equal(S.track(wait.keys,4).act,'stand');
 const turn=actor('d',key(0,0),key(2,3),key(4,3,0,3));near(S.heading(turn,1),Math.PI/2,1e-6);near(S.heading(turn,3),0,1e-6);
});
test('a drawn line becomes a few keys at walking pace',()=>{
 const pts=[];for(let i=0;i<=40;i++)pts.push([i*.1,0,.02*Math.sin(i)]);for(let i=1;i<=30;i++)pts.push([4,0,i*.1]);
 const k=S.walkKeys(pts,2);assert.equal(k.length,3,JSON.stringify(k));assert.equal(k[0].t,2);near((k[2].t-2),7/1.35,.1);
 for(let i=1;i<k.length;i++)assert(k[i].t>k[i-1].t);assert.equal(S.walkKeys([[0,0,0],[500,0,0]],0).length,1);
 const scaled=S.walkKeys([[0,0,0],[2,0,0]],0,2);near(scaled[1].t,1/1.35,.01);
});
test('crowds are repeatable, centred, and stay within spacing',()=>{
 const c={id:'g',name:'g',position:[10,0,5],yaw:0,rows:3,cols:5,spacing:1.2,jitter:.5,seed:3,act:'mix',body:'mix',color:null};
 S.validate({...S.empty(),crowds:[c]});const a=S.members(c),b=S.members(c);assert.deepEqual(a,b);assert.equal(a.length,15);assert.notDeepEqual(a,S.members({...c,seed:4}));
 near(a.reduce((s,m)=>s+m.x,0)/15,10,.3);for(let i=0;i<15;i++)for(let j=0;j<i;j++)assert(Math.hypot(a[i].x-a[j].x,a[i].z-a[j].z)>.5);
 const flat=S.members({...c,jitter:0,yaw:90});near(flat[0].x-flat[5].x,1.2,1e-6);for(const m of a)assert(S.ACTS.includes(m.act)&&S.BODIES.includes(m.body));
 assert.throws(()=>S.validate({...S.empty(),crowds:[{...c,rows:20,cols:20},{...c,id:'h'}]}));
});
test('every act has a name in both languages',()=>{for(const l of ['zh','en'])assert.deepEqual(Object.keys(S.ACT_NAMES[l]).sort(),[...S.ACTS].sort());});

test('v4 plays gain free hands',()=>{const a=actor('a',key(0,0,0,0,{act:'phone'}));delete a.keys[0].hands;const d=S.migrate({...S.empty(),schema:'pooh.previs.v4',actors:[a]});S.validate(d);assert.equal(d.actors[0].keys[0].hands,null);assert.equal(d.actors[0].keys[0].act,'phone');});

test('props: rules, movement and letting go when the holder leaves',()=>{
 const prop=(more={})=>({id:'p',name:'cat',parts:[{shape:'box',size:[.2,.2,.4],at:[0,.2,0],rot:[0,0,0],color:'#aa8866'}],keys:[{t:0,position:[0,0,0],yaw:90},{t:4,position:[0,0,6],yaw:45}],held:null,...more}),d={...S.empty(),actors:[actor('a',key(0,0))],props:[prop({held:{actor:'a',hand:'left'}})]};S.validate(d);
 for(const bad of [{parts:[]},{held:{actor:'x',hand:'left'}},{keys:[]},{id:'a'},{parts:[{...prop().parts[0],size:[99,1,1]}]}])assert.throws(()=>S.validate({...d,props:[prop(bad)]}));
 const p=prop();near(S.propAt(p,0).yaw,Math.PI/2);near(S.propAt(p,2).yaw,0);near(S.propAt(p,9).yaw,Math.PI/4);near(S.propAt(p,4).position[2],6);assert.equal(S.endTime({actors:[],props:[p]}),4);
 S.removeActor(d,'a');assert.equal(d.props[0].held,null);S.validate(S.migrate({...S.empty(),schema:'pooh.previs.v5',props:undefined,actors:[]}));
});

test('eyes: the view is averaged, so a head turns instead of jumping',()=>{
 const eyes=t=>({position:[t,1.6,0],dir:t<2?[0,0,1]:[1,0,0]}),d=t=>{const p=S.povPose(eyes,t);return p.target.map((v,i)=>(v-p.position[i])/2);};
 near(d(1)[2],1);near(d(3)[0],1);const m=d(2);assert(m[0]>.2&&m[2]>.2);near(S.povPose(eyes,1).position[0],1,1e-6);near(Math.hypot(...d(2)),1);
});

test('eyes: a half turn is even and takes the short way',()=>{
 const eyes=t=>({position:[0,1.6,0],dir:t<2?[Math.sin(3),0,Math.cos(3)]:[Math.sin(-1),0,Math.cos(-1)]});let last=null,most=0;
 for(let t=1;t<3;t+=.05){const p=S.povPose(eyes,t),y=Math.atan2(p.target[0]-p.position[0],p.target[2]-p.position[2]);if(last!==null)most=Math.max(most,Math.abs(Math.atan2(Math.sin(y-last),Math.cos(y-last))));last=y;}
 assert(most<.45,most);near(last,-1,1e-6);
});

test('people already in the set: where they are and which way they go between samples',()=>{
 const s=[];for(let i=0;i<=40;i++)s.push({position:[i<10?0:(i-10)*.12,0,0],height:1.7});const f=S.path(s,.1);near(f(0).yaw,Math.PI/2);near(f(2).position[0],1.2);near(f(2.05).position[0],1.26,1e-6);near(f(99).position[0],3.6);near(f(3).yaw,Math.PI/2);
 assert.equal(S.path([{position:[1,0,2],height:1}],.1)(5).yaw,null);
 const back=S.path([...Array(20)].map((_,i)=>({position:[0,0,-i*.1],height:1.7})),.1);near(Math.abs(back(1).yaw),Math.PI,1e-6);
});

test('a face says more than a drift, and eyes are followed',()=>{
 const f=S.path([...Array(10)].map((_,i)=>({position:[i,0,0],height:1.7,face:0,eye:[i,1.6,.1]})),.1);near(f(.5).yaw,0);near(f(.45).eye[0],4.5);assert.equal(S.path([{position:[0,0,0],height:1,face:null,eye:null}],.1)(0).eye,null);
});
test('the original video splits into its own shots at camera jumps; tracking noise does not',()=>{
 const q0=[0,0,0,1],turn=a=>[0,Math.sin(a/2),0,Math.cos(a/2)],f=(time,x,q=q0)=>({time,position:[x,1.6,0],quaternion:q,fov:50});
 const frames=[];for(let i=0;i<=40;i++)frames.push(f(i*.1,i*.01));          // a slow dolly, 0–4 s
 for(let i=41;i<=80;i++)frames.push(f(i*.1,5,turn(Math.PI/2)));             // cut at 4.1 s: another place, turned
 for(let i=81;i<=100;i++)frames.push(f(i*.1,5,turn(Math.PI/2+i*.002)));      // a slow pan, no cut
 const s=S.sourceShots(frames.slice().reverse(),1);
 assert.deepEqual(s.map(x=>x.start),[0,4.1]);assert.equal(s[0].frames.length,41);assert.equal(s[1].frames.length,60);
 // in a scene of 0.1 units per metre, a 0.3-unit jump is 3 m: a cut; at 1 unit per metre it is not
 const small=[f(0,0),f(.1,0),f(.2,0),f(.3,0),f(.4,.3),f(.5,.3),f(.6,.3)];assert.equal(S.sourceShots(small,.1).length,2);assert.equal(S.sourceShots(small,1).length,1);
 // a jump right after a cut (under 0.3 s) stays in that shot; at most max shots
 const noisy=[f(0,0),f(.1,0),f(.2,0),f(.3,0),f(.4,9),f(.5,0),f(.6,0)];assert.deepEqual(S.sourceShots(noisy,1).map(x=>x.start),[0,.4]);
 const many=[];for(let i=0;i<30;i++)for(let j=0;j<4;j++)many.push(f(i*.4+j*.1,i*10));assert.equal(S.sourceShots(many,1,24).length,24);
 // a fast tracking shot (0.6 m between pictures) is one shot
 const run=[];for(let i=0;i<100;i++)run.push(f(i*.04,i*.6+(i%3)*.05));assert.equal(S.sourceShots(run,1).length,1);
 assert.deepEqual(S.sourceShots([],1),[]);
});

test('auto tiers follow projected shot height, action and explicit overrides',()=>{
 const pose={position:[0,1,10],quaternion:[0,0,0,1],fov:60};
 const at=z=>S.frameFraction([0,0,z],1.7,pose);
 assert.equal(S.representation('auto','stand',false,at(8)),'full');
 assert.equal(S.representation('auto','walk',false,at(-20)),'two');
 assert.equal(S.representation(undefined,'stand',true,at(-20)),'one');
 assert.equal(S.representation('auto','wave',true,at(-20)),'full');
 assert.equal(S.representation('one','wave',false,at(8)),'one');
 assert.equal(S.representation('auto','stand',false,.35),'full');
 assert.equal(S.representation('auto','mix',true,.12),'one');
 // Translate both camera and person, then turn the camera 90 degrees toward negative X.
 assert.ok(Math.abs(S.frameFraction([-10,0,4],1.7,{...pose,position:[0,1,4],quaternion:[0,Math.SQRT1_2,0,Math.SQRT1_2]})-at(0))<1e-9);
 const selected=new Map();
 assert.equal(S.exportTier(selected,'actor','two'),'two');
 assert.equal(S.exportTier(selected,'actor','full'),'two');
 assert.equal(S.exportTier(null,'actor','full'),'full');
});
