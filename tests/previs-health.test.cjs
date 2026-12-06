const assert = require('node:assert/strict');
const test = require('node:test');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const web = path.join(__dirname, '../src/spatial_harness/app/web');
vm.runInThisContext(fs.readFileSync(path.join(web,'previs-health.js'),'utf8'));
const H = globalThis.PoohHealth;
const vendor = {};
vm.runInNewContext(fs.readFileSync(path.join(web, 'vendor/three.min.js'), 'utf8'), vendor);
const T = vendor.THREE;
function fixture({frozen=false, leak=false, missingFloor=false, ground=0, wall=false}={}) {
  const doc={actors:[],cameras:[{id:'eye',name:'主体第一视角',follow:{mode:'pov'}}],cuts:[],portrait:false};
  return H.capture({
    T,doc,duration:1,
    sample(t,read) {
      const b={head:new T.Vector3(t,1.6,0),height:1.7,feet:[new T.Vector3(t,0,0)],name:'主演',centres:[new T.Vector3(t,.85,0)]};
      return read(new Map([['subject',b]]));
    },
    subject:(f,p)=>p.get('subject'),pose:(c,t)=>({position:[frozen?0:t,1.6,0],quaternion:[0,0,0,1],fov:45}),
    exposed:()=>leak?2:0,floor:()=>missingFloor?null:ground,solidCheck:()=>()=>wall?{name:'墙',depth:.12}:null,
  });
}
test('a cold path is invalidated when the mixer or stage transforms change',()=>{
  const thing={id:'actor',nodes:['torso']};const k=(duration,clips,set=[])=>H.pathKey('glb',thing,{duration,clips},set);
  assert.notEqual(k(0,0),k(2,1));assert.notEqual(k(2,1),k(2,2));
  assert.notEqual(k(2,1,[{yaw:0}]),k(2,1,[{yaw:90}]));
  assert.deepEqual(H.compare(fixture(),fixture()),[]);
  assert.ok(H.compare(fixture({frozen:true}),fixture()).some(i=>i.code==='加载前后姿态变化'));
});
test('late calibration is expected only for unchanged source camera keys',()=>{
  const id='source-camera-0';
  function report(fov,{calibrated=false,focal=41,x=0}={}){
    const doc={actors:[],cameras:[{id,keys:[{t:0,focal,position:[x,0,0]}],follow:null}],cuts:[]};
    return H.capture({T,doc,duration:0,sample:(t,read)=>read(new Map()),solidCheck:()=>()=>false,
      pose:()=>({position:[x,0,0],quaternion:[0,0,0,1],fov,intr:calibrated?{fy:1200}:null})});
  }
  const fallback=report(27.7434),ready=report(27.9383,{calibrated:true});
  assert.deepEqual(H.compare(fallback,ready),[]);
  assert.equal(H.compare(fallback,report(27.9383,{calibrated:true,focal:42,x:1}))[0].code,'加载前后姿态变化');
  assert.equal(H.compare(ready,report(28,{calibrated:true}))[0].code,'加载前后姿态变化');
  assert.equal(H.compare(ready,fallback)[0].code,'加载前后姿态变化');
});
test('independent head and mesh observations catch a fixed eye and two leaked parts',()=>{
  assert.equal(fixture().issues.length,0);
  const broken=fixture({frozen:true,leak:true});
  for(const code of ['第一视角偏离头部','人物移动但机位停住','第一视角未隐藏自身部件'])assert.ok(broken.issues.some(i=>i.code===code&&i.system&&i.name==='主体第一视角'));
  assert.equal(broken.issues.find(i=>i.code.includes('未隐藏')).value,2);
  assert.match(H.systemIssue(broken.issues),/这看起来是系统问题/);
});
test('physical failures specify time, entity and magnitude, and recurring failures stop repair',()=>{
  for(const [options,code] of [[{ground:1},'脚底陷入'],[{ground:-1},'双脚持续'],[{missingFloor:true},'无可测'],[{wall:true},'身体进入']]){
    const issues=fixture(options).issues;
    const i=issues.find(i=>i.code.includes(code));assert.ok(i&&Number.isFinite(i.time)&&Number.isFinite(i.value));
    assert.equal(H.systemIssue(issues),null);assert.match(H.systemIssue(issues,issues),/主演/);
  }
});
test('swept checks catch crossing a closed wall between two valid samples',()=>{
  const wall=new T.Mesh(new T.BoxGeometry(.25,2,2));wall.name='wall';wall.updateMatrixWorld(true);
  const check=H.colliders(T,[wall]),start=new T.Vector3(-1,0,0),end=new T.Vector3(1,0,0);
  assert.equal(check(start,1.7),null);assert.equal(check(end,1.7),null);
  assert.equal(check.swept(start,end,1.7).name,'wall');
  const sheet=new T.Mesh(new T.PlaneGeometry(2,2));sheet.rotation.y=Math.PI/2;sheet.updateMatrixWorld(true);
  assert.equal(H.colliders(T,[sheet]).swept(start,end,1.7),null);
});
test('split track selects one real actor and groups only its meshes',()=>{
  const model=new T.Group(),scene=new T.Scene();scene.add(model);
  const sk=new T.Group();sk.name='p0-o0 body skeleton';model.add(sk);
  const part=name=>{const mesh=new T.Mesh(new T.BoxGeometry());mesh.name=name;return mesh;};
  const torso=part('p0-o0 torso'),head=part('p0-o0 head'),arm=part('p0-o0 arm_L'),car=part('p0-o1 car');
  sk.add(torso,head);model.add(arm,car);
  const window={PoohHealth:H};
  vm.runInNewContext(fs.readFileSync(path.join(web,'previs-motion.js'),'utf8'),{window,model,THREE:T});
  const m=window.poohMotion;
  assert.equal(m.root(arm),sk);assert.equal(m.root(head),sk);assert.equal(m.root(car),null);
  const index=H.groups(model,m);assert.equal(index.by.size,1);
  assert.deepEqual(new Set(index.owner.get(torso).meshes),new Set([arm,torso,head]));
});