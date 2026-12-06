const assert=require('node:assert/strict');
const fs=require('node:fs'),vm=require('node:vm');
const ctx={};vm.createContext(ctx);
vm.runInContext(fs.readFileSync(__dirname+'/../src/spatial_harness/app/web/modeling-detail.js','utf8'),ctx);
const {profile,instructions}=ctx.PoohModelingDetail;
assert.equal(profile(0).key,'blockout');assert.equal(profile('100').key,'fine');
for(const value of [null,'bad',Infinity])assert.equal(profile(value).key,'structure');
assert.match(instructions(profile(100)),/构件截面/);assert.match(instructions(profile(0)),/占位/);
assert.match(instructions(profile(100)),/不默认增加骨骼/);assert.match(instructions(profile(100)),/不扩大局部编辑/);
console.log('Modeling detail: bounded fidelity levels, semantic refinement, scoped edits and stable motion policy passed');

assert.equal(profile(73).level,73);assert.equal(profile(-1).level,0);assert.equal(profile(101).level,100);assert.match(instructions(profile(73)),/73\/100/);
assert.match(ctx.PoohModelingDetail.targetInstructions('renderable_3d'),/PBR/);
assert.match(ctx.PoohModelingDetail.targetInstructions('white_model'),/中性白色/);
assert.doesNotMatch(ctx.PoohModelingDetail.targetInstructions('renderable_3d'),/使用中性白色/);

assert.equal(ctx.PoohModelingDetail.compositionInstructions('preserve'),'');
assert.equal(ctx.PoohModelingDetail.compositionInstructions('invalid'),'');
assert.match(ctx.PoohModelingDetail.compositionInstructions('articulated'),/肘/);
assert.match(ctx.PoohModelingDetail.compositionInstructions('head_body'),/2 块/);
// People always use the standard previs_person figure; a chosen block count maps to its nearest tier.
// People are always generated as the full figure; a chosen block count is only the default display tier.
for(const mode of ['proxy','head_body','simple','articulated'])assert.match(ctx.PoohModelingDetail.compositionInstructions(mode),/representation='full'/);
assert.match(ctx.PoohModelingDetail.compositionInstructions('head_body'),/pooh_representation 设为 'two'/);
assert.match(ctx.PoohModelingDetail.compositionInstructions('proxy'),/pooh_representation 设为 'one'/);
assert.doesNotMatch(ctx.PoohModelingDetail.compositionInstructions('simple'),/pooh_representation 设为/);
assert.match(ctx.PoohModelingDetail.compositionInstructions('simple'),/不要自建 arm_L/);
// A 4D request no longer falls back to six blocks when no structure is chosen.
const appSource=require('fs').readFileSync(__dirname+'/../src/spatial_harness/app/web/app.js','utf8');
assert.doesNotMatch(appSource,/compositionInstructions\(\s*'simple'\s*\)/);
assert.match(appSource,/build\(\.\.\., representation=(?:\\)?'full(?:\\)?'\)/,'whole-scene builds ask for the full figure');
