const fs=require('node:fs'),vm=require('node:vm'),assert=require('node:assert/strict');
const ctx={};vm.createContext(ctx);vm.runInContext(fs.readFileSync(__dirname+'/../src/spatial_harness/app/web/previs-core.js','utf8'),ctx);const P=ctx.SpatialPrevis;
const keys=[{time:0,position:[0,0,0],yaw:350},{time:8,position:[2,0,0],yaw:10}];
assert.equal(P.actorAt(keys,4).position[0],1);assert.equal(P.actorAt(keys,4).yaw,360);assert.equal(P.actorAt(keys,-1).yaw,350);assert.equal(P.actorAt(keys,99).yaw,10);
const plan={schema_version:'spatial.previs.v1',characters:[],shots:[{name:'Hold',duration:8,tracks:[],keys:[{time:0,position:[0,2,10],target:[0,0,0],fov:45},{time:8,position:[0,2,10],target:[0,0,0],fov:45}]}]};
assert.equal(P.validate(plan).shots.length,1);plan.shots[0].tracks=[{character_id:'missing',keys}];assert.throws(()=>P.validate(plan));plan.shots[0].tracks=[];plan.shots[0].keys[1].time=0;assert.throws(()=>P.validate(plan));console.log('Previs interpolation, shortest heading, clamping and validation passed');
