/* Scene lights in Textured view use Blender's exported values, inverse-square falloff, soft shadows and ambient
   world lighting. Convert point and spot lights with W/4π and sun lights with W/m². The white and wire views use
   the viewer's even light. */
'use strict';
((root,make)=>{const core=make();if(typeof module==='object'&&module.exports)module.exports=core;root.PoohLights=core;})(typeof window==='undefined'?globalThis:window,()=>({
 // Blender value → physical three.js intensity (cd for point/spot, lx for sun), as Blender's glTF exporter converts them.
 convert(kind,watts){const w=Math.max(0,Number(watts)||0);return kind==='sun'?w:w/(4*Math.PI);},
 // How the viewer renders: Blender-like when the textured scene brings lights, otherwise its own even light.
 /* How the viewer renders. With the scene's own lights in the textured view: Blender's world light as an even ambient
    (a uniform world of radiance L lights a diffuse surface to albedo×L, which needs intensity π in three.js), Blender's
    view transform (Standard → no tone curve, AgX/Filmic → ACES), and none of the viewer's own lights. */
 /* Raise the ambient world light to approximate indirect lighting in the real-time viewer. */
 look(hasOwn,textured,world){const BOUNCE=2.5;
  if(!(hasOwn&&textured))return {physical:false,shadows:false,tone:null,exposure:null,ambient:null,own:[1,1,1]};
  const view=world?.view||'AgX',stops=Number(world?.exposure)||0,standard=view==='Standard'||view==='Raw';
  const rgb=Array.isArray(world?.rgb)&&world.rgb.length===3&&world.rgb.every(Number.isFinite)?world.rgb.map(v=>Math.max(0,v)):[.05,.05,.05];
  return {physical:true,shadows:true,tone:standard?'none':'aces',exposure:(standard?1:1.2)*2**stops,ambient:{rgb,intensity:Math.PI*BOUNCE},own:[1,0,0]};
 },
}));
if(typeof window!=='undefined'&&window.THREE&&typeof hemi!=='undefined'&&!window.poohSceneLights)(()=>{
 const L=window.PoohLights,own=[hemi,sun,fill],full=own.map(l=>l.intensity),exposure=renderer.toneMappingExposure,tone=renderer.toneMapping,sky=hemi.color.clone(),ground=hemi.groundColor.clone();
 renderer.shadowMap.type=THREE.PCFSoftShadowMap;
 let seen=null,lights=[],state_='',world=null;
 function gather(){
  lights=[];world=null;if(!model)return;const u=model.userData||{},raw=u.pooh_light_units==='blender_raw';if(raw)world={rgb:u.pooh_world,view:u.pooh_view,exposure:u.pooh_exposure};
  model.traverse(o=>{
   if(o.isMesh&&!o.userData.poohShadowSet){o.userData.poohShadowSet=true;o.castShadow=o.receiveShadow=true;}
   if(!o.isLight)return;lights.push(o);if(o.userData.poohConverted)return;o.userData.poohConverted=true;
   if(raw)o.intensity=L.convert(o.isDirectionalLight?'sun':'point',o.intensity);
   if(!o.isDirectionalLight){o.decay=2;o.distance=0;}
   o.shadow.mapSize.set(1024,1024);o.shadow.bias=-0.0005;o.shadow.normalBias=.02;
   if(o.isDirectionalLight){const box=new THREE.Box3().setFromObject(model),r=box.getSize(new THREE.Vector3()).length()/2,c=box.getCenter(new THREE.Vector3());
    o.updateMatrixWorld(true);const from=o.getWorldPosition(new THREE.Vector3()),d=o.target.getWorldPosition(new THREE.Vector3()).sub(from).normalize();o.position.copy(o.parent.worldToLocal(c.clone().addScaledVector(d,-r*2)));
    o.parent.add(o.target);o.target.position.copy(o.parent.worldToLocal(c.clone()));Object.assign(o.shadow.camera,{left:-r,right:r,top:r,bottom:-r,near:.01,far:r*4});o.shadow.camera.updateProjectionMatrix();}
   else if(o.isSpotLight&&!o.target.parent)o.add(o.target);
  });
 }
 function apply(){
  if(model!==seen){seen=model;gather();}
  const textured=(document.querySelector('.viewport-panel')?.dataset.displayMode||'textured')==='textured',v=L.look(lights.length>0,textured,world);
  own.forEach((l,i)=>{l.intensity=full[i]*v.own[i];});
  if(v.ambient){hemi.color.setRGB(...v.ambient.rgb);hemi.groundColor.setRGB(...v.ambient.rgb);hemi.intensity=v.ambient.intensity;}else{hemi.color.copy(sky);hemi.groundColor.copy(ground);}
  for(const l of lights){l.visible=textured;l.castShadow=v.shadows;}
  renderer.shadowMap.enabled=v.shadows;renderer.toneMappingExposure=v.exposure??exposure;
  renderer.toneMapping=v.tone==='none'?THREE.NoToneMapping:v.tone==='aces'?THREE.ACESFilmicToneMapping:tone;
  const key=v.physical+'|'+v.shadows+'|'+v.tone;
  if(key!==state_){state_=key;renderer.physicallyCorrectLights=v.physical;scene.traverse(o=>{if(o.material)for(const m of [].concat(o.material))m.needsUpdate=true;});}
 }
 const base=window.draw;window.draw=function(){apply();return base.apply(this,arguments);};
 window.poohSceneLights={refresh(){seen=null;requestDraw?.();},info:()=>({count:lights.length,physical:renderer.physicallyCorrectLights,shadows:renderer.shadowMap.enabled,exposure:renderer.toneMappingExposure,tone:renderer.toneMapping,world,base:own.map(l=>+l.intensity.toFixed(2)),lights:lights.map(l=>({type:l.type,intensity:+l.intensity.toFixed(2),visible:l.visible}))})};
})();
