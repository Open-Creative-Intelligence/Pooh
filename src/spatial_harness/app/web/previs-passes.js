/* Depth and normal pictures of the stage, for video tools that take them as a guide. Every mesh gets the pass material in
   its own variant (bones, morphs, sides), because one shared override would leave skinned people in their rest pose.
   Depth is inverse depth: white is the nearest thing of the shot, black is far or nothing. Normals are in view space. */
'use strict';
(()=>{
 if(window.poohPasses)return;const made=new Map(),near={value:1},range={value:new THREE.Vector2(.1,1000)};
 function material(kind,mesh){
  const own=Array.isArray(mesh.material)?mesh.material[0]:mesh.material,skin=!!mesh.isSkinnedMesh,morph=!!mesh.morphTargetInfluences?.length,side=own?.side??THREE.FrontSide,flat=!!own?.flatShading&&kind==='normal',key=[kind,skin,morph,side,flat].join();
  if(made.has(key))return made.get(key);let m;
  if(kind==='normal')m=new THREE.MeshNormalMaterial({side,flatShading:flat,skinning:skin,morphTargets:morph,morphNormals:morph});
  else{
   m=new THREE.MeshDepthMaterial({side,skinning:skin,morphTargets:morph,depthPacking:kind==='packed'?THREE.RGBADepthPacking:THREE.BasicDepthPacking});
   if(kind==='depth')m.onBeforeCompile=s=>{
    s.uniforms.poohNear=near;s.uniforms.poohRange=range;
    s.fragmentShader='uniform float poohNear;uniform vec2 poohRange;\n'+s.fragmentShader.replace('gl_FragColor = vec4( vec3( 1.0 - fragCoordZ ), opacity );','float poohD = poohRange.x * poohRange.y / ( poohRange.y - fragCoordZ * ( poohRange.y - poohRange.x ) ); gl_FragColor = vec4( vec3( clamp( poohNear / poohD, 0.0, 1.0 ) ), 1.0 );');
    if(!s.fragmentShader.includes('poohD'))throw Error('深度材质不可用');
   };
  }
  m.blending=THREE.NoBlending;made.set(key,m);return m;
 }
 /* Draw with a pass: work() renders while every mesh wears the pass and everything that is not a mesh is hidden. */
 function dressed(kind,cam,work){
  const was=[];range.value.set(cam.near,cam.far);
  scene.traverse(o=>{
   if(o.isMesh){const own=Array.isArray(o.material)?o.material[0]:o.material;if(own&&(own.visible===false||own.transparent&&own.opacity<.15||own.depthWrite===false)){was.push([o,null,o.visible]);o.visible=false;}else{was.push([o,o.material,null]);o.material=material(kind,o);}}
   else if(o.isPoints||o.isLine||o.isSprite){was.push([o,null,o.visible]);o.visible=false;}
  });
  try{return work();}finally{for(const [o,m,v] of was){if(m)o.material=m;else o.visible=v;}}
 }
 const W=96,H=54,target=new THREE.WebGLRenderTarget(W,H),bytes=new Uint8Array(W*H*4);
 /* How near the nearest things are (a low percentile, so one hand at the lens does not set it). render(cam) draws the shot. */
 function nearest(cam,render){
  const old=renderer.getRenderTarget(),color=renderer.getClearColor(new THREE.Color()),alpha=renderer.getClearAlpha(),out=[];
  try{renderer.setRenderTarget(target);renderer.setClearColor(0xffffff,1);renderer.clear();dressed('packed',cam,()=>render(cam));renderer.readRenderTargetPixels(target,0,0,W,H,bytes);}
  finally{renderer.setRenderTarget(old);renderer.setClearColor(color,alpha);}
  for(let i=0;i<bytes.length;i+=4){const z=(bytes[i]/(256*256*256)+bytes[i+1]/(256*256)+bytes[i+2]/256+bytes[i+3])/256;if(z<.99999&&z>0)out.push(cam.near*cam.far/(cam.far-z*(cam.far-cam.near)));}
  if(out.length<20)return null;out.sort((a,b)=>a-b);return out[Math.floor(out.length*.02)];
 }
 window.poohPasses={dressed,nearest,setNear(v){near.value=v;},BACK:{depth:0x000000,normal:0x8080ff}};
})();
