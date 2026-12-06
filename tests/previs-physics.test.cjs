// Physics common sense for stand-in walks (previs-stage-core.js): surfaces from names, wading, sand, ice, stairs, falls.
const assert=require('assert'),fs=require('fs'),path=require('path'),vm=require('vm'),test=require('node:test');
vm.runInThisContext(fs.readFileSync(path.resolve(__dirname,'../src/spatial_harness/app/web/previs-stage-core.js'),'utf8'));
const S=globalThis.PoohPrevisStage;
const key=(t,x,y=0,z=0,more={})=>({t,position:[x,y,z],act:'stand',hands:null,look:null,yaw:null,...more});
const actor=(id,...keys)=>({id,name:id,color:'#5fb7e8',height:1.7,body:'man',keys});
const quad=(x0,z0,x1,z1,y)=>[x0,y,z0,x1,y,z0,x1,y,z1,x0,y,z0,x1,y,z1,x0,y,z1];
// A world from floors: [[x0,z0,x1,z1,y,kind]]
function world(parts){const tri=[],kinds=[];for(const [x0,z0,x1,z1,y,kind='hard'] of parts){tri.push(...quad(x0,z0,x1,z1,y));kinds.push(S.KIND[kind],S.KIND[kind]);}return new S.Ground(new Float32Array(tri),Uint8Array.from(kinds));}
const play=(...actors)=>({...S.empty(),actors});

test('surfaces are read from material and object names, not from look-alike words',()=>{
 assert.equal(S.surfaceOf('Pool | reflective green water'),'water');
 assert.equal(S.surfaceOf('Dune sand | dry ochre grains'),'sand');
 assert.equal(S.surfaceOf('Pool | damp olive mineral lining'),'hard');
 assert.equal(S.surfaceOf('Material.001',['Rooftop_pool_|_water_surface']),'water');
 assert.equal(S.surfaceOf('',['FrozenLake']),'ice');
 assert.equal(S.surfaceOf('沙发布料'),'hard');assert.equal(S.surfaceOf('沙地'),'sand');assert.equal(S.surfaceOf('冰箱'),'hard');assert.equal(S.surfaceOf('结冰路面'),'ice');
 assert.equal(S.surfaceOf('水泥地面'),'hard');assert.equal(S.surfaceOf('water bottle'),'hard');assert.equal(S.surfaceOf('Sandstone wall'),'hard');
 // the material speaks first
 assert.equal(S.surfaceOf('Concrete',['beach_path']),'sand');assert.equal(S.surfaceOf('wet sand',['water_edge']),'sand');
});

test('water is not stood on: the floor is the bottom and the depth is measured',()=>{
 const g=world([[-10,-10,10,10,0],[2,-2,6,2,-.5],[2,-2,6,2,0,'water']]);
 assert.deepEqual(g.heights(4,.5).sort(),[-.5,0]);   // the dry floor quad also spans the pool here
 const f=g.surface(4,0,-.5);assert.equal(f.kind,'water');assert(Math.abs(f.depth-.5)<1e-6);
 assert.deepEqual(g.surface(-4,0,0),{kind:'hard',depth:0});
});

test('wading: the deeper the water, the slower; chest deep is a swim',()=>{
 assert(S.wadeLimit(.05)>S.wadeLimit(.3));assert(S.wadeLimit(.3)>S.wadeLimit(.55));assert(Math.abs(S.wadeLimit(.3)-1.2)<1e-9);
 // knee-deep water (0.5 m) in a 4 m pool, nothing else under it
 const g=world([[-10,-10,2,10,0],[2,-10,6,10,-.5],[2,-10,6,10,0,'water'],[6,-10,20,10,0]]);
 const run=play(actor('a',key(0,0),key(4,8)));   // 2 m/s through it
 const all=S.physics(run,g),out=all.filter(x=>x.type==='water');assert.equal(out.length,1);const w=out[0];
 // with no steps, getting out of half a metre of water is a climb
 assert(all.some(x=>x.type==='climb'&&Math.abs(x.height-.5)<1e-6&&!x.fixable),JSON.stringify(all));
 assert.equal(w.type,'water');assert(w.fixable&&w.limit<1.3&&w.limit>.9,JSON.stringify(w));assert(Math.abs(w.height-.5)<1e-6);
 assert(w.t0>.9&&w.t1<3.1,JSON.stringify(w));
 // slowing it down keeps the dry part as it was and moves what comes after
 const fixed=S.fixPhysics(run,g);assert(fixed>=1);assert.deepEqual(S.physics(run,g).filter(x=>x.fixable),[]);
 const k=run.actors[0].keys;assert(k.length>2&&k[k.length-1].t>4.5,JSON.stringify(k));S.validate(run);
 assert(k.every((x,i)=>!i||x.t>k[i-1].t));
 // walking pace in the same water is fine
 assert.deepEqual(S.physics(play(actor('b',key(0,0),key(8,8))),g).filter(x=>x.type!=='climb'),[]);
 // chest deep cannot be walked
 const deep=world([[-10,-10,2,10,0],[2,-10,6,10,-1.4],[2,-10,6,10,0,'water'],[6,-10,20,10,0]]);
 const d=S.physics(play(actor('c',key(0,0),key(10,8))),deep);assert(d.some(x=>x.type==='deep'&&!x.fixable),JSON.stringify(d));
 // a lake with no bottom modelled is deep too
 const lake=world([[-10,-10,2,10,0],[2,-10,6,10,0,'water'],[6,-10,20,10,0]]);
 assert(S.physics(play(actor('d',key(0,0),key(10,8))),lake).some(x=>x.type==='deep'));
});

test('a layer lying on a floor is what is stood on, thin or a step high',()=>{
 const raised=world([[-10,-10,20,10,0],[2,-10,6,10,.3,'sand']]);
 assert.equal(S.physics(play(actor('c',key(0,0),key(2,8))),raised)[0].type,'sand');
 const g=world([[-10,-10,20,10,0],[2,-10,6,10,.03,'sand']]);
 const out=S.physics(play(actor('a',key(0,0),key(2,8))),g);assert.equal(out.length,1);assert.equal(out[0].type,'sand');
 const prof=S.profile(actor('b',key(0,4,.03)),g);assert(Math.abs(prof.samples[0].y-.03)<1e-6);assert.equal(prof.samples[0].kind,'sand');
});
test('sand and ice cap the speed; hard ground does not',()=>{
 const sand=world([[-10,-10,20,10,0,'sand']]),ice=world([[-10,-10,20,10,0,'ice']]),hard=world([[-10,-10,20,10,0]]);
 const fast=()=>play(actor('a',key(0,0),key(2,8)));   // about 4 m/s
 assert.equal(S.physics(fast(),sand)[0].type,'sand');assert.equal(S.physics(fast(),ice)[0].type,'ice');assert.deepEqual(S.physics(fast(),hard),[]);
 const slow=play(actor('a',key(0,0),key(8,8)));assert.deepEqual(S.physics(slow,sand),[]);assert.deepEqual(S.physics(slow,ice),[]);
 assert.equal(S.physics(play(actor('a',key(0,0),key(4,6))),ice).length,1);
 const p=fast();S.fixPhysics(p,ice);assert.deepEqual(S.physics(p,ice),[]);
});

test('stairs: a climb faster than legs can is found and slowed; one curb is not',()=>{
 const parts=[[-10,-10,0,10,0]];for(let i=0;i<10;i++)parts.push([i*.3,-10,(i+1)*.3,10,(i+1)*.17]);parts.push([3,-10,20,10,1.7]);
 const g=world(parts),up=play(actor('a',key(0,-1),key(2.5,5,1.7)));
 const out=S.physics(up,g);assert(out.some(x=>x.type==='stairs'),JSON.stringify(out));
 S.fixPhysics(up,g);assert.deepEqual(S.physics(up,g).filter(x=>x.type==='stairs'),[]);
 const curb=world([[-10,-10,2,10,0],[2,-10,20,10,.15]]);assert.deepEqual(S.physics(play(actor('b',key(0,0),key(3,5,.15))),curb),[]);
 // and the feet climb the treads instead of sliding up a ramp
 const prof=S.profile(actor('c',key(0,-1),key(8,5,1.7)),g);const mid=prof.samples.filter(s=>s.x>.05&&s.x<2.95);
 assert(mid.every(s=>Math.abs(s.y/.17-Math.round(s.y/.17))<1e-6),'feet on treads');
});

test('a step too high is a climb; walking off an edge is a fall under gravity',()=>{
 const wall=world([[-10,-10,2,10,0],[2,-10,20,10,1]]);
 const c=S.physics(play(actor('a',key(0,0),key(3,5,1))),wall);assert(c.some(x=>x.type==='climb'&&Math.abs(x.height-1)<1e-6&&!x.fixable),JSON.stringify(c));
 const roof=world([[-10,-10,2,10,3],[-10,-10,20,10,0]]);
 const a=actor('b',key(0,0,3),key(2,4,0)),prof=S.profile(a,roof),drop=S.physics(play(a),roof);
 const e=drop.find(x=>x.type==='drop');assert(e&&Math.abs(e.height-3)<1e-6&&e.hard,JSON.stringify(drop));
 // ½gt²: after 0.5 s in the air the feet are 1.23 m lower; it lands after √(2h/g) ≈ 0.78 s
 const edge=prof.samples.find(s=>s.fall);assert(edge);const t=edge.t-edge.fall.since;
 const at=S.feetAt(prof,t+.5);assert(Math.abs(at.y-(3-.5*9.81*.25))<.08,JSON.stringify(at));
 const after=S.feetAt(prof,t+.85);assert.equal(after.y,0);
 // a small hop down is just a step
 const low=world([[-10,-10,2,10,.4],[-10,-10,20,10,0]]);assert.deepEqual(S.physics(play(actor('c',key(0,0,.4),key(3,5,0))),low),[]);
 // a drop of a metre is noted but not a fault
 const ledge=world([[-10,-10,2,10,1],[-10,-10,20,10,0]]);const n=S.physics(play(actor('d',key(0,0,1),key(3,5,0))),ledge);assert(n.length===1&&n[0].type==='drop'&&!n[0].hard);
});

test('a box in the way is a climb, a low beam is walked into, a high ceiling is nothing',()=>{
 const box=world([[-10,-10,20,10,0],[2,-1,3,1,.8]]);
 const b=S.physics(play(actor('a',key(0,0),key(4,5))),box);assert(b.some(x=>x.type==='climb'&&Math.abs(x.height-.8)<1e-6),JSON.stringify(b));   // a box to climb or go round
 const beam=world([[-10,-10,20,10,0],[2,-10,2.3,10,1.5]]);const m=S.physics(play(actor('b',key(0,0),key(4,5))),beam);assert(m.some(x=>x.type==='block'&&Math.abs(x.height-1.5)<1e-6),JSON.stringify(m));
 // a slab modelled inside a roof is never stood on
 const roof=world([[-10,-10,20,10,0],[-10,-10,20,10,.3],[-10,-10,20,10,1]]);const pr=S.profile(actor('c',key(0,0,.3),key(4,5,1)),roof);assert(pr.samples.every(q=>q.y===1),JSON.stringify(pr.samples.slice(0,3)));
 const ceiling=world([[-10,-10,20,10,0],[-10,-10,20,10,2.6]]);assert.deepEqual(S.physics(play(actor('c',key(0,0),key(4,5))),ceiling),[]);
});
test('hand-set surfaces are part of the play and checked',()=>{
 const d=play();d.surfaces=[{node:'Plane.003',kind:'water'}];S.validate(d);
 for(const bad of [[{node:'',kind:'water'}],[{node:'a',kind:'lava'}],[{node:'a',kind:'ice'},{node:'a',kind:'sand'}],[{node:'a',kind:'ice',x:1}]]){d.surfaces=bad;assert.throws(()=>S.validate(d));}
 const old=JSON.parse(JSON.stringify(play()));delete old.surfaces;assert.deepEqual(S.migrate(old).surfaces,[]);
});

// Phase 2: what the director agent is told and what the film is told.
vm.runInThisContext(fs.readFileSync(path.resolve(__dirname,'../src/spatial_harness/app/web/previs-director-core.js'),'utf8'));
vm.runInThisContext(fs.readFileSync(path.resolve(__dirname,'../src/spatial_harness/app/web/previs-export-core.js'),'utf8'));
const D=globalThis.PoohDirector,X=globalThis.PoohPrevisExport;
const pool=()=>world([[-10,-10,2,10,0],[2,-10,6,10,-.35],[2,-10,6,10,0,'water'],[6,-10,9,10,0,'sand'],[9,-10,20,10,0]]);

test('underfoot: water with its depth, sand, and a fall, in time order',()=>{
 const c=S.contacts(actor('a',key(0,0),key(12,14)),pool());
 assert.deepEqual(c.map(x=>x.kind),['water','sand']);assert(Math.abs(c[0].depth-.35)<1e-6);assert(c[0].t0<c[1].t0&&c[0].t1<=c[1].t0+.05);
 const roof=world([[-10,-10,2,10,3],[-10,-10,20,10,0]]),f=S.contacts(actor('b',key(0,0,3),key(2,4,0)),roof);
 assert.equal(f.length,1);assert.equal(f[0].kind,'fall');assert(Math.abs(f[0].height-3)<1e-6);
});

test('a shot description says what is underfoot inside the shot only',()=>{
 const a=actor('a',key(0,0),key(12,14)),doc={...play(a),cameras:[{id:'c',name:'A',keys:[{id:'k',name:'',t:0,position:[0,1,5],target:[0,1,0],focal:35,ease:'smooth',roll:0}],follow:null}],cuts:[{t:0,camera:'c'}]};
 const feet={a:S.contacts(a,pool())},fps=25;
 const zh=X.describe(S,doc,[0,12*fps],1,fps,'zh',feet),en=X.describe(S,doc,[0,12*fps],1,fps,'en',feet);
 assert.match(zh,/a 脚下：.*约 0\.35 m 深的水里/);assert.match(zh,/在沙地上/);assert.match(en,/a underfoot: .*in water about 0\.35 m deep, .*on sand/);
 assert.doesNotMatch(X.describe(S,doc,[0,1*fps],1,fps,'en',feet),/underfoot/);   // the first second is dry
 assert.doesNotMatch(X.describe(S,doc,[0,12*fps],1,fps,'en'),/underfoot/);        // nothing given, nothing said
});

test('physics faults go back to the agent only for people it changed and not what was asked',()=>{
 const g=world([[-10,-10,2,10,3],[-10,-10,20,10,0]]),before=play(actor('a',key(0,0,3)),actor('b',key(0,0,3)));
 const after=JSON.parse(JSON.stringify(before));after.actors[0].keys.push(key(2,4,0));after.actors[1].keys.push(key(2,4,0));
 const issues=S.physics(after,g);assert.equal(issues.filter(x=>x.type==='drop').length,2);
 const out=D.physicsFaults(issues,after,before,'让 a 走到边上');assert.equal(out.length,2);assert.match(out[0],/actor "a" at .*falls 3\.0 m/);
 assert.deepEqual(D.physicsFaults(issues,after,before,'他从屋顶跳下去'),[]);
 assert.deepEqual(D.physicsFaults(issues,after,after,'x'),[]);   // nothing changed by the draft
 const water=play(actor('w',key(0,0),key(4,8)));const w=D.physicsFaults(S.physics(water,world([[-10,-10,2,10,0],[2,-10,6,10,-.5],[2,-10,6,10,0,'water'],[6,-10,20,10,0]])),water,play(),'');
 assert(w.some(x=>/through water 0\.50 m deep; at most 1\.\d m\/s there/.test(x)),JSON.stringify(w));
});
