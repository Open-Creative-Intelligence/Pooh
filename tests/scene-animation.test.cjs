const assert=require('node:assert/strict');
const fs=require('node:fs'),vm=require('node:vm');const ctx={};vm.createContext(ctx);vm.runInContext(fs.readFileSync(__dirname+'/../src/spatial_harness/app/web/vendor/three.min.js','utf8'),ctx);const THREE=ctx.THREE;
vm.runInContext(fs.readFileSync(__dirname+'/../src/spatial_harness/app/web/scene-animation.js','utf8'),ctx);const {player}=ctx.SpatialAnimation;
{
 const rig=new THREE.Group(),left=new THREE.Bone(),right=new THREE.Bone();
 left.name='left_arm';right.name='right_arm';rig.add(left,right);
 const position=(node,end)=>new THREE.VectorKeyframeTrack(node+'.position',[0,1],[0,0,0,end,0,0]);
 const stillQ=new THREE.QuaternionKeyframeTrack('left_arm.quaternion',[0,1],[0,0,0,1,0,0,0,-1]);
 const turn=new THREE.QuaternionKeyframeTrack('left_arm.quaternion',[0,1],[0,0,0,1,0,0,1,0]);
 const body=new THREE.AnimationClip('body skeleton',1,[position(left.name,5),turn,position(right.name,0)]);
 const sibling=new THREE.AnimationClip('rest and right arm',2,[position(left.name,0),stillQ,position(right.name,3)]);
 const rest=new THREE.AnimationClip('other rest',2,[position(left.name,0)]);
 const viewer=player(THREE,rig,[sibling,rest,body]);
 for(const t of [0,.5,2,.25]){
  viewer.seek(t);
  assert.ok(Math.abs(left.position.x-5*Math.min(1,t))<1e-6,'constant sibling actions must not dilute the animated left arm');
  assert.ok(Math.abs(right.position.x-3*Math.min(1,t))<1e-6,'a different moving binding on the sibling clip must survive');
  assert.ok(Math.abs(left.quaternion.angleTo(new THREE.Quaternion())-Math.PI*Math.min(1,t))<1e-6,'equivalent signed quaternions describe a constant orientation');
 }
 assert.equal(sibling.tracks.length,3,'source clips remain reusable');
 assert.equal(viewer.duration,2);viewer.dispose();
 const alternative=new THREE.AnimationClip('alternative',1,[position(left.name,9)]);
 const blend=player(THREE,rig,[body,alternative]);blend.seek(1);
 assert.ok(Math.abs(left.position.x-7)<1e-6,'two animated alternatives retain their original mix');
 blend.dispose();
 const held=new THREE.AnimationClip('authored different pose',1,[
  new THREE.VectorKeyframeTrack('left_arm.position',[0,1],[2,0,0,2,0,0])
 ]);
 const heldMix=player(THREE,rig,[body,rest,held]);heldMix.seek(1);
 assert.ok(Math.abs(left.position.x-3.5)<1e-6,'an intentionally different held pose retains its weight');
 heldMix.dispose();
 const offset=new THREE.AnimationClip('additive offset',1,held.tracks,THREE.AdditiveAnimationBlendMode);
 const layered=player(THREE,rig,[body,rest,offset]);layered.seek(1);
 assert.ok(Math.abs(left.position.x-7)<1e-6,'additive offsets survive removal of duplicate normal rest tracks');
 layered.dispose();
}
const root=new THREE.Group(),mesh=new THREE.Object3D();mesh.name='moving';root.add(mesh);
const clip=new THREE.AnimationClip('test',2,[new THREE.VectorKeyframeTrack('moving.position',[0,2],[0,0,0,4,0,0])]);
const p=player(THREE,root,[clip]);p.seek(1);assert.equal(mesh.position.x,2);
p.seek(3);assert.equal(mesh.position.x,4);p.seek(.5);assert.equal(mesh.position.x,1);
p.seek(-10);assert.equal(mesh.position.x,0);p.dispose();
console.log('Scene animation: interpolation, end clamp, reverse seek and cleanup passed');

// Reproduce a visible limb rejected by r128's undeformed bounding sphere.
{
 const scene=new THREE.Group(),geometry=new THREE.BoxGeometry(.3,1,.3);
 geometry.translate(20,0,-4);
 const count=geometry.attributes.position.count;
 geometry.setAttribute('skinIndex',new THREE.Uint16BufferAttribute(new Uint16Array(count*4),4));
 const weights=new Float32Array(count*4);for(let i=0;i<count;i++)weights[i*4]=1;
 geometry.setAttribute('skinWeight',new THREE.Float32BufferAttribute(weights,4));
 const limb=new THREE.SkinnedMesh(geometry,new THREE.MeshBasicMaterial({skinning:true}));
 const bone=new THREE.Bone();bone.name='testBone';limb.add(bone);limb.bind(new THREE.Skeleton([bone]));scene.add(limb);
 const background=new THREE.Mesh(new THREE.BoxGeometry(),new THREE.MeshBasicMaterial());scene.add(background);
 const cam=new THREE.PerspectiveCamera(60,1,.1,100);cam.updateMatrixWorld(true);
 const frustum=new THREE.Frustum().setFromProjectionMatrix(cam.projectionMatrix);
 const clip=new THREE.AnimationClip('enter',1,[new THREE.VectorKeyframeTrack('testBone.position',[0,1],[0,0,0,-20,0,0])]);
 const playback=player(THREE,scene,[clip]);playback.seek(1);limb.skeleton.update();
 const vertex=new THREE.Vector3().fromBufferAttribute(geometry.attributes.position,0);limb.boneTransform(0,vertex);
 assert.ok(frustum.containsPoint(vertex),'deformed limb is visible');
 assert.equal(frustum.intersectsObject(limb),false,'r128 bind bounds reject visible limb');
 assert.equal(limb.frustumCulled,false,'player prevents false rejection');
 assert.equal(background.frustumCulled,true,'static background retains culling');
 assert.equal(limb.visible,true);limb.visible=false;playback.seek(.8);assert.equal(limb.visible,false,'intentional hiding is preserved');
 playback.dispose();assert.equal(limb.frustumCulled,true,'cleanup restores original culling');
 console.log('Animated visibility: visible skinned limb survives stale rest-pose bounds');
}

const geometries=[0,1,2].map(n=>({n,dispose(){this.disposed=true;}}));
const original={};const target={geometry:original};
const frames=[{frame_index:0,clip_time_seconds:0},{frame_index:1,clip_time_seconds:.4},{frame_index:2,clip_time_seconds:.8}];
const track=ctx.SpatialAnimation.cloudPlayer(target,frames,geometries);
assert.equal(track.seek(.19).frame_index,0);assert.equal(target.geometry,geometries[0]);
assert.equal(track.seek(.39).frame_index,1);assert.equal(target.geometry,geometries[1]);
assert.equal(track.seek(.2).frame_index,0,'ties keep earlier sample');
assert.equal(track.seek(.21).frame_index,1,'nearest sample avoids old-frame lag');
assert.equal(track.seek(.4).frame_index,1);assert.equal(track.seek(99).frame_index,2);
assert.equal(track.seek(0).frame_index,0);track.dispose();assert.equal(target.geometry,original);
assert.ok(geometries.every(g=>g.disposed));
assert.throws(()=>ctx.SpatialAnimation.cloudPlayer(target,[frames[1],frames[0]],[{},{}]));
console.log('Point-cloud timeline: boundaries, reverse seek, shared origin and cleanup passed');

const pose=ctx.SpatialAnimation.sourceCameraPose(THREE,{world_to_camera:[[1,0,0,-2],[0,1,0,-3],[0,0,1,-4],[0,0,0,1]]});
assert.ok(pose.position.distanceTo(new THREE.Vector3(2,3,4))<1e-8);
const forward=new THREE.Vector3(0,0,-1).applyQuaternion(pose.quaternion);
assert.ok(forward.distanceTo(new THREE.Vector3(0,0,1))<1e-8);
console.log('Source camera: inverse extrinsics and OpenCV/OpenGL direction passed');

const chooseVideo=ctx.SpatialAnimation.sourceVideoPath;
assert.equal(chooseVideo({videos:[{path:'evidence/videos/input.mp4'}]}),'evidence/videos/input.mp4');
assert.equal(chooseVideo({videos:[]}),null);
assert.equal(chooseVideo({videos:[{path:'a'},{path:'b'}]}),null);
assert.equal(chooseVideo({synced_source_video:'selected',videos:[{path:'a'}]}),'selected');
console.log('Source video: unique input fallback and explicit selection passed');

(async()=>{
 const calibration={width:688,height:384,fx:610,fy:610,cx:344,cy:192,world_to_camera:[[1,0,0,0],[0,1,0,0],[0,0,1,0],[0,0,0,1]]};
 const packet={schema:'spatial-perception-v1',coordinates:'glTF-compatible world axes',frames:[{index:0,time_seconds:2,calibration},{index:1,time_seconds:3,calibration}]};
 const timeline=await ctx.SpatialAnimation.loadCameraTimeline({reconstruction:'evidence/reconstruction/manifest.json'},async path=>{assert.equal(path,'evidence/reconstruction/manifest.json');return packet;});
 assert.equal(timeline.time_origin_seconds,2);
 assert.equal(timeline.frames[1].clip_time_seconds,1);
 assert.equal(timeline.frames.length,2);
 assert.equal(await ctx.SpatialAnimation.loadCameraTimeline({},async()=>{throw Error('unexpected fetch');}),null);
 await assert.rejects(ctx.SpatialAnimation.loadCameraTimeline({reconstruction:'x'},async()=>({...packet,coordinates:'unknown'})));
 await assert.rejects(ctx.SpatialAnimation.loadCameraTimeline({reconstruction:'x'},async()=>({...packet,frames:[packet.frames[1],packet.frames[0]]})));
 console.log('Camera timeline: independent of cloud/video metadata, relative timestamps and invalid data passed');
})().catch(error=>{console.error(error);process.exitCode=1;});

const staticRoot=new THREE.Group();
const staticPlayer=ctx.SpatialAnimation.player(THREE,staticRoot,[],12);
assert.equal(staticPlayer.duration,12);assert.equal(staticPlayer.seek(5),5);staticPlayer.dispose();
console.log('Static candidate: source-video timeline remains available without model animation');

(async()=>{
 const elements=[];
 function element(){const children={};const e={style:{},hidden:false,checked:true,disabled:false,readyState:0,videoWidth:688,videoHeight:384,append(){},setAttribute(){},getAttribute(){},replaceChildren(){},pause(){},load(){},removeAttribute(){},addEventListener(){},querySelector(key){return children[key]||(children[key]=element());}};elements.push(e);return e;}
 const viewport=element();viewport.getBoundingClientRect=()=>({width:1600,height:900});
 const model=new THREE.Group();model.animations=[];model.add(new THREE.PerspectiveCamera(50,.75,.1,100));
 let latest;const browser={THREE,console,document:{createElement:element,getElementById:id=>id==='viewport'?viewport:null,addEventListener(){}},viewport,model,camera:new THREE.PerspectiveCamera(50,1600/900,.1,100),renderer:{domElement:element(),setViewport(...args){latest=args;}},state:{project:{id:'test',version:1,videos:[{path:'source.mp4'}]}},assetURL:p=>p,toast(){},cancelAnimationFrame(){},clearMark(){},performance:{now:()=>browser.now},now:0,requestAnimationFrame:()=>1,requestDraw(){browser.drawRequests++;},drawRequests:0,getComputedStyle:()=>({display:'none'})};browser.window=browser;browser.draw=()=>browser.spatialSceneAnimation.applyCamera();vm.createContext(browser);vm.runInContext(fs.readFileSync(__dirname+'/../src/spatial_harness/app/web/scene-animation.js','utf8'),browser);
 await browser.spatialSceneAnimation.loadedScene();assert.equal(browser.spatialSceneAnimation.state()?.follow_camera??true,true);
 const check=elements.find(e=>e.innerHTML?.includes('type="checkbox"')).querySelector('input');check.checked=false;check.onchange();
 assert.ok(latest[0]>=800,'free view stays to right of video');assert.ok(latest[2]<800,'free view is not full canvas');assert.ok(Math.abs(browser.camera.aspect-latest[2]/latest[3])<1e-9);
 browser.spatialSceneAnimation.restore({follow_camera:false,clip_time_seconds:0});assert.equal(check.checked,false);
 const video=elements.find(e=>e.id==='source-video-comparison').querySelector('video');video.duration=12;video.onloadedmetadata();check.checked=false;check.onchange();video.play=()=>Promise.resolve();elements.find(e=>e.className==='scene-animation').querySelector('button').onclick();assert.equal(check.checked,false);

 browser.spatialSceneAnimation.pause();browser.spatialSceneAnimation.setFollow(true);
 assert.equal(browser.spatialSceneAnimation.releaseCamera({temporary:true}),true);
 assert.equal(check.checked,false);elements.find(e=>e.className==='scene-animation').querySelector('button').onclick();
 assert.equal(check.checked,true,'play restores following after temporary navigation');
 browser.spatialSceneAnimation.pause();browser.spatialSceneAnimation.releaseCamera({temporary:true});check.checked=false;check.onchange();
 elements.find(e=>e.className==='scene-animation').querySelector('button').onclick();assert.equal(check.checked,false,'explicit opt-out cancels temporary restoration');
 // Releasing the source camera starts on the source pane and eases to the free pane, then stops redrawing.
 browser.spatialSceneAnimation.setFollow(true);const followed=latest.slice();assert.ok(followed[2]<700,'portrait source pane');
 browser.spatialSceneAnimation.releaseCamera({temporary:true});browser.draw();
 latest.forEach((v,i)=>assert.ok(Math.abs(v-followed[i])<1e-9,'first free frame keeps the source pane'));assert.ok(browser.drawRequests>0,'hand-over keeps drawing');
 browser.now=150;browser.draw();const middle=latest.slice();assert.ok(middle[2]>followed[2],'pane widens during the hand-over');
 browser.now=1000;browser.draw();const requests=browser.drawRequests;assert.ok(latest[2]>middle[2]);
 browser.draw();assert.equal(browser.drawRequests,requests,'no redraws after the hand-over');

 // Black and White Dragon, frame 0. The exported 768x418 camera must win over the
 // reconstruction grid (688x384) and any camera embedded in the preview model.
 const intr={width:768,height:418,fx:1462.6966,fy:1462.6966,cx:384.5581,cy:209.5543};
 const reconstruction={width:688,height:384,fx:1310.3324,fy:1319.3157,cx:344,cy:192,
  world_to_camera:[[1,0,0,0],[0,-1,0,0],[0,0,-1,0],[0,0,0,1]]};
 browser.state.project.reconstruction='manifest.json';
 browser.fetch=async()=>({ok:true,json:async()=>({schema:'spatial-perception-v1',coordinates:'glTF-compatible',
  frames:[{index:0,time_seconds:0,calibration:reconstruction}]})});
 await browser.spatialSceneAnimation.loadedScene();
 const cameraWorld=new THREE.Matrix4().set(
  1,.000669,.000429,-.000096,-.000669,1,.000099,.000079,-.000429,-.000099,1,-.000256,0,0,0,1);
 const position=new THREE.Vector3(),quaternion=new THREE.Quaternion();
 cameraWorld.decompose(position,quaternion,new THREE.Vector3());
 browser.poohSourceCameras={comparisonCameraAt:()=>({intr,pose:{position,quaternion}})};
 browser.renderer.getPixelRatio=()=>1;
 browser.draw();
 const frame=elements.find(e=>e.id==='pair-frame').style,photo=elements.find(e=>e.id==='source-video-comparison').style;
 assert.equal(photo.width,frame.width);assert.equal(photo.height,frame.height);
 const w=parseFloat(frame.width),h=parseFloat(frame.height);
 assert.ok(Math.abs(w/h-768/418)<1e-10,'left video fills the frame with object-fit:contain');
 const head=new THREE.Vector3(.02189218253,.01180714369,-.1782668382);
 const local=head.clone().applyMatrix4(cameraWorld.clone().invert());
 const expected=[(intr.cx-intr.fx*local.x/local.z)/intr.width,(intr.cy+intr.fy*local.y/local.z)/intr.height];
 const screen=head.project(browser.camera);
 const x=latest[0]+latest[2]*(1+screen.x)/2,y=900-latest[1]-latest[3]*(1+screen.y)/2;
 assert.ok(Math.abs(x-parseFloat(frame.left)-w*expected[0])<.51,'horizontal pixel in the right frame');
 assert.ok(Math.abs(y-parseFloat(frame.top)-h*expected[1])<.51,'vertical pixel in the right frame');
 console.log('Paired viewer: right-side free view; explicit camera opt-out survives restore and play; release eases from the source pane');
})().catch(error=>{console.error(error);process.exitCode=1;});

(async()=>{
 const A=ctx.SpatialAnimation,c={width:688,height:384,fx:600,fy:610,cx:330,cy:190,world_to_camera:[[1,0,0,0],[0,1,0,0],[0,0,1,0],[0,0,0,1]]};
 const packet={schema:'spatial-camera-timeline-v1',coordinates:'glTF-compatible exported model world',model_path:'work/model.glb',frames:[{index:0,time_seconds:0,calibration:c},{index:1,time_seconds:1,calibration:{...c,fx:800,fy:810,cx:350,cy:194}}]};
 const project={camera_timeline:'camera.json',reconstruction:'old.json',model:'work/model.glb'};
 const timeline=await A.loadCameraTimeline(project,async path=>{assert.equal(path,'camera.json');return packet;});
 const stills=await A.loadCameraTimeline({...project,source_kind:'published_image_sequence'},async()=>packet);
 assert.equal(A.calibrationAt(stills.frames,.57).weight,0,'held photo must not interpolate camera');
 assert.equal(A.calibrationAt(stills.frames,.999).calibration.fx,600);
 assert.equal(A.calibrationAt(stills.frames,1).calibration.fx,800,'switch at exact photo boundary');
 assert.equal(A.calibrationAt(stills.frames,32).calibration.fx,800,'hold last photo camera');
 const mid=A.calibrationAt(timeline.frames,.5).calibration;assert.equal(mid.fx,700);assert.equal(mid.fy,710);assert.equal(mid.cx,340);assert.equal(mid.cy,192);
 assert.equal(A.calibrationAt(timeline.frames,-1).calibration.fx,600);assert.equal(A.calibrationAt(timeline.frames,2).calibration.fx,800);
 const pose=A.sourceCameraPose(THREE,mid),cam=new THREE.PerspectiveCamera();cam.position.copy(pose.position);cam.quaternion.copy(pose.quaternion);cam.updateMatrixWorld(true);cam.projectionMatrix.copy(A.projectionMatrix(THREE,mid,.1,100));const point=new THREE.Vector3(1,2,10).project(cam);assert.ok(Math.abs((point.x+1)*344-410)<1e-8);assert.ok(Math.abs((1-point.y)*192-334)<1e-8);
 await assert.rejects(A.loadCameraTimeline({...project,model:'other.glb'},async()=>packet));
 await assert.rejects(A.loadCameraTimeline(project,async()=>({...packet,frames:[{index:0,time_seconds:0}]})));
 await assert.rejects(A.loadCameraTimeline(project,async()=>({...packet,frames:[packet.frames[0],{...packet.frames[1],calibration:{...c,width:700}}]})));
 console.log('Independent camera: version binding, dynamic intrinsics, projection and missing-frame validation passed');
})().catch(error=>{console.error(error);process.exitCode=1;});

(async()=>{
 const elements=[];function element(){const children={};const e={style:{},hidden:false,checked:true,disabled:false,readyState:0,videoWidth:688,videoHeight:384,append(){},setAttribute(){},getAttribute(){},replaceChildren(){},pause(){},load(){},removeAttribute(){},addEventListener(){},querySelector(key){return children[key]||(children[key]=element());}};elements.push(e);return e;}
 const viewport=element();viewport.getBoundingClientRect=()=>({width:1600,height:900});
 const model=new THREE.Group();model.animations=[];model.add(new THREE.PerspectiveCamera(50,688/384,.1,100));
 let frameCallback,cancelled=0;const browser={THREE,console,document:{createElement:element,getElementById:id=>id==='viewport'?viewport:null,addEventListener(){}},viewport,model,camera:new THREE.PerspectiveCamera(),renderer:{domElement:element(),setViewport(){}},state:{project:{id:'sync',version:1,videos:[{path:'input.mp4'}]}},assetURL:p=>p,toast(){},cancelAnimationFrame(){},clearMark(){},performance:{now:()=>browser.now},now:0,requestAnimationFrame:()=>1,requestDraw(){browser.drawRequests++;},drawRequests:0,getComputedStyle:()=>({display:'none'})};browser.window=browser;browser.draw=()=>{};vm.createContext(browser);vm.runInContext(fs.readFileSync(__dirname+'/../src/spatial_harness/app/web/scene-animation.js','utf8'),browser);
 await browser.spatialSceneAnimation.loadedScene();const video=elements.find(e=>e.id==='source-video-comparison').querySelector('video');video.requestVideoFrameCallback=cb=>{frameCallback=cb;return 1;};video.cancelVideoFrameCallback=()=>{cancelled++;};video.duration=12;video.currentTime=0;video.readyState=2;video.onloadedmetadata();
 video.currentTime=1.08;frameCallback(0,{mediaTime:1});assert.equal(browser.spatialSceneAnimation.state().clip_time_seconds,1,'animation uses displayed frame, not decoder clock');assert.equal(video.currentTime,1.08,'frame updates must not seek the video');
 video.seeking=true;frameCallback(0,{mediaTime:2});assert.equal(browser.spatialSceneAnimation.state().clip_time_seconds,1,'buffering retains displayed model');video.seeking=false;
 const slider=elements.find(e=>e.className==='scene-animation').querySelector('input');slider.value=1.1;slider.oninput();assert.equal(video.currentTime,1.1,'small explicit seeks are not ignored');frameCallback(0,{mediaTime:1.0666667});assert.equal(browser.spatialSceneAnimation.state().clip_time_seconds,1.0666667,'paused seek aligns to decoded frame');
 browser.spatialSceneAnimation.dispose();assert.equal(cancelled,1);console.log('Video frame sync: presentation timestamps, no feedback seeks, buffering, precise scrub and cleanup passed');
})().catch(error=>{console.error(error);process.exitCode=1;});

assert.equal(ctx.SpatialAnimation.nearestFrameAt([{clip_time_seconds:0},{clip_time_seconds:.5},{clip_time_seconds:1.6}],1.2),2,'uses actual nonuniform timestamps');
assert.equal(ctx.SpatialAnimation.nearestFrameAt([{clip_time_seconds:0}],9),0);

(async()=>{
 const elements=[];
 function element(){const children={};const e={style:{},hidden:false,checked:true,disabled:false,readyState:0,videoWidth:640,videoHeight:360,append(){},setAttribute(){},getAttribute(){},replaceChildren(){},pause(){},load(){},removeAttribute(){},addEventListener(){},querySelector(k){return children[k]||(children[k]=element());}};elements.push(e);return e;}
 const viewport=element();viewport.getBoundingClientRect=()=>({width:1600,height:900});
 const model=new THREE.Group(),moving=new THREE.Object3D();moving.name='actor';model.add(moving);model.animations=[new THREE.AnimationClip('motion',2,[new THREE.VectorKeyframeTrack('actor.position',[0,2],[0,0,0,2,0,0])])];
 let frameCallback;const frames=[0,.5,1].map((t,i)=>({frame_index:i,clip_time_seconds:t,path:`evidence/frame-${i}.ply`}));
 const browser={THREE,console,document:{createElement:element,getElementById:id=>id==='viewport'?viewport:null,addEventListener(){}},viewport,model,cloud:{geometry:{}},readPLY:()=>({dispose(){}}),fetch:async url=>url.includes('sequence')?{ok:true,json:async()=>({frames})}:{ok:true,arrayBuffer:async()=>new ArrayBuffer(0)},camera:new THREE.PerspectiveCamera(),renderer:{domElement:element(),setViewport(){}},state:{project:{id:'cloud-sync',version:1,cloud_sequence:'evidence/sequence.json',videos:[{path:'input.mp4'}]}},assetURL:p=>p,toast(e){throw Error(e);},cancelAnimationFrame(){},clearMark(){},performance:{now:()=>browser.now},now:0,requestAnimationFrame:()=>1,requestDraw(){browser.drawRequests++;},drawRequests:0,getComputedStyle:()=>({display:'none'})};browser.window=browser;browser.draw=()=>{};vm.createContext(browser);vm.runInContext(fs.readFileSync(__dirname+'/../src/spatial_harness/app/web/scene-animation.js','utf8'),browser);
 await browser.spatialSceneAnimation.loadedScene();const video=elements.find(e=>e.id==='source-video-comparison').querySelector('video');video.requestVideoFrameCallback=cb=>{frameCallback=cb;return 1;};video.cancelVideoFrameCallback=()=>{};video.duration=2;video.currentTime=0;video.readyState=2;video.onloadedmetadata();frameCallback(0,{mediaTime:.39});
 assert.equal(browser.spatialSceneAnimation.state().clip_time_seconds,.39);assert.equal(browser.spatialSceneAnimation.state().cloud_time_seconds,.5);assert.ok(Math.abs(browser.spatialSceneAnimation.state().cloud_offset_seconds-.11)<1e-8);
 const visibility=elements.find(e=>e.innerHTML?.includes('显示点云'));assert.equal(visibility.hidden,false);const checkbox=visibility.querySelector('input');browser.spatialAlignment={setOverlay(value){browser.cloud.visible=value;browser.spatialSceneAnimation.syncCloudVisibility(value);}};checkbox.checked=false;checkbox.onchange();frameCallback(0,{mediaTime:.45});assert.equal(browser.cloud.visible,false,'timeline updates must not re-enable point cloud');browser.spatialSceneAnimation.syncCloudVisibility(true);assert.equal(checkbox.checked,true,'sidebar changes synchronize playback control');
 const snap=elements.find(e=>e.textContent==='跳到点云采样帧');assert.equal(snap.hidden,false);snap.onclick();assert.equal(video.currentTime,.5);assert.equal(browser.spatialSceneAnimation.state().clip_time_seconds,.5);assert.equal(browser.spatialSceneAnimation.state().cloud_offset_seconds,0);
 console.log('Cloud comparison: nearest timestamp disclosed; explicit pause/snap aligns source video and model');
})().catch(error=>{console.error(error);process.exitCode=1;});

{
 const geos=[0,1].map(x=>new THREE.BufferGeometry().setAttribute('position',new THREE.Float32BufferAttribute([x,0,0],3)));
 const original=new THREE.BufferGeometry(),material=new THREE.PointsMaterial({opacity:.6,transparent:true,size:2});const points=new THREE.Points(original,material);
 const sequence=ctx.SpatialAnimation.cloudPlayer(points,[{frame_index:0,clip_time_seconds:0},{frame_index:1,clip_time_seconds:.5}],geos,{THREE,smooth:true});
 const frame=sequence.seek(.125);assert.equal(frame.display_mode,'crossfade');assert.equal(points.children.length,1);assert.equal(points.geometry,geos[0]);assert.equal(points.children[0].geometry,geos[1]);
 points.onBeforeRender();assert.ok(Math.abs(material.opacity-.45)<1e-8);assert.ok(Math.abs(points.children[0].material.opacity-.15)<1e-8);points.onAfterRender();assert.equal(material.opacity,.6);
 assert.equal(geos[0].attributes.position.getX(0),0);assert.equal(geos[1].attributes.position.getX(0),1,'no fake point correspondences or position morphing');
 assert.equal(sequence.seek(.5).display_mode,'sample');assert.equal(points.children[0].visible,false);
 sequence.setSmooth(false);assert.equal(sequence.seek(.3).display_mode,'sample');assert.equal(points.geometry,geos[1]);assert.equal(points.children[0].visible,false);
 sequence.setSmooth(true);sequence.seek(.1);sequence.dispose();assert.equal(points.children.length,0);assert.equal(points.geometry,original);assert.equal(material.opacity,.6);
 console.log('Cloud smoothing: weighted real-frame crossfade, exact samples, toggle, unchanged coordinates and cleanup passed');
}

// Leaving the source camera eases into free orbit: the first frame matches the source view, the last is free orbit.
{
 const A=ctx.SpatialAnimation;
 assert.equal(A.releaseEase(0),0);assert.equal(A.releaseEase(1),1);assert.equal(A.releaseEase(2),1);assert.equal(A.releaseEase(-1),0);
 assert.ok(A.releaseEase(.5)>.5,'eases out');
 const from={left:100,top:50,width:300,height:400,photo:{left:0,top:50,width:300,height:400}};
 const to={left:340,top:60,width:600,height:380,photo:{left:20,top:60,width:300,height:380}};
 const plain=o=>JSON.parse(JSON.stringify(o));assert.deepEqual(plain(A.mixLayout(from,to,0)),from);assert.deepEqual(plain(A.mixLayout(from,to,1)),to);
 assert.equal(A.mixLayout(from,to,.5).width,450);assert.equal(A.mixLayout(from,to,.5).photo.left,10);
 // Source lens with an off-centre principal point; free orbit at the same vertical FOV but another aspect.
 const source=A.projectionMatrix(THREE,{width:1000,height:1500,fx:1200,fy:1200,cx:530,cy:700},.1,100).toArray();
 const fov=A.verticalFov(source);assert.ok(Math.abs(fov-2*Math.atan(750/1200)*180/Math.PI)<1e-9);
 const free=new THREE.PerspectiveCamera(fov,1.5,.1,100);free.updateProjectionMatrix();
 const start=A.blendProjection(free.projectionMatrix.clone().elements,source,0);
 assert.ok(Math.abs(start[5]-source[5])<1e-9&&Math.abs(start[8]-source[8])<1e-9&&Math.abs(start[9]-source[9])<1e-9,'starts on the source lens');
 assert.ok(Math.abs(start[0]/start[5]-1/1.5)<1e-9,'square pixels at the current aspect');
 const end=A.blendProjection(free.projectionMatrix.clone().elements,source,1);
 free.projectionMatrix.elements.forEach((v,i)=>assert.ok(Math.abs(end[i]-v)<1e-9,'ends on free orbit'));
 // Roll: lookAt + rotateZ(roll) reproduces a rolled source camera; a level camera has no roll.
 const cam=new THREE.PerspectiveCamera();cam.position.set(2,1,3);cam.lookAt(0,.4,0);
 assert.ok(Math.abs(A.cameraRoll(THREE,cam.quaternion))<1e-9,'level camera');
 cam.rotateZ(.3);const roll=A.cameraRoll(THREE,cam.quaternion);assert.ok(Math.abs(roll-.3)<1e-9);
 const orbit=new THREE.PerspectiveCamera();orbit.position.copy(cam.position);orbit.lookAt(0,.4,0);orbit.rotateZ(roll);
 assert.ok(orbit.quaternion.angleTo(cam.quaternion)<1e-9,'roll restores the source orientation');
 console.log('Source camera release: eased layout, lens and roll start on the source view and end on free orbit');
}
