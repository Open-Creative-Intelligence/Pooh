const fs=require('node:fs'),vm=require('node:vm'),assert=require('node:assert/strict');
const calls=[],captured=[],ctx={window:{spatialSceneAnimation:{pause(){},seek(t){captured.push(t);}}},state:{project:{id:'project',version:'version',model:'work/scene.glb'},preview:null},model:{uuid:'model'},setTimeout,encodeURIComponent,
 api:async(url,options)=>{calls.push({url,options});return options?{id:'task',status:'ready_for_review'}:{versions:{version:'work/scene.glb'}};},
 poohViewCapture:{async capture(base,shot,version){captured.push({base,shot,version});return {camera:{...shot.pose,time_seconds:shot.time},guides:{render:'frozen'},draft:{}};}}};
vm.createContext(ctx);vm.runInContext(fs.readFileSync(__dirname+'/../src/spatial_harness/app/web/view-image-canvas-api.js','utf8'),ctx);const A=ctx.window.poohImageCanvasAPI;
(async()=>{const f={frozen:true,director:false,pose:{position:[1,2,3],quaternion:[0,0,0,1],fov:40},time:2.35,aspect:16/9},options={strength:'moderate',controls:['render','depth'],mode:'new_view',consistency:true};
 const refs=[{source:{video_id:'v',time_seconds:2.35},purpose:'expression',person:'A',object_id:'a',manual:true},{source:{task_id:'prior',index:1},purpose:'style',manual:false}];
 await A.prepare(f,options,refs);const payload=JSON.parse(calls.at(-1).options.body);assert.equal(payload.camera.time_seconds,2.35);assert.equal(captured.find(v=>typeof v==='object').shot.director,false,'A model-only view must not enable hidden director actors');assert.deepEqual(payload.camera.position,[1,2,3]);assert.equal(payload.layout_strength,'moderate');assert.deepEqual(payload.references.map(r=>r.purpose),['expression','style']);assert.equal(captured.filter(v=>typeof v==='object').length,1);
 await A.prepare(f,{...options,editBase:'render'},refs);assert.equal(JSON.parse(calls.at(-1).options.body).layout_strength,'strict');assert.equal(captured.filter(v=>typeof v==='object').length,1,'Review must reuse the same frozen capture');
 await A.review('task','light');assert.ok(calls.at(-1).url.endsWith('/plan'));assert.equal(calls.filter(c=>c.url.endsWith('/generate')).length,0);
 await A.generate('task','reviewed-hash');assert.deepEqual(JSON.parse(calls.at(-1).options.body),{plan_sha256:'reviewed-hash'});
 await A.adopt('task',2);assert.deepEqual(JSON.parse(calls.at(-1).options.body),{index:2,accepted:true});
 await A.prepare(f,{...options,mode:undefined},refs);assert.equal(JSON.parse(calls.at(-1).options.body).mode,'keyframe','Canvas request defaults to animation keyframes');
 await assert.rejects(A.prepare({...f,frozen:false},options),/定格/);
 console.log('Canvas API: unchanged snapshot shape, exact camera/time, frozen reuse, ordered references, review before SHA confirmation, adoption passed');
})().catch(e=>{console.error(e);process.exitCode=1;});
