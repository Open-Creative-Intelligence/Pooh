const assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm');
const source=fs.readFileSync(__dirname+'/../src/spatial_harness/app/web/source-details.js','utf8');
const pure={};vm.createContext(pure);vm.runInContext(source,pure);
const {containRect,pointIn,cropBox,renderRect,existingReference}=pure.SpatialSourceDetails;
const r=containRect({left:10,top:20,width:400,height:400},800,400);
assert.equal(r.top,120);assert.equal(pointIn(100,50,r),null,'letterbox rejected');
assert.equal(JSON.stringify(pointIn(210,220,r)),'[0.5,0.5]');
const right=renderRect({left:10,top:20,width:1000,height:600},{x:1000,y:600},{x:520,y:100,z:460,w:300});
assert.equal(JSON.stringify(pointIn(760,370,right)),'[0.5,0.5]');assert.equal(pointIn(100,370,right),null,'left video is not 3D');
assert.equal(JSON.stringify(cropBox([.8,.7],[.2,.1])),'[0.2,0.1,0.8,0.7]');
const calibration={width:800,height:400,world_to_camera:[[1]]};
const full={source_kind:'published_image_sequence',references:Array.from({length:32},(_,i)=>({id:'view'+i,calibration:{...calibration,fx:i+1}})).reverse()};
const frames=Array.from({length:32},(_,i)=>({clip_time_seconds:i,calibration:{...calibration,fx:i+1}}));
assert.equal(existingReference(full,{time:4.57},frames).id,'view4');
assert.equal(existingReference(full,{time:5},frames).id,'view5');
assert.equal(existingReference(full,{time:4.57},[]),null,'no guessed array-index association');
const saved={id:'saved',source_video:{path:'v.mp4',time_seconds:1.25,timestamp_basis:'presented_frame_pts'}};
assert.equal(existingReference({references:[saved]},{path:'v.mp4',time:1.25,basis:'presented_frame_pts'}).id,'saved');
assert.equal(existingReference({references:[saved]},{path:'v.mp4',time:1.26,basis:'presented_frame_pts'}),null,'nearby frames must not be substituted');
function harness(){
 const nodes=new Map(),events={},regions=[],calls=[],messages=[];
 function node(tag='div'){return {tag,children:[],hidden:false,style:{},value:'',width:800,height:400,naturalWidth:800,naturalHeight:400,complete:true,
  append(...xs){this.children.push(...xs);},replaceChildren(){this.children=[];},setAttribute(){},focus(){},setPointerCapture(){},
  addEventListener(name,fn){(this.events??={})[name]=fn;},getBoundingClientRect(){return {left:0,top:0,width:400,height:200};},
  getContext(){return {drawImage(){},fillRect(){},strokeRect(){}};},toBlob(fn){fn({blob:true});}};}
 const get=id=>{if(!nodes.has(id))nodes.set(id,node());return nodes.get(id);};
 const viewport=node(),canvas=node(),state={project:{id:'p1',version:'v1',references:[{id:'r1',name:'source'}],videos:[{id:'video1',path:'source.mp4'}]},layer:'model'};
 canvas.getBoundingClientRect=()=>({left:0,top:0,width:1000,height:600});
 const object={userData:{display_name:'Chair'},name:'Chair'};let hasHit=true;
 const ctx={Image:class{constructor(){this.naturalWidth=800;this.naturalHeight=400;}async decode(){}},document:{getElementById:get,createElement:node,addEventListener:(k,f)=>events[k]=f},state,viewport,$:get,
  el:(tag,cls,text)=>Object.assign(node(tag),{className:cls,textContent:text}),button:(text,fn)=>Object.assign(node('button'),{textContent:text,onclick:fn}),
  currentReferenceCrop:()=>({reference_id:'r1',bbox:[.1,.2,.6,.8]}),renderReferences(){},
  renderer:{domElement:canvas,getSize:()=>({x:1000,y:600}),getViewport:()=>({x:520,y:100,z:460,w:300})},
  assetURL:p=>p,camera:{},THREE:{Vector2:class{},Vector4:class{},Vector3:class{project(){return {x:0,y:0,z:0};}}},hitAt:(x,y)=>{calls.push(['hit',x,y]);return hasHit?{point:{toArray:()=>[4,5,6]},object}:null;},
  raycaster:{ray:{origin:{toArray:()=>[1,2,3]},direction:{toArray:()=>[0,0,-1]}}},
  objectRecord:()=>({id:'chair',name:'Chair',blender_name:'Chair'}),highlight(){},draw(){},toast:x=>messages.push(x),
  api:async(path,options)=>{calls.push(['api',path,options]);return {id:'frame1',name:'frame',source_video:{time_seconds:Number(options.headers['x-video-time'])}};},
  spatialSceneAnimation:{pause(){},state:()=>({clip_time_seconds:3}),captureSource:()=>({path:'source.mp4',video:{videoWidth:800,videoHeight:400},time:1.25,basis:'presented_frame_pts'})},
  spatialEvidencePicks:{regions:()=>regions,add:x=>regions.push(JSON.parse(JSON.stringify(x))),remove:i=>regions.splice(i,1)}};
 ctx.window=ctx;vm.createContext(ctx);vm.runInContext(source,ctx);
 return {ctx,get,canvas,viewport,regions,calls,messages,setHit:v=>hasHit=v};
}
(async()=>{
 const h=harness();h.get('reference-drag-detail').onclick();
 assert.equal(h.ctx.spatialSourceDetails.submissionRegions()[0].reference_id,'r1','undropped crop is submitted');
 assert.equal(h.ctx.spatialSourceDetails.submissionRegions()[0].placement,undefined,'no invented 3D point');
 const dock=h.viewport.children[0],card=dock.children[0],preview=card.children[0],intent=card.children[2],place=card.children[3];
 intent.value='refine';place.onclick();h.canvas.events.pointerdown({clientX:750,clientY:350,preventDefault(){},stopImmediatePropagation(){}});
 assert.equal(h.regions[0].reference_id,'r1');assert.equal(h.ctx.spatialSourceDetails.submissionRegions().length,0,'placed crop is not duplicated');assert.equal(h.regions[0].placement.object.name,'Chair');
 assert.equal(h.regions[0].placement.scene_time_seconds,3);assert.equal(h.regions[0].placement.point[2],6);
 assert.equal(h.calls.filter(x=>x[0]==='api').length,0,'dropping must not auto-generate');
 h.get('reference-drag-detail').onclick();intent.value='add';h.setHit(false);
 preview.ondragstart({dataTransfer:{setData(){}}});h.canvas.events.drop({clientX:750,clientY:350,preventDefault(){}});
 const pins=h.viewport.children.find(n=>n.className==='source-detail-pins');
 assert.equal(pins.children.length,2,'keep each placement until submission or removal');
 assert.equal(pins.children[0].hidden,false);
 h.ctx.spatialSceneAnimation.state=()=>({clip_time_seconds:4});h.ctx.spatialSourceDetails.updatePins();
 assert.equal(pins.children[0].hidden,true,'do not mislabel another animation time');
 h.ctx.spatialSceneAnimation.state=()=>({clip_time_seconds:3});h.ctx.spatialSourceDetails.updatePins();
 assert.equal(pins.children[0].hidden,false,'returning to placement time restores pin');
 assert.equal(h.regions[1].placement.method,'screen_ray');assert.equal(h.regions[1].placement.point,undefined);
 h.get('reference-drag-detail').onclick();place.onclick();h.ctx.state.project.version='v2';
 h.canvas.events.pointerdown({clientX:750,clientY:350,preventDefault(){},stopImmediatePropagation(){}});assert.equal(h.regions.length,2,'stale version rejected');
 const v=harness(),comparison=v.get('source-video-comparison'),frameButton=comparison.children[0],overlay=comparison.children[1];
 let opened=0;v.ctx.poohAnnotations={async openSource(){opened++;}};
 await frameButton.onclick();assert.equal(opened,1,'source action opens complete-frame annotations');
 assert.equal(overlay.hidden,true,'legacy crop overlay is not activated');
 assert.equal(v.calls.filter(x=>x[0]==='api').length,0,'source entry must not upload a crop or run a model');
 delete v.ctx.poohAnnotations;await frameButton.onclick();
 assert.equal(overlay.hidden,true,'missing annotations must not silently revert to cropping');
 assert.ok(v.messages.some(x=>String(x).includes('批注工具未加载')));
 console.log('Source detail selection: letterbox/paired viewport, image drop, full-frame annotation entry, unknown depth, stale version and no implicit model call passed');
})().catch(e=>{console.error(e);process.exitCode=1;});
