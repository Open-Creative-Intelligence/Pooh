/* Pure camera/path math shared by the editor, exports and provider requests. */
(function(root){
 const copy=v=>JSON.parse(JSON.stringify(v));
 function validateCamera(c){return c&&[...c.position||[],...c.quaternion||[],c.fov,c.time].every(Number.isFinite)&&c.position.length===3&&c.quaternion.length===4&&c.fov>0&&c.fov<180;}
 // Shot keys may include a target [x,y,z], focal length (mm, 36 mm frame on the long side),
 // ease ('smooth' | 'linear', for the move to the next key) and aspect. When every key has a target the path
 // runs on a centripetal Catmull-Rom curve through the positions, aims at the interpolated target and eases
 // per segment, so preview, playback, MP4 and provider frames all follow the same move.
 function verticalFov(focal,aspect=16/9){const long=18/focal;return 2*Math.atan(aspect>=1?long/aspect:long)*180/Math.PI;}
 function focalFor(fov,aspect=16/9){const half=Math.tan(fov*Math.PI/360);return 18/(aspect>=1?half*aspect:half);}
 function aim(T,position,target){const m=new T.Matrix4().lookAt(new T.Vector3(...position),new T.Vector3(...target),new T.Vector3(0,1,0));return new T.Quaternion().setFromRotationMatrix(m).toArray();}
 const isShotKey=k=>validateCamera(k)&&Array.isArray(k.target)&&k.target.length===3&&k.target.every(Number.isFinite);
 function shotSample(T,keys,time){
  const ks=keys.filter(isShotKey).slice().sort((a,b)=>a.time-b.time);if(!ks.length)return null;
  let i=ks.length-1,u=0;
  if(time<=ks[0].time)i=0;else for(let j=0;j<ks.length-1;j++)if(time<=ks[j+1].time){i=j;const a=ks[j],b=ks[j+1];u=b.time>a.time?(time-a.time)/(b.time-a.time):1;if(a.ease!=='linear')u=u*u*(3-2*u);break;}
  const a=ks[i],b=ks[Math.min(i+1,ks.length-1)];
  const position=ks.length<2?a.position.slice():new T.CatmullRomCurve3(ks.map(k=>new T.Vector3(...k.position)),false,'centripetal').getPoint(Math.min(1,(i+u)/(ks.length-1))).toArray();
  const target=new T.Vector3(...a.target).lerp(new T.Vector3(...b.target),u).toArray();
  const aspect=a.aspect||16/9,focal=Number.isFinite(a.focal)&&Number.isFinite(b.focal)?a.focal+(b.focal-a.focal)*u:null;
  const roll=(a.roll||0)+((((b.roll||0)-(a.roll||0)+540)%360)-180)*u,quaternion=roll?new T.Quaternion(...aim(T,position,target)).multiply(new T.Quaternion().setFromAxisAngle(new T.Vector3(0,0,1),roll*Math.PI/180)).toArray():aim(T,position,target);
  return {...copy(a),time,position,target,roll,quaternion,focal,fov:focal?verticalFov(focal,aspect):a.fov+(b.fov-a.fov)*u};
 }
 function samplePath(T,keys,time){
  if(keys.length&&keys.every(isShotKey))return shotSample(T,keys,time);
  const sorted=keys.filter(validateCamera).slice().sort((a,b)=>a.time-b.time);if(!sorted.length)return null;
  let a=sorted[0],b=a;for(const k of sorted){if(k.time<=time)a=k;if(k.time>=time){b=k;break;}b=k;}
  const u=b.time>a.time?Math.max(0,Math.min(1,(time-a.time)/(b.time-a.time))):0;
  return {...copy(a),time,position:new T.Vector3(...a.position).lerp(new T.Vector3(...b.position),u).toArray(),quaternion:new T.Quaternion(...a.quaternion).normalize().slerp(new T.Quaternion(...b.quaternion).normalize(),u).toArray(),fov:a.fov+(b.fov-a.fov)*u};
 }
 function serializeCamera(c,width=1280,height=720){
  const f=height/(2*Math.tan(c.fov*Math.PI/360));return {extrinsics:{position:c.position,quaternion:c.quaternion,coordinateSystem:'rub'},intrinsics:{fx:f,fy:f,cx:width/2,cy:height/2,width,height}};
 }
 function pathFrames(T,keys,fps=24){
  if(keys.length<2)throw Error('请至少保存两个镜头');const duration=Math.max(...keys.map(k=>k.time));if(duration<=0||duration>60)throw Error('镜头路径时长需要在 0–60 秒之间');
  const count=Math.ceil(duration*fps)+1;if(count>1440)throw Error('镜头帧数超过 1440，请缩短路径');
  return Array.from({length:count},(_,i)=>serializeCamera(samplePath(T,keys,Math.min(duration,i/fps))));
 }
 function decodePackedDepth(bytes,near,far){
  const out=new Float32Array(bytes.length/4);for(let i=0;i<out.length;i++){const j=i*4,d=(bytes[j]/16777216+bytes[j+1]/65536+bytes[j+2]/256+bytes[j+3])/256;out[i]=d>.999999?0:near*far/(far-d*(far-near));}return out;
 }
 function encodeLogDepth(values){
  let min=Infinity,max=0;for(const v of values)if(Number.isFinite(v)&&v>0){min=Math.min(min,v);max=Math.max(max,v);}
  if(!max)throw Error('当前相机没有看到几何，请先调整视角');const denominator=Math.log(max/min),pixels=new Uint8Array(values.length);
  for(let i=0;i<values.length;i++){const v=values[i];pixels[i]=v>0&&Number.isFinite(v)?Math.max(1,Math.min(255,Math.round(denominator?255*(1-Math.log(v/min)/denominator):255))):0;}
  return {pixels,zMin:min,zMax:max};
 }

 // Camera-only rehearsal: preserve the first frame and vary camera transforms, not scene geometry.
 function presetPath(T,start,focus,kind,duration=6,strength=.5){
  if(!validateCamera(start)||!Array.isArray(focus)||focus.length!==3||!focus.every(Number.isFinite))throw Error('当前机位不可用');
  if(!['orbit','push','pull','truck','crane'].includes(kind))throw Error('未知运镜预设');
  if(!Number.isFinite(duration)||duration<1||duration>30||!Number.isFinite(strength)||strength<=0||strength>1)throw Error('请检查运镜时长和幅度');
  const origin=new T.Vector3(...start.position),center=new T.Vector3(...focus),base=new T.Quaternion(...start.quaternion).normalize();
  const radius=origin.distanceTo(center);if(radius<.05)throw Error('请先拉开相机与目标的距离');
  const forward=new T.Vector3(0,0,-1).applyQuaternion(base),right=new T.Vector3(1,0,0).applyQuaternion(base);
  const labels={orbit:'环绕',push:'推进',pull:'拉远',truck:'横移',crane:'升起'};
  return Array.from({length:61},(_,i)=>{
   const t=i/60,u=t*t*(3-2*t),p=origin.clone(),q=base.clone();
   if(kind==='orbit'){const r=new T.Quaternion().setFromAxisAngle(new T.Vector3(0,1,0),Math.PI*strength*u);p.sub(center).applyQuaternion(r).add(center);q.premultiply(r);}
   else if(kind==='push'||kind==='pull')p.addScaledVector(forward,(kind==='push'?1:-1)*radius*.6*strength*u);
   else if(kind==='truck')p.addScaledVector(right,radius*.6*strength*u);
   else p.y+=radius*.5*strength*u;
   return {id:'preset-'+kind+'-'+i,name:labels[kind]+' '+(i+1),position:p.toArray(),quaternion:q.toArray(),fov:start.fov,time:duration*t,source:'authored'};
  });
 }
 const api={presetPath,samplePath,shotSample,isShotKey,verticalFov,focalFor,aim,serializeCamera,pathFrames,decodePackedDepth,encodeLogDepth,validateCamera};if(typeof module!=='undefined')module.exports=api;root.PoohStudioCore=api;
})(typeof globalThis!=='undefined'?globalThis:this);
