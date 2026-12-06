const fs=require('fs'),vm=require('vm'),assert=require('assert'),path=require('path');
const root=path.resolve(__dirname,'../src/spatial_harness/app/web');const ctx={console};ctx.globalThis=ctx;vm.runInNewContext(fs.readFileSync(root+'/vendor/three.min.js','utf8'),ctx);vm.runInNewContext(fs.readFileSync(root+'/studio-core.js','utf8'),ctx);const C=ctx.PoohStudioCore,T=ctx.THREE;
const a={position:[0,0,0],quaternion:[0,0,0,1],fov:40,time:0},b={position:[2,2,2],quaternion:[0,0,0,-1],fov:60,time:2};
let c=C.samplePath(T,[a,b],1);assert.equal(c.position[0],1);assert.equal(c.fov,50);assert(Math.abs(c.quaternion[3])>.9999);assert.equal(C.samplePath(T,[a,b],4).position[0],2);
assert.equal(C.pathFrames(T,[a,b],24).length,49);assert.throws(()=>C.pathFrames(T,[a]));
const camera=C.serializeCamera(a);assert.equal(camera.extrinsics.coordinateSystem,'rub');assert.equal(camera.intrinsics.width,1280);assert.equal(camera.intrinsics.cx,640);
const depth=C.encodeLogDepth(new Float32Array([0,1,10,100]));assert.equal(depth.pixels[0],0);assert.equal(depth.pixels[1],255);assert.equal(depth.pixels[3],1);assert.equal(depth.zMin,1);assert.equal(depth.zMax,100);assert.throws(()=>C.encodeLogDepth([0,0]));
const d=C.decodePackedDepth(new Uint8Array([255,255,255,255]),.1,100);assert.equal(d[0],0);
console.log('PASS studio camera interpolation, quaternion signs, intrinsics, path limits, log depth validity');
for(const kind of ['orbit','push','pull','truck','crane']){
 const start={id:'a',position:[0,2,10],quaternion:[0,0,0,1],fov:50,time:0};
 const path=C.presetPath(T,start,[0,2,0],kind,6,.5);
 assert.equal(path.length,61);assert.equal(path[60].time,6);
 assert.deepEqual(Array.from(path[0].position),start.position);
 assert.ok(path.every(C.validateCamera));assert.equal(path[60].fov,50);
 assert.notDeepEqual(Array.from(path[60].position),start.position);
 if(kind==='orbit')for(const c of path)assert.ok(Math.abs(new T.Vector3(...c.position).distanceTo(new T.Vector3(0,2,0))-10)<1e-8);
 if(kind==='push')assert.equal(path[60].position[2],7);
 assert.deepEqual(start.position,[0,2,10]);
}
assert.throws(()=>C.presetPath(T,a,[0,0,0],'unknown'));
console.log('PASS camera presets: fixed first frame, orbit radius, bounded dolly, unchanged input and duration');

// Shot keys curve through the poses with easing per segment, aim at the interpolated target and convert focal length to FOV.
{
 const key=(time,position,target,focal,ease='smooth')=>({id:'k'+time,name:'k',time,position,target,focal,ease,aspect:16/9,fov:C.verticalFov(focal,16/9),quaternion:C.aim(T,position,target),source:'authored'});
 const ks=[key(0,[0,1,5],[0,1,0],24),key(2,[4,1,4],[0,1,0],50,'linear'),key(4,[5,2,0],[1,1,0],85)];
 for(const k of ks){const s=C.shotSample(T,ks,k.time);assert(s.position.every((v,i)=>Math.abs(v-k.position[i])<1e-9),'passes through each key');assert(Math.abs(s.focal-k.focal)<1e-9);}
 const eased=C.shotSample(T,ks,.5),linear=C.shotSample(T,ks,2.5);
 assert(Math.abs(eased.focal-(24+26*(.25*.25*(3-2*.25))))<1e-9,'smooth segment eases in');
 assert(Math.abs(linear.focal-(50+35*.25))<1e-9,'linear segment runs at constant speed');
 const mid=C.shotSample(T,ks,3);assert(mid.target.every((v,i)=>Math.abs(v-[.5,1,0][i])<1e-9),'target interpolates');
 const forward=new T.Vector3(0,0,-1).applyQuaternion(new T.Quaternion(...mid.quaternion)),toTarget=new T.Vector3(...mid.target).sub(new T.Vector3(...mid.position)).normalize();
 assert(forward.dot(toTarget)>1-1e-9,'camera looks at the target');
 assert(Math.abs(C.verticalFov(36,16/9)-2*Math.atan(.5/(16/9))*180/Math.PI)<1e-9,'36 mm on the long side');
 assert(Math.abs(C.focalFor(C.verticalFov(35,9/16),9/16)-35)<1e-9&&Math.abs(C.focalFor(C.verticalFov(50,16/9),16/9)-50)<1e-9,'focal ↔ fov round trip');
 assert.deepEqual(C.samplePath(T,ks,1).position,C.shotSample(T,ks,1).position,'samplePath follows shot keys');
 const legacy=ks.map(k=>({position:k.position,quaternion:k.quaternion,fov:k.fov,time:k.time}));
 assert(Math.abs(C.samplePath(T,legacy,1).position[0]-2)<1e-9,'keys without targets keep linear interpolation');
 assert.equal(C.pathFrames(T,ks,24).length,4*24+1,'provider frames follow the shot');
 console.log('PASS shot keys: through keys, per-segment easing, aim, focal/fov, samplePath and frames');
}
