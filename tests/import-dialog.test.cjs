const assert=require('node:assert/strict');
const fs=require('node:fs'),vm=require('node:vm');const ctx={};vm.createContext(ctx);
vm.runInContext(fs.readFileSync(__dirname+'/../src/spatial_harness/app/web/import-dialog.js','utf8'),ctx);
const {classify,plan,chosenSteps}=ctx.PoohImport;
const plain=v=>JSON.parse(JSON.stringify(v));
const item=(name,size=1e6)=>({name,...classify(name,size)});
assert.equal(classify('clip.MOV',1e6).kind,'video');assert.equal(classify('a.jpeg',1e6).kind,'image');
assert.equal(classify('scan.ply',1e6).kind,'cloud');assert.equal(classify('room.glb',1e6).kind,'scene');assert.equal(classify('evidence.zip',1e6).kind,'evidence');
assert.equal(classify('notes.txt',10).kind,null);assert.match(classify('big.jpg',20e6).error,/10 MB/);
const ready={state:'ready',capabilities:{image:true,multiview:true,video:true,normals:true}};
// every kind: VGGT-Ω is the core step and SAM 3 runs with it; there is no MoGe or normals step
let p=plan([item('clip.mp4')],ready);
assert.equal(p.media,'video');assert.deepEqual(plain(p.gpu.steps.map(s=>s.id)),['vggt','sam']);
assert.deepEqual(plain(chosenSteps(p,{vggt:true})),['vggt','sam']);
assert.deepEqual(plain(chosenSteps(p,{vggt:false})),[],'no core step, no analysis');
p=plan([item('a.png')],ready);assert.equal(p.media,'image');
assert.deepEqual(plain(p.gpu.steps.map(s=>s.id)),['vggt','sam']);assert.deepEqual(plain(chosenSteps(p,{vggt:true})),['vggt','sam']);
// the user's own spatial data turns analysis off (it would be replaced)
p=plan([item('clip.mp4'),item('scan.ply')],ready);assert.equal(p.gpu.steps.length,0);assert.match(p.gpu.reason,/已提供空间数据/);
p=plan([item('clip.mp4'),item('ev.zip')],ready);assert.equal(p.gpu.steps.length,0);
// no GPU: a reason, no steps
p=plan([item('a.png'),item('b.png')],{state:'unavailable',reason:'没有 GPU'});assert.equal(p.media,'multiview');assert.equal(p.gpu.reason,'没有 GPU');assert.equal(p.gpu.steps.length,0);
// limits and conflicts
assert(plan([item('a.ply'),item('b.zip')]).errors.some(e=>/只能选一个/.test(e)));
assert(plan([item('a.glb'),item('b.glb')]).errors.some(e=>/只能导入一个三维场景/.test(e)));
assert(plan(Array.from({length:33},(_,i)=>item(i+'.jpg'))).errors.some(e=>/32 张/.test(e)));
assert(plan([item('x.txt',1)]).errors.length===1);
assert.equal(plan([item('scan.ply')]).media,null,'a point cloud alone has no media to analyse');
// geometry model choice: VGGT-Ω by default, the user's pick when the server can run it
const two={...ready,default_geometry:'vggt_omega',geometry_models:[{id:'vggt_omega',label:'VGGT-Ω',available:true},{id:'da3',label:'Depth Anything 3 · DA3-BASE',available:true,licence:'Apache-2.0',commercial:true}]};
p=plan([item('clip.mp4')],two);assert.equal(p.gpu.steps[0].chosen,'vggt_omega');assert.equal(p.gpu.steps[0].model,'VGGT-Ω');assert.equal(p.gpu.steps[0].choices.length,2);
p=plan([item('clip.mp4')],two,'da3');assert.equal(p.gpu.steps[0].chosen,'da3');assert.match(p.gpu.steps[0].model,/DA3-BASE/);
assert.equal(ctx.PoohImport.geometryChoice(two,'gone'),'vggt_omega','an unknown pick falls back to the default');
assert.equal(ctx.PoohImport.geometryChoice({...two,geometry_models:[{id:'vggt_omega',available:false},{id:'da3',available:true}]},null),'da3');
assert.equal(ctx.PoohImport.geometryChoice({},null),null);
// SAM 3D Body: listed only when the server has it, optional, and off with the core step
p=plan([item('clip.mp4')],ready);assert(!p.gpu.steps.some(s=>s.id==='body'),'no body row without server support');
const withBody={...ready,capabilities:{...ready.capabilities,body:true}};
p=plan([item('clip.mp4')],withBody);assert.deepEqual(plain(p.gpu.steps.map(s=>s.id)),['vggt','sam','body']);
assert.deepEqual(plain(chosenSteps(p,{vggt:true,body:true})),['vggt','sam','body']);
assert.deepEqual(plain(chosenSteps(p,{vggt:true,body:false})),['vggt','sam'],'body can be turned off');
assert.deepEqual(plain(chosenSteps(p,{vggt:false,body:true})),[],'body never runs without the core step');
console.log('Import window: file kinds, size limits, GPU step choice and dependencies, spatial data and conflicts passed');
