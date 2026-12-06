/* Viewport backdrop, the same in every view mode:
   - a sky dome: near-black at the zenith, a soft lavender glow along the horizon, darker below, dithered so the
     gradient never bands;
   - a fine ground grid under the model, scaled to the scene and fading out with distance, so the model
     stands on a floor instead of floating in a flat colour. */
'use strict';
(()=>{
 if(window.poohBackdrop||typeof THREE==='undefined')return;
 const root=new THREE.Group();root.name='Pooh backdrop';root.userData.referenceHelper=true;scene.add(root);

 const sky=new THREE.Mesh(new THREE.SphereGeometry(1,48,24),new THREE.ShaderMaterial({
  side:THREE.BackSide,depthWrite:false,depthTest:false,
  uniforms:{},
  vertexShader:'varying vec3 vDir;void main(){vDir=normalize(position);vec4 p=projectionMatrix*modelViewMatrix*vec4(position,1.);gl_Position=p.xyww;}',
  fragmentShader:`varying vec3 vDir;
   float hash(vec2 p){return fract(sin(dot(p,vec2(12.9898,78.233)))*43758.5453);}
   void main(){
    float y=vDir.y;
    vec3 zenith=vec3(.040,.042,.052), horizon=vec3(.118,.112,.150), ground=vec3(.030,.031,.037);
    vec3 c=y>0.?mix(horizon,zenith,pow(clamp(y,0.,1.),.55)):mix(horizon,ground,pow(clamp(-y*3.,0.,1.),.7));
    c+=vec3(.10,.085,.16)*exp(-abs(y)*14.)*.35;            // thin glow right on the horizon
    c+=(hash(gl_FragCoord.xy)-.5)/255.*1.5;                  // dither
    gl_FragColor=vec4(c,1.);
   }`}));
 sky.renderOrder=-1000;sky.frustumCulled=false;
 sky.onBeforeRender=(r,s,cam)=>{sky.position.copy(cam.position);sky.scale.setScalar(cam.far*.9);sky.updateMatrixWorld();};
 root.add(sky);

 const grid=new THREE.Mesh(new THREE.PlaneGeometry(1,1),new THREE.ShaderMaterial({
  transparent:true,depthWrite:false,extensions:{derivatives:true},
  uniforms:{cell:{value:1},center:{value:new THREE.Vector2()},fadeNear:{value:5},fadeFar:{value:30}},
  vertexShader:'varying vec2 vXZ;void main(){vec4 w=modelMatrix*vec4(position,1.);vXZ=w.xz;gl_Position=projectionMatrix*viewMatrix*w;}',
  fragmentShader:`varying vec2 vXZ;uniform float cell,fadeNear,fadeFar;uniform vec2 center;
   float lines(vec2 p,float size){vec2 g=abs(fract(p/size-.5)-.5)/fwidth(p/size);return 1.-min(min(g.x,g.y),1.);}
   void main(){
    float minor=lines(vXZ,cell),major=lines(vXZ,cell*5.);
    float d=length(vXZ-center),fade=1.-smoothstep(fadeNear,fadeFar,d);
    float a=(minor*.045+major*.08)*fade;
    float pool=exp(-pow(d/fadeNear,2.)*1.4)*.05;            // faint light pool under the model
    gl_FragColor=vec4(mix(vec3(.75,.72,.95),vec3(1.),.5),a+pool);
   }`}));
 grid.rotation.x=-Math.PI/2;grid.renderOrder=-999;grid.userData.referenceHelper=true;
 root.add(grid);

 // Fit the grid to whatever is shown: floor at its lowest point, cell size a round number for its size.
 let fitted=null;
 function fitGrid(){
  const target=(typeof model!=='undefined'&&model)||(typeof cloud!=='undefined'&&cloud)||null;
  if(target===fitted)return;fitted=target;
  if(!target){grid.visible=false;return;}
  const box=new THREE.Box3().setFromObject(target);if(box.isEmpty()){grid.visible=false;return;}
  const size=box.getSize(new THREE.Vector3()),c=box.getCenter(new THREE.Vector3()),r=Math.max(size.x,size.z,size.y*.5,.1);
  const cell=Math.pow(10,Math.floor(Math.log10(r/8)));
  grid.visible=true;grid.position.set(c.x,box.min.y-r*.002,c.z);grid.scale.setScalar(r*14);grid.updateMatrixWorld();
  const u=grid.material.uniforms;u.cell.value=cell;u.center.value.set(c.x,c.z);u.fadeNear.value=r*.9;u.fadeFar.value=r*5;
 }
 (function loop(){fitGrid();requestAnimationFrame(loop);})();
 renderer.setClearColor(0x0a0b0e,1);
 window.poohBackdrop={root,grid,sky,refit(){fitted=null;fitGrid();}};
 if(typeof draw==='function')draw();
})();
