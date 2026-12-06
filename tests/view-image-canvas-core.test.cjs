const assert=require('node:assert/strict');
const vm=require('node:vm'),fs=require('node:fs'),ctx={};vm.createContext(ctx);vm.runInContext(fs.readFileSync(__dirname+'/../src/spatial_harness/app/web/view-image-canvas-core.js','utf8'),ctx);const C=ctx.PoohImageCanvasCore;
const plain=v=>JSON.parse(JSON.stringify(v));
(async()=>{
 const pose={position:[1,2,3],quaternion:[0,0,0,1],fov:35},f=C.freeze(pose,1.25,16/9);pose.position[0]=99;assert.equal(f.pose.position[0],1);
 const doc={cameras:[{id:'a'},{id:'b'},{id:'unused'}]};C.pin(doc,'b',3);C.pin(doc,'a',2);C.pin(doc,'unused',1);C.pin(doc,'a',1);assert.deepEqual(plain(C.selectedFrames(doc).map(f=>[f.camera,f.t])),[['a',1],['a',2],['b',3],['unused',1]]);
 const mark=doc.image_frames[0];C.movePin(doc,mark.id,4.1);assert.equal(mark.t,4.1);C.toggle(doc,mark.id,true);assert.equal(C.selectedFrames(doc).length,3);const saved=JSON.stringify(doc);C.removePin(doc,mark.id);assert.equal(doc.image_frames.length,3);assert.equal(JSON.parse(saved).image_frames.length,4);
 const a={purpose:'identity',person:'A',source_path:'frame.jpg',time_seconds:1},b={purpose:'expression',person:'A',source_path:'frame.jpg',time_seconds:2};
 let refs=C.mergeReferences([['one',[a]],['two',[a,b]]]);assert.equal(refs.length,2);assert.deepEqual(plain(refs[0].frames),['one','two']);refs[0].connected=false;assert.equal(C.forFrame(refs,'one').length,0);assert.equal(C.forFrame(refs,'two').length,1);refs=C.reorder(refs,refs[1].id,refs[0].id);assert.equal(refs[0].purpose,'expression');
 const graph=C.graph(refs,[{id:'one'},{id:'two'}],[{id:'out',frame:'two'}]);assert.equal(graph.nodes.length,7);assert.equal(graph.edges.filter(e=>e.reference).length,1);
 const frames=[{id:'1'},{id:'2'},{id:'3'}],calls=[];await C.prepareBatch(frames,async f=>({id:f.id,status:'reviewed',plan_sha256:'sha'+f.id}));assert.equal(calls.length,0,'Preparing must not generate');
 let active=0;await C.generateBatch(frames,{async generate(id,sha){assert.equal(active,0);active++;calls.push([id,sha]);},async wait(id){active--;return {id,status:id==='2'?'failed':'candidate_available',message:'test failure'};}});
 assert.deepEqual(calls,[['1','sha1'],['2','sha2'],['3','sha3']]);assert.deepEqual(frames.map(f=>f.status),['candidate_available','failed','candidate_available']);
 console.log('Image canvas: immutable frozen camera, cross-shot pins, reference connections/order/dedup and one-confirmation sequential queue passed');
})().catch(e=>{console.error(e);process.exitCode=1;});
