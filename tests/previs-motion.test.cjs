const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const web = path.resolve(__dirname, '../src/spatial_harness/app/web');
const vendor = {};
vm.runInNewContext(fs.readFileSync(path.join(web, 'vendor/three.min.js'), 'utf8'), vendor);
const THREE = vendor.THREE;

const model = new THREE.Group();
const scene = new THREE.Scene();
scene.add(model);
const actor = new THREE.Group();
actor.name = 'Selected person';
actor.userData.pooh_actor = true;
actor.userData.motion_height = 1.7;
actor.add(new THREE.Mesh(new THREE.BoxGeometry(.4, 1.7, .2)));
model.add(actor);
const target = new THREE.Mesh(new THREE.BoxGeometry(.6, 2, 1));
target.name = 'Free-standing exhibit';
target.position.set(4, 1, 0);
model.add(target);
model.updateMatrixWorld(true);

const window = {};
const env = {window, THREE, scene, model, requestDraw() {}};
for (const file of ['previs-stage-core.js','previs-figure.js']) {
  vm.runInNewContext(fs.readFileSync(path.join(web,file),'utf8'),env);
}
Object.assign(env,{PoohFigure:window.PoohFigure,PoohPrevisStage:window.PoohPrevisStage});
vm.runInNewContext(fs.readFileSync(path.join(web, 'previs-motion.js'), 'utf8'), env);
function endpoint(template, arrival, speed, point) {
  const goal = {node: target.name};
  if (point) goal.point = point;
  window.poohMotion.preview({actor: actor.name, beats: [
    {start: 0, end: 2, template, arrival, target: goal, speed}
  ]});
  const line = scene.children.find(g => g !== model).children.find(o => o.isLine);
  const position = line.geometry.getAttribute('position');
  const result = new THREE.Vector3().fromBufferAttribute(position, position.count - 1);
  window.poohMotion.stop();
  return result;
}
assert.ok(Math.abs(endpoint('walk', 'near', 1).x - (3.7 - .28 * 1.7)) < 1e-5);
assert.ok(Math.abs(endpoint('walk', 'through', 1).x - (4.3 + .55 * 1.7)) < 1e-5);
assert.equal(endpoint('poses', 'through', 0).length(), 0);
assert.ok(endpoint('walk', 'near', 1, [3.7, .3, .4]).z > .3);
console.log('Motion preview respects approach, passage, marked points and in-place authored poses');

const motion = window.poohMotion;
const beats = [
  {start:0,end:2,template:'run',target:[3.5,0,0],speed:2,body:'travel',head:'travel'},
  {start:3,end:4,template:'wave',target:{here:true},speed:0,body:30,head:55}
];
motion.preview({actor:actor.name,beats});
const standIn=scene.children.find(o=>o!==model).children.find(o=>o.userData.parts);
const joints=standIn.userData.parts;
function jointPose(t) {
  motion.tick(t);
  return [joints.la,joints.ra,joints.lt,joints.rt].map(j=>j.quaternion.clone());
}
const early=jointPose(.12), later=jointPose(.40);
early.forEach((q,i)=>assert.ok(q.angleTo(later[i])>.04,'each arm and thigh must animate relative to the torso'));
jointPose(3.25);
const wave=jointPose(3.68);
assert.ok(jointPose(3.25)[1].angleTo(wave[1])>.02,'a stationary wave animates the arm');
const held=jointPose(2);
held.forEach((q,i)=>assert.ok(q.angleTo(jointPose(2.6)[i])<1e-6,'hold the end pose through a gap'));
early.forEach((q,i)=>assert.ok(q.angleTo(jointPose(.12)[i])<1e-6,'backward seek reproduces the pose'));
motion.stop();
assert.ok(actor.visible && scene.children.includes(model) && actor.children[0].isMesh);
assert.equal(scene.children.length,1);


// Imported actors keep their identity when selected, while using the same scene drag as props.
window.poohStage = {
  doc: {scale:{units:1}}, deselect() {}, moved() {return null;},
  personBounds() {return new THREE.Box3().setFromObject(actor);}
};
window.poohShotMode = {active:()=>true, info:()=>({})};
window.addEventListener = () => {};
window.draw = () => {};
vm.runInNewContext(fs.readFileSync(path.join(web,'previs-select.js'),'utf8'),env);
const selection = window.poohSelect;
const sourceGroup = {id:'source', name:actor.name, nodes:[actor.name], person:window.poohMotion.describe(actor)};
selection.click({group:sourceGroup, levels:[sourceGroup], p:[0,0,0]});
assert.equal(selection.list()[0].kind, 'scene_actor');
assert.equal(selection.movableGroup(), sourceGroup);
const initial = selection.top();
actor.position.x += 2;
window.draw();
assert.ok(Math.abs(selection.top()[0] - initial[0] - 2) < 1e-6);
selection.click({floor:true,p:[0,0,0]}, true);
assert.equal(selection.movableGroup(), null);
selection.clear();
assert.equal(selection.list().length, 0);
