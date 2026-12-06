const assert=require('assert'),fs=require('fs'),path=require('path'),vm=require('vm'),test=require('node:test');
const web=path.resolve(__dirname,'../src/spatial_harness/app/web');for(const f of ['previs-stage-core.js','previs-review-core.js','previs-director-core.js'])vm.runInThisContext(fs.readFileSync(path.join(web,f),'utf8'));
const S=globalThis.PoohPrevisStage,R=globalThis.PoohReview,D=globalThis.PoohDirector;
const person=(id,x,z,yaw=0)=>({id,name:id,position:[x,0,z],height:1.7,size:1.7,yaw}),pose=(p,q=[0,0,0,1],fov=40)=>({position:p,quaternion:q,fov});
test('a face in the middle is found with its side, size and place',()=>{
 const [a]=R.measure(pose([0,1.564,3]),[person('a',0,0,0)],16/9);assert.equal(a.seen_from,'front');assert.equal(a.x,.5);assert.equal(a.y,.5);assert(a.head>.1&&a.head<.13,a.head);
 for(const [yaw,side] of [[Math.PI/4,'three-quarter'],[Math.PI/2,'profile'],[-Math.PI/2,'profile'],[2.2,'three-quarter back'],[Math.PI,'back']])assert.equal(R.measure(pose([0,1.5,3]),[person('a',0,0,yaw)],16/9)[0].seen_from,side);
 const right=R.measure(pose([0,1.5,3]),[person('a',.6,0)],16/9)[0];assert(right.x>.6);
 const high=R.measure(pose([0,1.0,3]),[person('a',0,0)],16/9)[0];assert(high.y<.45);
});
test('people behind the camera or far outside are left out; nearest first; hidden ones say by what',()=>{
 const r=R.measure(pose([0,1.5,3]),[person('far',0,-2),person('behind',0,6),person('aside',9,0),person('near',.2,1.5)],16/9,(p,q)=>q[2]<-1?'wall':null);
 assert.deepEqual(r.map(x=>x.id),['near','far']);assert(r[0].head>r[1].head);assert.equal(r[1].hidden_by,'wall');assert.equal(r[0].hidden_by,undefined);
 // looking along +X: yaw −90°
 const q=[0,-Math.SQRT1_2,0,Math.SQRT1_2];assert.equal(R.measure(pose([-3,1.564,0],q),[person('a',0,0,-Math.PI/2)],16/9)[0].x,.5);
});
test('empty share and shot list',()=>{
 assert.equal(R.empty(Uint8ClampedArray.from([27,27,32,255,200,200,200,255])),.5);
 const cam=id=>({id,name:id,keys:[],follow:null}),doc={...S.empty(),length:6,cameras:[cam('x'),cam('y')],cuts:[{t:0,camera:'x'},{t:2,camera:'y'},{t:4,camera:'x'}]},s=R.shots(S,doc);
 assert.deepEqual(s.map(v=>[v.n,v.camera,v.start,v.end]),[[1,'x',0,2],[2,'y',2,4],[3,'x',4,6]]);assert(s.every(v=>v.times.every(t=>t>v.start&&t<v.end)));
 assert.deepEqual(R.shots(S,doc,new Set(['y'])).map(v=>v.n),[2]);assert.equal(R.shots(S,doc,null,2).length,2);assert.equal(R.shots(S,{...doc,cuts:[]}).length,1);assert.deepEqual(R.shots(S,S.empty()),[]);
});
test('review replies: ok needs no ops, notes are kept short',()=>{
 const r=D.parse('{"kind":"ok","message":"fine","notes":["a","'+'b'.repeat(900)+'",5]}');assert.equal(r.kind,'ok');assert.deepEqual(r.ops,[]);assert.equal(r.notes.length,2);assert(r.notes[1].text.length<=300);
 assert.deepEqual(D.parse('{"kind":"plan","message":"x","ops":[{"op":"length","seconds":4}]}').notes,[]);
});

test('a fix that measures worse is named; a better one is not',()=>{
 const p=(name,head,x,seen_from,more={})=>({id:name,name,head,x,y:.4,seen_from,depth:2,...more}),shot=(camera,empty,...people)=>({camera,frames:[{empty,people}]});
 const over=shot('o',.6,p('a',.44,.33,'back'),p('b',.22,.5,'front')),overFixed=shot('o',.5,p('a',.25,.1,'back'),p('b',.24,.55,'three-quarter'));
 const wide=shot('w',0,p('a',.09,.4,'profile'),p('b',.08,.6,'front')),wideBad=shot('w',.25,p('a',.1,.5,'back'),p('b',.08,.48,'front'));
 assert.deepEqual(R.worse([over,wide],[overFixed,wideBad]),['w']);assert.deepEqual(R.worse([over,wide],[over,wide]),[]);assert.deepEqual(R.worse([wide],[overFixed]),[]);
 assert(R.score(shot('x',0,p('a',.2,.5,'front',{hidden_by:'wall'})).frames[0])<R.score(shot('x',0,p('a',.2,.5,'front')).frames[0]));
});

test('notes can point at a spot in a picture; nonsense is dropped',()=>{
 const r=D.parse(JSON.stringify({kind:'ok',message:'x',notes:[{shot:2,at:'end',x:.4,y:.6,r:9,text:'手垂着'},{shot:1,text:'a'},{shot:0,x:.5,y:.5,text:'b'},{shot:2,x:7,y:.1,text:'c'},{text:''},null]}));
 assert.deepEqual(r.notes[0],{text:'手垂着',shot:2,at:'end',x:.4,y:.6,r:.4});assert.equal(r.notes[1].at,'middle');assert.equal(r.notes[2].shot,undefined);assert.equal(r.notes[3].x,undefined);assert.equal(r.notes.length,4);
});
test('a review fix keeps what the person changed meanwhile',()=>{
 const cam=(id,n)=>({id,name:id,keys:[{t:n}],follow:null}),before={cameras:[cam('a',0),cam('b',0)],actors:[],crowds:[],props:[],cuts:[{t:0,camera:'a'}],length:5},now=JSON.parse(JSON.stringify(before));now.cameras[0].keys[0].t=1;
 const s=D.spare([{op:'camera_set',camera:'a'},{op:'camera_set',camera:'b'},{op:'cuts',list:[]}],before,now);assert.deepEqual(s.ops.map(o=>o.camera||o.op),['b','cuts']);assert.deepEqual(s.names,['a']);assert.equal(s.left,1);
 now.cuts=[];assert.deepEqual(D.spare([{op:'cuts',list:[]}],before,now).ops,[]);assert.equal(D.spare([{op:'camera_set',camera:'b'}],before,before).left,0);
});
