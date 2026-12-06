const assert=require('node:assert/strict'),fs=require('fs'),vm=require('vm');
const ctx={console};vm.createContext(ctx);const web=__dirname+'/../src/spatial_harness/app/web/';for(const f of ['vendor/three.min.js','object-composition.js'])vm.runInContext(fs.readFileSync(web+f,'utf8'),ctx);
const T=ctx.THREE,model=new T.Group(),background=new T.Mesh(new T.BoxGeometry(),new T.MeshBasicMaterial());model.add(background);
function actor(id,offset){
 const rig=new T.Group();rig.name=id+'_body_skeleton';rig.position.x=offset;model.add(rig);const body=new T.Bone();body.name='body';rig.add(body);
 for(const [name,side] of [['arm_L',-1],['arm_R',1],['leg_L',-1],['leg_R',1]]){let parent=body;for(let i=0;i<3;i++){const n=new T.Bone();n.name=name+'_segment_'+i;n.position.set(i?0:side*.3,i?-.5:0,0);parent.add(n);parent=n;}}
 const mat=new T.MeshBasicMaterial();for(const part of ['head','torso']){const m=new T.Mesh(new T.BoxGeometry(),mat);m.name=id+'_'+part;m.scale.set(.4,part==='head'?.4:.7,.3);m.position.y=part==='head'?.7:0;body.add(m);}return {rig,body};
}
const a=actor('first',0),b=actor('second',3),c=ctx.SpatialObjectComposition.create(T,model);assert.equal(c.actors.length,2);
c.select('first','simple');assert.equal(c.actors[0].parts.filter(x=>x.visible).length,6);assert.equal(c.actors[1].head.visible,true,'independent second object');assert.equal(background.visible,true);
const lengths=c.actors[0].limbs.map(l=>l.mesh.scale.y),before=a.body.position.clone();a.body.position.x=2;c.update();assert.deepEqual(c.actors[0].limbs.map(l=>l.mesh.scale.y),lengths);assert.equal(c.actors[0].group.getWorldPosition(new T.Vector3()).x,2);assert.equal(a.body.position.x,2,'preview does not modify source animation');
c.select('first','proxy');assert.equal(c.actors[0].parts.filter(x=>x.visible).length,1);c.select('first','head_body');assert.equal(c.actors[0].parts.filter(x=>x.visible).length,2);
a.body.children.find(x=>x.name==='first_head').scale.set(0,0,0);c.update();assert.equal(c.actors[0].group.visible,false,'hidden source actor must not reappear as a proxy');a.body.children.find(x=>x.name==='first_head').scale.set(.4,.4,.3);c.update();assert.equal(c.actors[0].group.visible,true);
assert.match(c.instructions(),/first/);assert.match(c.instructions(),/完整关节人偶并保留四肢动作/);assert.match(c.instructions(),/pooh_representation/);assert.throws(()=>c.select('unknown','proxy'));assert.throws(()=>c.select('first','unknown'));
c.select('first','original');assert.equal(c.actors[0].head.visible,true);assert.equal(c.actors[0].group.visible,false);c.dispose();assert.equal(background.visible,true);assert.equal(model.children.length,3);
console.log('Object composition: independent modes, fixed sizes, motion preserved, visibility, instructions and cleanup passed');
// Current exports use animated meshes/root as siblings, without skeleton bones.
const flat=new T.Group(),root=new T.Group();root.name='p0-o0_blocking_root';flat.add(root);
const source=[];for(const name of ['torso','head','arm_L','arm_R','leg_L','leg_R']){const m=new T.Mesh(new T.BoxGeometry(.2,.4,.2),new T.MeshBasicMaterial());m.name='p0-o0_'+name;m.position.set(name.endsWith('L')?-.4:name.endsWith('R')?.4:0,name==='head'?.8:name.startsWith('leg')?-.6:0,0);flat.add(m);source.push(m);}
const preview=ctx.SpatialObjectComposition.create(T,flat);assert.equal(preview.actors.length,1);
preview.select('p0-o0','simple');let pa=preview.actors[0];assert.equal(pa.parts.filter(m=>m.visible).length,6);
source[2].rotation.z=1.3;source[2].position.x=2;root.position.x=1;preview.update();
for(const {source:original,mesh} of pa.copies){assert.ok(mesh.matrixWorld.elements.every((v,i)=>Math.abs(v-original.matrixWorld.elements[i])<1e-6),'baked world motion must be preserved');assert.equal(original.visible,false);}
root.scale.set(0,0,0);preview.update();for(const {source:original,mesh} of pa.copies)assert.ok(mesh.matrixWorld.elements.every((v,i)=>Math.abs(v-original.matrixWorld.elements[i])<1e-6),'hidden helper root must not collapse visible baked parts');root.scale.set(1,1,1);
preview.select('p0-o0','head_body');assert.equal(pa.parts.filter(m=>m.visible).length,2);
preview.select('p0-o0','proxy');assert.equal(pa.parts.filter(m=>m.visible).length,1);
const fixed=pa.proxy.scale.clone();source[2].position.x=8;preview.update();assert.deepEqual(pa.proxy.scale,fixed);
source[1].scale.set(0,0,0);preview.update();assert.equal(pa.group.visible,false);source[1].scale.set(1,1,1);preview.update();assert.equal(pa.group.visible,true);
preview.select('p0-o0','original');assert.ok(source.every(m=>m.visible));preview.dispose();assert.equal(flat.children.length,7);
console.log('Blocking composition: flattened actors, live transforms, fixed dimensions, restoration passed');
