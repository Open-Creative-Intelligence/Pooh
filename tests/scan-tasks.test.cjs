// Standing instructions for scan-only projects (scan-tasks.js), loaded without a page.
const test=require('node:test'),assert=require('node:assert/strict'),fs=require('fs'),path=require('path'),vm=require('vm');
const ctx={};vm.createContext(ctx);
vm.runInContext(fs.readFileSync(path.join(__dirname,'..','src/spatial_harness/app/web/scan-tasks.js'),'utf8'),ctx);
const {TASKS,instructions}=ctx.poohScan,scan={cloud:{},model:null,preview:null};
test('a short request on a scan gets the coordinate, Skill and delivery rules',()=>{
 const t=instructions(scan,'转成 mesh');
 for(const part of ['(x, -z, y)','object-method-selection.md','名为 reference','不算完成'])assert.ok(t.includes(part),part);
});
test('one-click tasks carry their own method and stay well under the request limit',()=>{
 for(const task of Object.values(TASKS)){const t=instructions(scan,task.prompt);assert.ok(t&&!t.includes('没有说明做法时'));assert.ok((task.prompt+t).length<2500);for(const v of ['仰视','转角','接触处','没看过的方向'])assert.ok(t.includes(v),v);}
});
test('projects with a model or a pending preview are untouched',()=>{
 assert.equal(instructions({cloud:{},model:{}},'改一下'),'');assert.equal(instructions({cloud:{},preview:{}},'改一下'),'');assert.equal(instructions({},'改一下'),'');
});
test('the Skill pages named in the prompts exist',()=>{
 const root=path.join(__dirname,'..','skills/pooh-world/references');
 for(const f of ['modeling/object-method-selection.md','modeling/measure-model-compare.md','modeling/control-mesh-editing.md','repair/local-surface-repair.md'])assert.ok(fs.existsSync(path.join(root,f)),f);
});
test('the white-model task keeps free-form scan surfaces and checks them against the scan',()=>{
 for(const part of ['自由形体','保留扫描表面','规则形体','95 分位'])assert.ok(TASKS.mixed.prompt.includes(part),part);
});
test('a note goes first, wins over the method, and still counts as a picked task',()=>{
 const text=ctx.poohScan.withNote('只要盆栽',TASKS.mixed.prompt);
 assert.ok(text.startsWith('用户的补充要求')&&text.indexOf('只要盆栽')<text.indexOf(TASKS.mixed.prompt)&&text.includes('以这里为准'));
 assert.ok(!instructions(scan,text).includes('没有说明做法时'));
 assert.equal(ctx.poohScan.withNote('',TASKS.mixed.prompt),TASKS.mixed.prompt);
 assert.equal(ctx.poohScan.label('生成白模','只要盆栽'),'生成白模：只要盆栽');
});
test('only projects without a model offer a first method',()=>{
 const k=ctx.poohScan.kindOf;
 assert.equal(k(scan),'scan');assert.equal(k({model:{},meshes:0,photos:2,videos:0}),'photo');assert.equal(k({model:{},meshes:0,photos:8,videos:1}),'video');
 assert.equal(k({model:{},meshes:5,photos:2,videos:1}),null);assert.equal(k({model:{},meshes:0,photos:2,preview:{}}),null);assert.equal(k({model:{},meshes:0,photos:0,videos:0}),null);
});
