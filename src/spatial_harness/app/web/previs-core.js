/* Versioned, non-executable shot data shared by UI, import and playback. */
(function(root){
 const finite=x=>typeof x==='number'&&Number.isFinite(x),vec=a=>Array.isArray(a)&&a.length===3&&a.every(x=>finite(x)&&Math.abs(x)<=1e6);
 function validate(plan){
  if(!plan||plan.schema_version!=='spatial.previs.v1'||!Array.isArray(plan.characters)||plan.characters.length>30||!Array.isArray(plan.shots)||!plan.shots.length||plan.shots.length>12)throw Error('无效分镜格式或数量');
  const ids=new Set();for(const c of plan.characters){if(!/^[A-Za-z0-9_-]{1,80}$/.test(c.id)||ids.has(c.id)||typeof c.name!=='string'||!c.name.length||c.name.length>60||!vec(c.position)||!finite(c.height)||c.height<.1||c.height>100||!finite(c.yaw)||!/^#[0-9a-f]{6}$/i.test(c.color)||!['stand','sit','wave','point'].includes(c.pose))throw Error('角色数据无效');ids.add(c.id);}
  let total=0;for(const s of plan.shots){if(typeof s.name!=='string'||!s.name.length||s.name.length>80||!finite(s.duration)||s.duration<1||s.duration>120||!Array.isArray(s.tracks)||s.tracks.length>30)throw Error('镜头数据无效');total+=s.duration;
   function keys(a,isCamera){if(!Array.isArray(a)||a.length<2||a.length>(isCamera?256:64)||a[0].time!==0||Math.abs(a.at(-1).time-s.duration)>1e-6)throw Error('时间轴必须覆盖完整镜头');a.forEach((k,i)=>{if(!finite(k.time)||k.time<0||k.time>s.duration||i&&k.time<=a[i-1].time||!vec(k.position))throw Error('关键帧时间或位置无效');if(isCamera){if(!vec(k.target)||!finite(k.fov)||k.fov<10||k.fov>120||Math.hypot(...k.position.map((x,j)=>x-k.target[j]))<1e-6)throw Error('机位无效');}else if(!finite(k.yaw))throw Error('角色朝向无效');});}
   keys(s.keys,true);const tracked=new Set();for(const t of s.tracks){if(!ids.has(t.character_id)||tracked.has(t.character_id))throw Error('角色轨道引用无效');tracked.add(t.character_id);keys(t.keys,false);}
  }if(total>600)throw Error('分镜总长最多 600 秒');return JSON.parse(JSON.stringify(plan));
 }
 function actorAt(keys,time){if(!keys.length)return null;if(time<=keys[0].time)return keys[0];for(let i=1;i<keys.length;i++)if(time<=keys[i].time){const a=keys[i-1],b=keys[i],u=(time-a.time)/(b.time-a.time),delta=((b.yaw-a.yaw+180)%360+360)%360-180;return {position:a.position.map((v,j)=>v+(b.position[j]-v)*u),yaw:a.yaw+delta*u};}return keys.at(-1);}
 root.SpatialPrevis={validate,actorAt};
})(globalThis);
