const fs=require('fs'),vm=require('vm'),assert=require('assert'),path=require('path');
const root=path.resolve(__dirname,'../src/spatial_harness/app/web');
const ctx={console};ctx.globalThis=ctx;vm.createContext(ctx);vm.runInContext(fs.readFileSync(root+'/vendor/three.min.js','utf8'),ctx);const T=ctx.THREE;
const nodes=new Map(),listeners={},storage=new Map(),messages=[];
function node(){return {value:'',hidden:false,dataset:{},setAttribute(){},focus(){},addEventListener(k,fn){listeners[k]=fn;},setPointerCapture(){}};}
const $=id=>{if(!nodes.has(id))nodes.set(id,node());return nodes.get(id);};
const buttons=['translate','rotate','scale'].map(value=>Object.assign(node(),{dataset:{moveOperation:value}}));$('move-panel').querySelectorAll=()=>buttons;$('move-axis').value='ground';
const parent=new T.Group();parent.position.set(3,1,-2);parent.rotation.y=.4;parent.scale.setScalar(2);
const model=new T.Group();model.add(parent);const obj=new T.Group();obj.position.set(1,2,3);obj.userData={spatial_id:'chair',display_name:'Chair',asset_id:'chair',asset_label:'Chair'};parent.add(obj);
const part=new T.Mesh(new T.BoxGeometry(1,2,3));part.position.set(2,0,0);obj.add(part);model.updateMatrixWorld(true);
const state={layer:'model',mode:'pick',project:{id:'test',version:'v1'},mark:{objects:[{id:'chair'}]}};
Object.assign(ctx,{$,state,model,document:{activeElement:{tagName:'BODY'},addEventListener(){},createElement:node},renderer:{domElement:node()},visibleObjects:()=>[obj],assetRoot:()=>obj,objectRecord:()=>({id:'chair',parts:[{name:'leg'}]}),draw(){},highlight(){},selectFromList(){},toast:m=>messages.push(m),setMode:m=>state.mode=m,localStorage:{getItem:k=>storage.get(k),setItem:(k,v)=>storage.set(k,v)},addEventListener(){}});ctx.window=ctx;
vm.runInContext(fs.readFileSync(root+'/asset-mover.js','utf8'),ctx);
const mover=ctx.spatialMover,initial={p:obj.position.clone(),q:obj.quaternion.clone(),s:obj.scale.clone()},partLocal=part.position.clone();
const center=()=>new T.Box3().setFromObject(obj).getCenter(new T.Vector3()),base=()=>new T.Box3().setFromObject(obj).min.y;
const originalCenter=center();assert.equal($('move-panel').hidden,false,'picking exposes controls');
buttons[1].onclick();$('move-left').onclick();assert(center().distanceTo(originalCenter)<1e-8,'rotate at geometry center under transformed parent');assert(part.position.distanceTo(partLocal)<1e-8,'group children preserve local layout');assert(Math.abs(obj.quaternion.y)>0.1);
assert.equal(mover.evidence().length,1);assert.equal(mover.evidence()[0].transform_to.matrix_world.length,16);assert.equal(mover.evidence()[0].parts.length,1);
const rotated=obj.quaternion.clone();$('move-undo').onclick();assert(obj.quaternion.angleTo(initial.q)<1e-7);assert(obj.position.distanceTo(initial.p)<1e-8);assert.equal(mover.evidence().length,0);
$('move-redo').onclick();assert(obj.quaternion.angleTo(rotated)<1e-7);
buttons[2].onclick();const bottom=base();$('move-scale-factor').value='2';$('move-scale-factor').onchange();assert.equal(obj.scale.x,2);assert(Math.abs(base()-bottom)<1e-8,'uniform scale preserves ground contact');
const finalP=obj.position.clone(),finalQ=obj.quaternion.clone(),finalS=obj.scale.clone();obj.position.copy(initial.p);obj.quaternion.copy(initial.q);obj.scale.copy(initial.s);mover.loadedScene();assert(obj.position.distanceTo(finalP)<1e-8);assert(obj.quaternion.angleTo(finalQ)<1e-7);assert(obj.scale.distanceTo(finalS)<1e-8);
model.animations=[{tracks:[{name:part.uuid+'.quaternion'}]}];$('move-left').onclick();assert(obj.quaternion.angleTo(finalQ)<1e-7,'animated descendant blocks static transform');assert(messages.some(m=>m.includes('动画')));model.animations=[];
state.preview={};$('move-left').onclick();assert(obj.quaternion.angleTo(finalQ)<1e-7,'preview cannot be transformed');state.preview=null;
// Older translation-only drafts are still restored, then upgraded without losing their original base.
obj.position.copy(initial.p);obj.quaternion.copy(initial.q);obj.scale.copy(initial.s);model.updateMatrixWorld(true);const origin=obj.getWorldPosition(new T.Vector3()).toArray(),destination=origin.map((v,i)=>v+(i===0?2:0));
storage.set('spatial-layout-v1:test:v1',JSON.stringify({chair:{id:'chair',from:origin,to:destination}}));mover.loadedScene();assert(obj.getWorldPosition(new T.Vector3()).distanceTo(new T.Vector3(...destination))<1e-8);$('move-left').onclick();assert(new T.Vector3(...mover.evidence()[0].transform_from.position).distanceTo(initial.p)<1e-8);
console.log('asset transforms: grouped rotation, pivot, ground scale, history, persistence, legacy drafts, animation and preview guards passed');
