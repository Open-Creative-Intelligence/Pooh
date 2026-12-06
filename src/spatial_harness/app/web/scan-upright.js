/* Set an imported scan upright. Scans usually come in an arbitrary frame (COLMAP and the like), so "up" is a guess:
   estimate() ranks directions, the window below shows the result and lets the user switch, flip, tilt or keep the
   file as it is. Only a PLY imported on its own is offered this: one that comes with photos or video may be registered
   to their cameras and must not be turned. Gaussian-splat PLYs are left alone (their per-point rotations would be
   wrong). The applied matrix is written into the PLY header, so the turn can be undone. */
'use strict';
(root=>{
 const SIZE={char:1,uchar:1,int8:1,uint8:1,short:2,ushort:2,int16:2,uint16:2,int:4,uint:4,int32:4,uint32:4,float:4,float32:4,double:8,float64:8};
 const READ={char:'getInt8',int8:'getInt8',uchar:'getUint8',uint8:'getUint8',short:'getInt16',int16:'getInt16',ushort:'getUint16',uint16:'getUint16',int:'getInt32',int32:'getInt32',uint:'getUint32',uint32:'getUint32',float:'getFloat32',float32:'getFloat32',double:'getFloat64',float64:'getFloat64'};
 const isFloat=t=>/^(float|double)/.test(t);

 // Header, vertex layout and byte offset; null when this file cannot be turned (ASCII, splats, unusual layout).
 function layout(buffer){
  const bytes=new Uint8Array(buffer),head=new TextDecoder().decode(bytes.subarray(0,Math.min(bytes.length,100000)));
  const m=head.match(/end_header\r?\n/);if(!m)return null;
  const header=head.slice(0,m.index+m[0].length),format=header.match(/format\s+(\S+)/)?.[1],little=format==='binary_little_endian';
  if(!little&&format!=='binary_big_endian')return null;
  const elements=[];
  for(const line of header.split(/\r?\n/)){const w=line.trim().split(/\s+/);
   if(w[0]==='element')elements.push({name:w[1],count:+w[2],props:[]});
   else if(w[0]==='property'&&elements.length)elements.at(-1).props.push(w[1]==='list'?{list:true,ct:w[2],type:w[3],name:w[4]}:{type:w[1],name:w[2]});}
  const v=elements[0];if(v?.name!=='vertex'||v.props.some(p=>p.list||!SIZE[p.type])||v.props.some(p=>/^rot_\d/.test(p.name)))return null;
  let stride=0;const at={};for(const p of v.props){at[p.name]={off:stride,type:p.type};stride+=SIZE[p.type];}
  if(!['x','y','z'].every(k=>at[k]&&isFloat(at[k].type)))return null;
  const start=new TextEncoder().encode(header).length;if(start+stride*v.count>buffer.byteLength)return null;
  const f=elements[1]?.name==='face'&&elements[1].props.length===1&&elements[1].props[0].list?{count:elements[1].count,...elements[1].props[0]}:null;
  return {header,start,stride,count:v.count,at,little,face:f};
 }
 function read(buffer,l=layout(buffer)){
  const d=new DataView(buffer),P=new Float32Array(l.count*3);
  ['x','y','z'].forEach((k,a)=>{const {off,type}=l.at[k],get=READ[type];for(let i=0;i<l.count;i++)P[i*3+a]=d[get](l.start+i*l.stride+off,l.little);});
  let F=null;
  if(l.face&&SIZE[l.face.ct]&&SIZE[l.face.type]){
   const cs=SIZE[l.face.ct],is=SIZE[l.face.type],gc=READ[l.face.ct],gi=READ[l.face.type];let o=l.start+l.stride*l.count,n=0;F=new Uint32Array(l.face.count*3);
   for(let i=0;i<l.face.count&&o+cs<=buffer.byteLength;i++){const k=d[gc](o,l.little);o+=cs;if(o+k*is>buffer.byteLength)break;
    if(k>=3){for(let j=0;j<3;j++)F[n++]=d[gi](o+j*is,l.little);}o+=k*is;}
   F=F.subarray(0,n);
  }
  return {P,F};
 }
 const norm=v=>{const n=Math.hypot(...v)||1;return v.map(x=>x/n);},dot=(a,b)=>a[0]*b[0]+a[1]*b[1]+a[2]*b[2],cross=(a,b)=>[a[1]*b[2]-a[2]*b[1],a[2]*b[0]-a[0]*b[2],a[0]*b[1]-a[1]*b[0]];

 // Surface directions with weights: face normals, or for bare points a plane fitted in each small cell (no sign).
 function directions(P,F,max=60000){
  const out=[];
  if(F&&F.length>=300){
   const n=F.length/3,step=Math.max(1,Math.floor(n/max));
   for(let t=0;t<n;t+=step){const [a,b,c]=[F[t*3]*3,F[t*3+1]*3,F[t*3+2]*3];
    if(Math.max(a,b,c)+2>=P.length)continue;
    const x=cross([P[b]-P[a],P[b+1]-P[a+1],P[b+2]-P[a+2]],[P[c]-P[a],P[c+1]-P[a+1],P[c+2]-P[a+2]]),w=Math.hypot(...x);if(w>0&&isFinite(w))out.push([x[0]/w,x[1]/w,x[2]/w,w]);}
   return {list:out,signed:true};
  }
  const lo=[Infinity,Infinity,Infinity],hi=[-Infinity,-Infinity,-Infinity],cells=new Map(),n=P.length/3,step=Math.max(1,Math.floor(n/400000));
  for(let i=0;i<n;i+=step)for(let a=0;a<3;a++){const v=P[i*3+a];if(v<lo[a])lo[a]=v;if(v>hi[a])hi[a]=v;}
  const s=Math.max(...hi.map((h,a)=>h-lo[a]))/48||1;
  for(let i=0;i<n;i+=step){const x=P[i*3],y=P[i*3+1],z=P[i*3+2],k=Math.floor((x-lo[0])/s)+','+Math.floor((y-lo[1])/s)+','+Math.floor((z-lo[2])/s);
   let c=cells.get(k);if(!c)cells.set(k,c=new Float64Array(10));c[0]++;const u=x-lo[0],v=y-lo[1],w=z-lo[2];c[1]+=u;c[2]+=v;c[3]+=w;c[4]+=u*u;c[5]+=v*v;c[6]+=w*w;c[7]+=u*v;c[8]+=u*w;c[9]+=v*w;}
  for(const c of cells.values()){if(c[0]<8)continue;const m=[c[1]/c[0],c[2]/c[0],c[3]/c[0]];
   const xx=c[4]/c[0]-m[0]*m[0],yy=c[5]/c[0]-m[1]*m[1],zz=c[6]/c[0]-m[2]*m[2],xy=c[7]/c[0]-m[0]*m[1],xz=c[8]/c[0]-m[0]*m[2],yz=c[9]/c[0]-m[1]*m[2],tr=xx+yy+zz;
   // smallest eigenvector by power iteration on (trace·I − C)
   let e=[.31,.83,.46];for(let i=0;i<40;i++)e=norm([(tr-xx)*e[0]-xy*e[1]-xz*e[2],-xy*e[0]+(tr-yy)*e[1]-yz*e[2],-xz*e[0]-yz*e[1]+(tr-zz)*e[2]]);
   const r=xx*e[0]*e[0]+yy*e[1]*e[1]+zz*e[2]*e[2]+2*(xy*e[0]*e[1]+xz*e[0]*e[2]+yz*e[1]*e[2]);if(tr>0&&r/tr<.08)out.push([e[0],e[1],e[2],1]);}
  return {list:out,signed:false};
 }
 // Candidate up directions, best first: a flat patch facing that way, with much of the rest at right angles to it.
 function estimate(P,F){
  const {list,signed}=directions(P,F);if(list.length<50)return [];
  let seed=7;const rnd=()=>((seed=(seed*16807)%2147483647)-1)/2147483646;
  const total=list.reduce((s,d)=>s+d[3],0),cum=[];let acc=0;for(const d of list)cum.push(acc+=d[3]);
  const pick=()=>{const t=rnd()*total;let a=0,b=cum.length-1;while(a<b){const m=(a+b)>>1;if(cum[m]<t)a=m+1;else b=m;}return list[a];};
  const step=Math.max(1,Math.floor(list.length/8000)),sub=list.filter((_,i)=>i%step===0),st=sub.reduce((s,d)=>s+d[3],0);
  const score=u=>{let flat=0,side=0;for(const d of sub){const c=d[0]*u[0]+d[1]*u[1]+d[2]*u[2];if((signed?c:Math.abs(c))>.985)flat+=d[3];else if(Math.abs(c)<.12)side+=d[3];}return (flat+.25*side*Math.min(1,flat/st/.015))/st;};
  const found=[];for(let i=0;i<500;i++){const d=pick();for(const s of signed?[1]:[1,-1]){const u=[d[0]*s,d[1]*s,d[2]*s];found.push({u,s:score(u)});}}
  found.sort((a,b)=>b.s-a.s);
  const best=[];
  for(const c of found){if(best.length>=6)break;if(best.some(b=>dot(b.u,c.u)>.9))continue;
   let u=c.u;for(let k=0;k<3;k++){const m=[0,0,0];for(const d of list){const q=dot(d,u);if((signed?q:Math.abs(q))>.97){const g=d[3]*Math.sign(q);m[0]+=d[0]*g;m[1]+=d[1]*g;m[2]+=d[2]*g;}}u=norm(m);}
   best.push({u,s:score(u)});}
  best.sort((a,b)=>b.s-a.s);return best;
 }
 // Row-major rotation whose second row is `up`, keeping the file's x direction as far as possible.
 function rotation(up){const u=norm(up);let x=Math.abs(u[0])<.95?[1,0,0]:[0,0,1];const k=dot(x,u);x=norm([x[0]-u[0]*k,x[1]-u[1]*k,x[2]-u[2]*k]);const z=cross(x,u);return [...x,...u,...z];}
 const mul=(A,B)=>{const o=[];for(let r=0;r<3;r++)for(let c=0;c<3;c++)o.push(A[r*3]*B[c]+A[r*3+1]*B[3+c]+A[r*3+2]*B[6+c]);return o;};
 const turn=(axis,deg)=>{const a=deg*Math.PI/180,c=Math.cos(a),s=Math.sin(a);return axis==='x'?[1,0,0,0,c,-s,0,s,c]:[c,-s,0,s,c,0,0,0,1];};
 // Rotated copy of the file, standing on y = 0 and centred over the origin; everything but positions/normals is kept.
 function apply(buffer,R,l=layout(buffer)){
  const {P}=read(buffer,{...l,face:null}),n=l.count,out=buffer.slice(0),d=new DataView(out);
  const lo=[Infinity,Infinity,Infinity],hi=[-Infinity,-Infinity,-Infinity],Q=new Float64Array(n*3);
  for(let i=0;i<n;i++)for(let r=0;r<3;r++){const v=R[r*3]*P[i*3]+R[r*3+1]*P[i*3+1]+R[r*3+2]*P[i*3+2];Q[i*3+r]=v;if(v<lo[r])lo[r]=v;if(v>hi[r])hi[r]=v;}
  const T=[-(lo[0]+hi[0])/2,-lo[1],-(lo[2]+hi[2])/2],put=(k,i,v)=>{const {off,type}=l.at[k];d[READ[type].replace('get','set')](l.start+i*l.stride+off,v,l.little);};
  for(let i=0;i<n;i++)['x','y','z'].forEach((k,a)=>put(k,i,Q[i*3+a]+T[a]));
  if(['nx','ny','nz'].every(k=>l.at[k]&&isFloat(l.at[k].type)))for(let i=0;i<n;i++){const v=['nx','ny','nz'].map(k=>d[READ[l.at[k].type]](l.start+i*l.stride+l.at[k].off,l.little));
   ['nx','ny','nz'].forEach((k,r)=>put(k,i,R[r*3]*v[0]+R[r*3+1]*v[1]+R[r*3+2]*v[2]));}
  const note='comment pooh_upright '+[...R,...T].map(x=>x.toPrecision(8)).join(' ')+'\n';
  const head=new TextEncoder().encode(l.header.replace(/end_header\r?\n$/,note+'end_header\n')),body=new Uint8Array(out,l.start),all=new Uint8Array(head.length+body.length);
  all.set(head);all.set(body,head.length);return all.buffer;
 }
 root.poohUpright={layout,read,estimate,rotation,mul,turn,apply};
 if(typeof document==='undefined'||typeof THREE==='undefined')return;

 // ---- window: resolves to the buffer to import (turned or as it was), or null when the import is cancelled
 const FRONT=[1,0,0,0,1,0,0,0,1];
 root.poohUpright.ask=function(buffer,geometry){
  const l=layout(buffer);if(!l)return Promise.resolve(buffer);
  const {P,F}=read(buffer,l),found=estimate(P,F).map(c=>rotation(c.u));
  const options=[...found,FRONT];let at=0,base=options[0],tilt=[0,0];
  const dlg=document.createElement('dialog');dlg.id='scan-upright';
  dlg.innerHTML='<h2>把扫描摆正</h2><p></p><canvas width="880" height="560"></canvas>'+
   '<div class="su-row"><button type="button" data-a="next">换一个方向</button><button type="button" data-a="flip">上下翻转</button><button type="button" data-a="raw">原方向</button></div>'+
   '<label>前后倾<input type="range" min="-45" max="45" step="0.5" value="0" data-t="0" aria-label="前后倾"><output>0°</output></label>'+
   '<label>左右倾<input type="range" min="-45" max="45" step="0.5" value="0" data-t="1" aria-label="左右倾"><output>0°</output></label>'+
   '<div class="su-row su-end"><button type="button" data-a="cancel">取消导入</button><button type="button" data-a="keep">不调整，直接导入</button><button type="button" data-a="ok" class="su-main">按这个方向导入</button></div>';
  dlg.querySelector('p').textContent=found.length?'自动判断了哪边朝上，可能不准。拖动画面查看，绿色网格是地面。':'没能判断哪边朝上，请手动调整。拖动画面查看，绿色网格是地面。';
  document.body.append(dlg);
  const canvas=dlg.querySelector('canvas'),gl=new THREE.WebGLRenderer({canvas,antialias:true});gl.setSize(880,560,false);gl.setClearColor(0x4a4b52);
  const sc=new THREE.Scene(),cam=new THREE.PerspectiveCamera(40,880/560,.001,1e6),step=Math.max(1,Math.ceil(l.count/150000)),n=Math.ceil(l.count/step);
  const pos=new Float32Array(n*3),col=new Float32Array(n*3),src=geometry.attributes.color.array;
  for(let i=0;i<n;i++)for(let a=0;a<3;a++){pos[i*3+a]=P[i*step*3+a];col[i*3+a]=Math.min(1,Math.sqrt(src[i*step*3+a])*1.15+.06);}
  const g=new THREE.BufferGeometry();g.setAttribute('position',new THREE.BufferAttribute(pos,3));g.setAttribute('color',new THREE.BufferAttribute(col,3));g.computeBoundingSphere();
  const r=g.boundingSphere.radius||1,mat=new THREE.PointsMaterial({size:2,sizeAttenuation:false,vertexColors:true}),pts=new THREE.Points(g,mat);sc.add(pts);
  const grid=new THREE.GridHelper(r*3,12,0x7fe0b8,0x6f9d8b);sc.add(grid);
  let yaw=.7,pit=.3,dist=r*3.2;
  const R=()=>mul(mul(turn('x',tilt[0]),turn('z',tilt[1])),base);
  function draw(){
   const m=R(),M=new THREE.Matrix4();M.set(m[0],m[1],m[2],0,m[3],m[4],m[5],0,m[6],m[7],m[8],0,0,0,0,1);
   pts.matrixAutoUpdate=false;pts.matrix.copy(M);pts.updateMatrixWorld(true);
   let lo=[Infinity,Infinity,Infinity],hi=[-Infinity,-Infinity,-Infinity];const k=Math.max(1,Math.floor(n/20000));
   for(let i=0;i<n;i+=k)for(let a=0;a<3;a++){const v=m[a*3]*pos[i*3]+m[a*3+1]*pos[i*3+1]+m[a*3+2]*pos[i*3+2];if(v<lo[a])lo[a]=v;if(v>hi[a])hi[a]=v;}
   const c=[0,1,2].map(a=>(lo[a]+hi[a])/2);grid.position.set(c[0],lo[1],c[2]);
   cam.position.set(c[0]+dist*Math.cos(pit)*Math.sin(yaw),c[1]+dist*Math.sin(pit),c[2]+dist*Math.cos(pit)*Math.cos(yaw));cam.near=dist/1000;cam.far=dist*20;cam.updateProjectionMatrix();cam.lookAt(c[0],c[1],c[2]);gl.render(sc,cam);
  }
  const use=m=>{base=m;tilt=[0,0];for(const i of dlg.querySelectorAll('input')){i.value=0;i.nextElementSibling.textContent='0°';}draw();};
  for(const i of dlg.querySelectorAll('input'))i.oninput=()=>{tilt[+i.dataset.t]=+i.value;i.nextElementSibling.textContent=i.value+'°';draw();};
  canvas.onpointerdown=e=>{canvas.setPointerCapture(e.pointerId);};
  canvas.onpointermove=e=>{if(!e.buttons)return;yaw-=e.movementX*.008;pit=Math.max(-1.5,Math.min(1.5,pit+e.movementY*.008));draw();};
  canvas.addEventListener('wheel',e=>{e.preventDefault();dist=Math.max(r*.6,Math.min(r*12,dist*Math.exp(e.deltaY*.001)));draw();},{passive:false});
  return new Promise((resolve,reject)=>{
   const done=v=>{gl.dispose();gl.forceContextLoss?.();g.dispose();mat.dispose();dlg.close();dlg.remove();resolve(v);};
   dlg.addEventListener('cancel',e=>{e.preventDefault();done(null);});
   dlg.onclick=e=>{const a=e.target.closest?.('[data-a]')?.dataset.a;if(!a)return;
    if(a==='next'){at=(at+1)%Math.max(1,found.length);use(found[at]||FRONT);}
    else if(a==='flip')use(mul([1,0,0,0,-1,0,0,0,-1],R()));
    else if(a==='raw')use(FRONT);
    else if(a==='cancel')done(null);
    else if(a==='keep')done(buffer);
    else if(a==='ok'){try{done(apply(buffer,R(),l));}catch(err){done(null);reject(err);}}};
   dlg.showModal();draw();
  });
 };
})(typeof window==='undefined'?globalThis:window);
