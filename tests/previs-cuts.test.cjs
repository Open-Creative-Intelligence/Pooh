const assert=require('assert'),fs=require('fs'),path=require('path'),vm=require('vm'),test=require('node:test');
vm.runInThisContext(fs.readFileSync(path.resolve(__dirname,'../src/spatial_harness/app/web/previs-cuts-core.js'),'utf8'));const K=globalThis.PoohCuts;
const cuts=()=>[{t:0,camera:'a'},{t:3,camera:'b'},{t:5,camera:'a'}];
test('shots are spans of one clock; a split keeps the camera and refuses to make slivers',()=>{
 assert.deepEqual(K.blocks(cuts(),8).map(b=>[b.start,b.end]),[[0,3],[3,5],[5,8]]);const c=cuts();assert.equal(K.split(c,8,4.04),2);assert.deepEqual(c.map(x=>[x.t,x.camera]),[[0,'a'],[3,'b'],[4,'b'],[5,'a']]);
 for(const t of [3,3.02,4.99,0,8])assert.equal(K.split(cuts(),8,t),-1);assert.equal(K.split([],8,4),-1);
});
test('removing a shot gives its time to the one before, the first one to the next; the only one stays',()=>{
 const c=cuts();assert(K.remove(c,1));assert.deepEqual(c.map(x=>x.t),[0,5]);const d=cuts();K.remove(d,0);assert.deepEqual(d.map(x=>[x.t,x.camera]),[[0,'b'],[5,'a']]);const one=[{t:0,camera:'a'}];assert.equal(K.remove(one,0),false);assert.equal(one.length,1);assert.equal(K.remove(cuts(),9),false);
});
test('an edge stays between its neighbours and the end of the film between the last cut and the limit',()=>{
 assert.equal(K.clampEdge(cuts(),1,9,60),4.9);assert.equal(K.clampEdge(cuts(),1,-1,60),.1);assert.equal(K.clampEdge(cuts(),3,1,60),5.1);assert.equal(K.clampEdge(cuts(),3,99,60),60);
});
test('snapping takes the nearest point in reach only',()=>{assert.equal(K.snap(3.1,[3,3.15,8],.2),3.15);assert.equal(K.snap(3.1,[4],.2),3.1);assert.equal(K.snap(3.1,[3],0),3.1);});
test('the same camera is not a swap',()=>{const c=cuts();assert.equal(K.replace(c,1,'b'),false);assert.equal(K.replace(c,1,'z'),true);assert.equal(c[1].camera,'z');});
test('zoom keeps the time under the pointer and the limits; panning stops at both ends',()=>{
 const z=K.zoom([0,12],.5,6,12);assert.deepEqual(z,[3,9]);assert.deepEqual(K.zoom([3,9],9,4,12),[0,12]);const s=K.zoom([0,12],.001,11.9,12);assert(Math.abs(s[1]-s[0]-1)<1e-9&&s[1]<=12);assert.deepEqual(K.pan([3,9],99,12),[6,12]);assert.deepEqual(K.pan([3,9],-99,12),[0,6]);
});
test('the ruler keeps its marks readable and the sound keeps its loudest samples',()=>{
 const r=K.ticks(0,12,800);assert(r.times.length<=12&&r.times[0]===0&&r.step>=1);assert.equal(K.ticks(4,5,800).step,.1);const p=K.peaks(Float32Array.from({length:400},(_,i)=>i===200?-.9:.1),4);assert(Math.abs(p[2]-.9)<1e-6&&Math.abs(p[0]-.1)<1e-6);
});
