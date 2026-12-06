const assert=require('assert'),fs=require('fs'),path=require('path'),vm=require('vm'),test=require('node:test');
vm.runInThisContext(fs.readFileSync(path.resolve(__dirname,'../src/spatial_harness/app/web/previs-rules-core.js'),'utf8'));const R=globalThis.PoohRules;
const where={a:[-.5,0,0],b:[.5,0,0]},at=id=>where[id]?{name:id,position:where[id]}:null,P=(id,head=.2,x=.5,y=.35)=>({id,name:id,head,x,y});
const shot=(n,position,people,more={})=>({n,camera:'c'+n,name:'',start:(n-1)*3,end:n*3,mode:null,self:null,frames:[.02,1.5,2.95].map(t=>({t:(n-1)*3+t,position,target:[0,1.5,0],focal:40,people})),...more});
const run=(shots,o={})=>R.check(shots,{at,lang:'en',...o});
test('crossing the line is found; staying on one side, a neutral shot or asking for it is not',()=>{
 const two=[P('a',.2,.4),P('b',.2,.6)],front=shot(1,[1,1.5,3],two);
 assert.match(run([front,shot(2,[-1,1.5,-3],two)]).hard[0],/crosses the line/);assert.deepEqual(run([front,shot(2,[-2.5,1.5,2],two)]).hard,[]);
 assert.deepEqual(run([front,shot(2,[4,1.5,.1],two),shot(3,[-1,1.5,-3],two)]).hard.filter(x=>/line/.test(x)),[]);assert.deepEqual(run([front,shot(2,[-1,1.5,-3],two)],{allow:'这里越轴'}).hard,[]);
 // singles count too, though only one of them is in each picture
 assert.match(run([shot(1,[1,1.5,3],[P('a')]),shot(2,[-1,1.5,-3],[P('b')])]).hard[0],/crosses the line/);
});
test('almost the same picture twice is a jump; a new size or angle is not',()=>{
 const a=shot(1,[0,1.5,3],[P('a',.2)]);assert.match(run([a,shot(2,[.4,1.5,3],[P('a',.22)])]).hard[0],/reads as a jump/);assert.deepEqual(run([a,shot(2,[.2,1.5,1.5],[P('a',.4)])]).hard,[]);assert.deepEqual(run([a,shot(2,[3,1.5,1],[P('a',.2)])]).hard,[]);
});
test('a point of view must show what the original video says the person looks at',()=>{
 const frames=(p,t=1)=>[{t,position:[-.5,1.5,0],target:[1,1.5,0],focal:28,people:p}],pov=p=>[{...shot(1,[0,0,0],[]),mode:'pov',self:'a',selfName:'A',frames:frames(p)}],watched=[{t:1,people:[{who:'a',looks_at:'b'}]}];
 assert.match(run(pov([]),{watched}).hard[0],/looking at b/);assert.deepEqual(run(pov([P('b')]),{watched}),{hard:[],soft:[]});assert.equal(run(pov([P('b',.2,.95)]),{watched}).soft.length,1);
 assert.deepEqual(run(pov([]),{watched:[{t:1,people:[{who:'a',looks_at:null}]}]}).hard,[]);assert.deepEqual(run(pov([]),{watched:[{t:1,people:[{who:'a',looks_at:'the phone in his hand'}]}]}).hard,[]);
});
test('short and fast shots are found; shots the draft did not make are left alone',()=>{
 const s=shot(2,[0,1.5,3],[P('b')],{end:3.5}),quick=[shot(1,[2,1.5,2],[P('a')]),s];assert.match(run(quick).hard[0],/too short/);assert.deepEqual(run(quick,{allow:'快切'}).hard,[]);assert.deepEqual(run(quick,{changed:()=>false}),{hard:[],soft:[]});
 const f=shot(1,[0,1.5,3],[P('a')]);f.frames[1].position=[12,1.5,3];assert(run([f]).hard.some(x=>/too fast/.test(x)));
});
test('a head outside the picture, however large, is neither seen nor a lead',()=>{
 const watched=[{t:1,people:[{who:'a',looks_at:'b'}]}],pov={...shot(1,[0,0,0],[]),mode:'pov',self:'a',selfName:'A',frames:[{t:1,position:[-.5,1.5,0],target:[-.5,1.5,9],focal:28,people:[P('b',4.3,-1.2)]}]};assert.match(run([pov],{watched}).hard[0],/looking at b/);
 const two=[P('a',.2,.4),P('b',.2,.6),P('c',2.8,1.4)];assert.match(run([shot(1,[1,1.5,3],two),shot(2,[-1,1.5,-3],two)]).hard[0],/between a and b/);
});
test('headroom is checked through the whole shot, for shots the agent framed, but not in close-ups',()=>{
 const s=shot(1,[0,1.5,3],[P('a',.2,.5,.35)]);s.frames[0].people=[P('a',.22,.3,.1)];assert.match(run([s]).hard[0],/top of the head of a/);assert.deepEqual(run([s],{made:()=>false}).hard,[]);assert.deepEqual(run([s],{allow:'给个特写'}).hard,[]);
 s.frames[0].people=[P('a',.5,.3,.1)];assert.deepEqual(run([s]).hard,[]);
});
test('a point of view too close to a face gets a wider lens, never a longer one',()=>{
 assert.equal(R.widen(35,[1.2,1.2,1.2,1.2]),22);assert.equal(R.widen(28,[.3,.4,.5]),28);assert.equal(R.widen(35,[4,4,4]),18);assert.equal(R.widen(16,[2,2,2]),16);assert.equal(R.widen(35,[.5,.5,.5,.5,.5,.5,.5,4]),35);
});
