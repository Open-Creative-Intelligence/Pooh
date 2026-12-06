/* Asset library. Split the open scene into reusable assets and export them.
   Grouping (no model call, nothing written to the project):
   - Models from Blender often arrive as hundreds of loose top-level pieces (a tree is a trunk, limbs, twigs and
     a crown side by side). Large pieces are anchors; a small piece joins the anchor its centre sits in, a
     leftover joins an already-joined piece it overlaps (a trunk joins its limbs), and what remains groups among
     itself (a gate's posts and lattice). Anchors never merge, the ground stays alone, animated pieces stay
     alone. It is a spatial guess, so cards can be merged and split by hand; edits are kept in this browser.
   - Assets of the same kind (name family and similar size) are listed together, e.g. 14 trees.
   - When the scene already names its assets (Blender custom properties asset_id / asset_label, e.g. after
     the Organize with Codex action), those groups are used as they are. Only loose pieces still need grouping.
   Export (in the browser): a ZIP with one GLB per asset (origin at the bottom centre, same units as the scene,
   animation clips of its nodes included), a PNG thumbnail each and manifest.json with names, kinds, sizes and
   where each asset stood in the scene. */
'use strict';
(function(root){
 // ---------------------------------------------------------------- grouping (pure; boxes in scene units)
 function size(n){return n.max.map((v,k)=>v-n.min[k]);}
 function group(nodes){
  if(!nodes.length)return [];
  const lo=[0,1,2].map(k=>Math.min(...nodes.map(n=>n.min[k]))),hi=[0,1,2].map(k=>Math.max(...nodes.map(n=>n.max[k])));
  const span=Math.max(hi[0]-lo[0],hi[2]-lo[2],1e-6);
  const ground=n=>{const s=size(n);return Math.max(s[0],s[2])>span*.4&&s[1]<span*.05;};
  const pad=n=>Math.max(span*.001,Math.max(...size(n))*.02);
  const own=n=>size(n).map(v=>v+2*pad(n)).reduce((a,b)=>a*b,1);
  const overlap=(a,b)=>{let v=1;for(let k=0;k<3;k++){const l=Math.max(a.min[k]-pad(a),b.min[k]-pad(b)),h=Math.min(a.max[k]+pad(a),b.max[k]+pad(b));if(h<=l)return 0;v*=h-l;}return v;};
  const inside=(n,m)=>{const p=pad(m);return n.min.every((v,k)=>{const c=(v+n.max[k])/2;return c>=m.min[k]-p&&c<=m.max[k]+p;});};
  const anchorVol=Math.pow(span*.03,3),free=n=>!ground(n)&&!n.animated,anchor=n=>free(n)&&own(n)>=anchorVol,small=n=>free(n)&&!anchor(n);
  const parent=nodes.map((_,k)=>k),find=k=>parent[k]===k?k:(parent[k]=find(parent[k])),join=(a,b)=>{parent[find(a)]=find(b);};
  const attached=new Set();
  nodes.forEach((n,a)=>{if(!small(n))return;let best=-1,score=.3;
   nodes.forEach((m,b)=>{if(!anchor(m)||!inside(n,m))return;const f=overlap(n,m)/own(n);if(f>score){score=f;best=b;}});
   if(best>=0){join(a,best);attached.add(a);}});
  const first=[...attached];
  nodes.forEach((n,a)=>{if(!small(n)||attached.has(a))return;let best=-1,score=.15;
   for(const b of first){const f=overlap(n,nodes[b])/own(n);if(f>score){score=f;best=b;}}
   if(best>=0){join(a,best);attached.add(a);}});
  for(let a=0;a<nodes.length;a++)for(let b=a+1;b<nodes.length;b++){
   if(!small(nodes[a])||!small(nodes[b])||attached.has(a)||attached.has(b))continue;
   const v=overlap(nodes[a],nodes[b]);if(v>0&&v/Math.min(own(nodes[a]),own(nodes[b]))>=.2)join(a,b);}
  const clusters=new Map();nodes.forEach((n,k)=>{const r=find(k);if(!clusters.has(r))clusters.set(r,[]);clusters.get(r).push(k);});
  return [...clusters.values()].map(members=>{const main=members.slice().sort((x,y)=>own(nodes[y])-own(nodes[x]))[0];
   return {main:nodes[main].id,members:members.map(k=>nodes[k].id),ground:members.some(k=>ground(nodes[k])),animated:members.some(k=>nodes[k].animated)};});
 }
 // "Deciduous_crown_07" → "Deciduous crown"; "Parked_scooter__ground_transform" → "Parked scooter"
 function family(name){return String(name||'').replace(/__.*$/,'').replace(/[._ ]?\d+$/,'').replace(/[_·]+/g,' ').replace(/\s+/g,' ').trim()||'物体';}
 // Same family and similar size (sorted extents within 40 %) are one kind.
 function kinds(assets){
  const out=[];
  for(const a of assets){const f=family(a.mainName),dims=a.size.slice().sort((x,y)=>x-y);
   const kind=out.find(k=>k.family===f&&k.dims.every((d,i)=>Math.abs(d-dims[i])<=.4*Math.max(d,dims[i],1e-6)));
   if(kind)kind.assets.push(a);else out.push({family:f,dims,assets:[a]});}
  return out.sort((a,b)=>b.assets.length-a.assets.length||a.family.localeCompare(b.family));
 }
 const slug=s=>String(s).normalize('NFKD').replace(/[^\w一-鿿-]+/g,'-').replace(/^-+|-+$/g,'').slice(0,60)||'asset';

 // ---------------------------------------------------------------- ZIP (stored, no compression)
 const crcTable=(()=>{const t=new Uint32Array(256);for(let n=0;n<256;n++){let c=n;for(let k=0;k<8;k++)c=c&1?0xEDB88320^(c>>>1):c>>>1;t[n]=c>>>0;}return t;})();
 function crc32(bytes){let c=0xFFFFFFFF;for(let i=0;i<bytes.length;i++)c=crcTable[(c^bytes[i])&255]^(c>>>8);return (c^0xFFFFFFFF)>>>0;}
 function zip(files){ // files: [{name, bytes:Uint8Array}]
  const enc=new TextEncoder(),local=[],central=[];let offset=0;
  for(const f of files){
   const name=enc.encode(f.name),crc=crc32(f.bytes),h=new DataView(new ArrayBuffer(30));
   h.setUint32(0,0x04034b50,true);h.setUint16(4,20,true);h.setUint16(6,0x0800,true);h.setUint16(8,0,true);
   h.setUint32(14,crc,true);h.setUint32(18,f.bytes.length,true);h.setUint32(22,f.bytes.length,true);h.setUint16(26,name.length,true);
   local.push(new Uint8Array(h.buffer),name,f.bytes);
   const c=new DataView(new ArrayBuffer(46));c.setUint32(0,0x02014b50,true);c.setUint16(4,20,true);c.setUint16(6,20,true);c.setUint16(8,0x0800,true);
   c.setUint32(16,crc,true);c.setUint32(20,f.bytes.length,true);c.setUint32(24,f.bytes.length,true);c.setUint16(28,name.length,true);c.setUint32(42,offset,true);
   central.push(new Uint8Array(c.buffer),name);offset+=30+name.length+f.bytes.length;
  }
  const size=central.reduce((t,p)=>t+p.length,0),end=new DataView(new ArrayBuffer(22));
  end.setUint32(0,0x06054b50,true);end.setUint16(8,files.length,true);end.setUint16(10,files.length,true);end.setUint32(12,size,true);end.setUint32(16,offset,true);
  return new Blob([...local,...central,new Uint8Array(end.buffer)],{type:'application/zip'});
 }
 const core={group,family,kinds,slug,crc32,zip};
 root.PoohAssets=core;
 if(typeof document==='undefined'||root.poohAssetLibrary)return;

 // ---------------------------------------------------------------- scene → assets
 const $=id=>document.getElementById(id);
 let assets=[],forModel=null,thumbRenderer=null;
 const storeKey=()=>'pooh-asset-groups:'+(state.project?.id||'')+':'+(state.project?.version||'');
 function readEdits(){try{return JSON.parse(localStorage.getItem(storeKey())||'{}');}catch{return {};}}
 function writeEdits(){try{localStorage.setItem(storeKey(),JSON.stringify({groups:assets.map(a=>({members:a.nodes.map(n=>n.name),name:a.name}))}));}catch{}}
 function animatedNames(){const s=new Set();for(const clip of model?.animations||[])for(const t of clip.tracks)s.add(t.name.split('.')[0]);return s;}
 // Units: each asset the scene already names, plus every remaining top-level piece of the model.
 function units(){
  const named=new Set(),loose=new Set();model.traverse(o=>{if(!o.isMesh)return;const r=assetRoot(o);if(r)named.add(r);else{let n=o;while(n.parent&&n.parent!==model)n=n.parent;if(n.parent===model)loose.add(n);}});
  return [...[...named].map(o=>({o,fixed:true})),...[...loose].filter(o=>![...named].some(r=>{let p=r;while(p){if(p===o)return true;p=p.parent;}return false;})).map(o=>({o,fixed:false}))];
 }
 function topNodes(){
  const anim=animatedNames(),inv=new THREE.Matrix4().copy(model.matrixWorld).invert();model.updateMatrixWorld(true);
  return units().map(({o:c,fixed},i)=>{let meshes=0,tris=0,animated=false,skinned=false;
   c.traverse(o=>{if(anim.has(o.name)||anim.has(o.uuid))animated=true;if(o.isMesh){meshes++;skinned=skinned||!!o.isSkinnedMesh;const g=o.geometry;tris+=(g.index?g.index.count:g.attributes.position.count)/3;}});
   if(!meshes)return null;const box=new THREE.Box3().setFromObject(c).applyMatrix4(inv);
   return {id:i,name:c.name||('物体 '+(i+1)),label:fixed?c.userData.asset_label:null,fixed,object:c,min:box.min.toArray(),max:box.max.toArray(),animated,skinned,meshes,tris:Math.round(tris)};}).filter(Boolean);
 }
 function build(groups,nodes){
  const byId=new Map(nodes.map(n=>[n.id,n]));
  return groups.map((g,k)=>{const ns=g.members.map(id=>byId.get(id)).filter(Boolean);const box=new THREE.Box3();
   for(const n of ns){box.expandByPoint(new THREE.Vector3(...n.min));box.expandByPoint(new THREE.Vector3(...n.max));}
   const main=byId.get(g.main)||ns[0],s=box.getSize(new THREE.Vector3());
   return {key:k+':'+main.name,name:g.name||main.label||family(main.name),fixed:ns.length===1&&!!main.fixed,mainName:main.name,nodes:ns,box,size:s.toArray(),
    parts:ns.reduce((t,n)=>t+n.meshes,0),tris:ns.reduce((t,n)=>t+n.tris,0),animated:ns.some(n=>n.animated),skinned:ns.some(n=>n.skinned),ground:!!g.ground,checked:true,thumb:null};});
 }
 function analyse(){
  const nodes=topNodes(),edits=readEdits();let groups=null;
  if(Array.isArray(edits.groups)){const byName=new Map(nodes.map(n=>[n.name,n.id]));const used=new Set();
   groups=edits.groups.map(g=>({members:(g.members||[]).map(m=>byName.get(m)).filter(id=>id!==undefined&&!used.has(id)&&used.add(id)),name:g.name})).filter(g=>g.members.length);
   for(const n of nodes)if(!used.has(n.id))groups.push({members:[n.id]});
   groups.forEach(g=>{g.main=g.members[0];});}
  if(!groups){const loose=nodes.filter(n=>!n.fixed);groups=[...nodes.filter(n=>n.fixed).map(n=>({main:n.id,members:[n.id]})),...group(loose)];}
  assets=build(groups,nodes);forModel=model;
 }

 // ---------------------------------------------------------------- copies for thumbnails and export
 // One copy per asset: its top-level pieces re-placed so the asset's bottom centre is the origin.
 function copyOf(a){
  const pivot=new THREE.Vector3((a.box.min.x+a.box.max.x)/2,a.box.min.y,(a.box.min.z+a.box.max.z)/2);
  const g=new THREE.Group();g.name=slug(a.name);const inv=new THREE.Matrix4().copy(model.matrixWorld).invert(),shift=new THREE.Matrix4().makeTranslation(-pivot.x,-pivot.y,-pivot.z);
  for(const n of a.nodes){const c=n.object.clone(true);const m=shift.clone().multiply(inv.clone().multiply(n.object.matrixWorld));m.decompose(c.position,c.quaternion,c.scale);g.add(c);}
  g.updateMatrixWorld(true);return {group:g,pivot};
 }
 function thumb(a){
  if(!thumbRenderer){thumbRenderer=new THREE.WebGLRenderer({antialias:true,preserveDrawingBuffer:true});thumbRenderer.setSize(320,240,false);thumbRenderer.outputEncoding=renderer.outputEncoding;thumbRenderer.setClearColor(0x1d1d22,1);}
  const s=new THREE.Scene();s.add(new THREE.HemisphereLight(0xffffff,0x5a5c66,1.05));const sun=new THREE.DirectionalLight(0xffffff,.8);sun.position.set(3,5,4);s.add(sun);
  const {group:g}=copyOf(a);s.add(g);const sphere=new THREE.Box3().setFromObject(g).getBoundingSphere(new THREE.Sphere());
  const cam=new THREE.PerspectiveCamera(32,4/3,Math.max(1e-3,sphere.radius*.01),sphere.radius*100);
  const d=sphere.radius/Math.sin(16*Math.PI/180)*1.05;cam.position.copy(sphere.center).add(new THREE.Vector3(.75,.5,.9).normalize().multiplyScalar(d));cam.lookAt(sphere.center);
  thumbRenderer.render(s,cam);return thumbRenderer.domElement.toDataURL('image/png');
 }
 function exportGLB(a){
  const {group:g,pivot}=copyOf(a),names=new Set();g.traverse(o=>names.add(o.name));
  const clips=(model.animations||[]).map(c=>{const tracks=c.tracks.filter(t=>names.has(t.name.split('.')[0]));return tracks.length?new THREE.AnimationClip(c.name,c.duration,tracks):null;}).filter(Boolean);
  return new Promise((resolve,reject)=>{try{new THREE.GLTFExporter().parse(g,r=>resolve({bytes:new Uint8Array(r),pivot,clips:clips.map(c=>c.name)}),{binary:true,animations:clips,onlyVisible:false});}catch(e){reject(e);}});
 }

 // ---------------------------------------------------------------- window
 const dialog=document.createElement('dialog');dialog.id='asset-library';dialog.setAttribute('aria-labelledby','asset-library-title');
 dialog.innerHTML=`<header><div><h2 id="asset-library-title">资产库</h2><p class="al-sub"></p></div><button type="button" class="al-x" aria-label="关闭">×</button></header>
 <div class="al-bar"><button type="button" class="al-btn" data-act="all">全选</button><button type="button" class="al-btn" data-act="none">全不选</button><button type="button" class="al-btn" data-act="merge" disabled>合并所选</button><button type="button" class="al-btn" data-act="reset">恢复自动分组</button><button type="button" class="al-btn al-codex" data-act="codex" title="让 Codex 在 Blender 里核对并改正分组、起中文名，把每个资产整理成一个整体（会用模型额度）">让 Codex 整理</button><span class="al-status" role="status"></span><button type="button" class="al-btn al-primary" data-act="export">导出所选（ZIP）</button></div>
 <div class="al-body"></div>
 <footer>按位置自动分组，可能把挨得很近的东西分到一起：用「拆开」和「合并所选」修正。分组和名字保存在这个浏览器里。导出的 GLB 原点在资产底部中心，单位和场景一致。</footer>`;
 document.body.append(dialog);
 const bodyEl=dialog.querySelector('.al-body'),statusEl=dialog.querySelector('.al-status');
 const fmt=v=>v>=10?v.toFixed(0):v>=1?v.toFixed(1):v.toFixed(2);
 function render(){
  const ks=kinds(assets);bodyEl.replaceChildren();
  const named=assets.filter(a=>a.fixed).length;
  dialog.querySelector('.al-sub').textContent=`${assets.length} 个资产 · ${ks.length} 类 · `+(named===assets.length?'全部来自场景里整理好的资产分组':named?`${named} 个来自场景里的资产分组，其余按位置自动分组`:`按位置自动分组，来自 ${assets.reduce((t,a)=>t+a.nodes.length,0)} 个场景部件`);
  for(const k of ks){
   const sec=document.createElement('section');sec.innerHTML='<h3></h3><div class="al-grid"></div>';
   sec.querySelector('h3').textContent=k.assets.length>1?`${k.assets[0].name} · ${k.assets.length} 个`:k.assets[0].name;
   const grid=sec.querySelector('.al-grid');
   for(const a of k.assets){
    const card=document.createElement('article');card.className='al-card';
    card.innerHTML='<label class="al-check"><input type="checkbox"></label><div class="al-thumb"></div><input class="al-name" aria-label="资产名称"><p class="al-meta"></p><p class="al-tags"></p><div class="al-actions"><button type="button" class="al-btn" data-a="show">在场景中看</button><button type="button" class="al-btn" data-a="split">拆开</button></div>';
    const box=card.querySelector('input[type=checkbox]');box.checked=a.checked;box.onchange=()=>{a.checked=box.checked;sync();};
    const name=card.querySelector('.al-name');name.value=a.name;name.onchange=()=>{a.name=name.value.trim()||family(a.mainName);writeEdits();render();};
    card.querySelector('.al-meta').textContent=`${a.size.map(fmt).join(' × ')} · ${a.parts} 个零件 · ${a.tris.toLocaleString('zh-CN')} 面`;
    card.querySelector('.al-tags').textContent=[a.nodes.length>1?`${a.nodes.length} 个部件合成`:'',a.animated?'有动画':'',a.ground?'地面':''].filter(Boolean).join(' · ');
    const split=card.querySelector('[data-a=split]');split.hidden=a.nodes.length<2;
    split.onclick=()=>{const i=assets.indexOf(a);const parts=a.nodes.map(n=>({...a,key:a.key+':'+n.id,name:family(n.name),mainName:n.name,nodes:[n],box:new THREE.Box3(new THREE.Vector3(...n.min),new THREE.Vector3(...n.max)),size:size(n),parts:n.meshes,tris:n.tris,animated:n.animated,thumb:null}));assets.splice(i,1,...parts);writeEdits();render();};
    card.querySelector('[data-a=show]').onclick=()=>show(a);
    const t=card.querySelector('.al-thumb');if(a.thumb)t.style.backgroundImage=`url(${a.thumb})`;else{t.classList.add('al-wait');queueThumb(a,t);}
    grid.append(card);
   }
   bodyEl.append(sec);
  }
  sync();
 }
 function sync(){const n=assets.filter(a=>a.checked).length;dialog.querySelector('[data-act=merge]').disabled=n<2;dialog.querySelector('[data-act=export]').disabled=!n;dialog.querySelector('[data-act=export]').textContent=`导出所选（${n} 个，ZIP）`;}
 let queue=[],pumping=false;
 function queueThumb(a,el){queue.push([a,el]);if(!pumping){pumping=true;requestAnimationFrame(pump);}}
 function pump(){const job=queue.shift();if(!job){pumping=false;return;}const [a,el]=job;try{a.thumb=a.thumb||thumb(a);el.style.backgroundImage=`url(${a.thumb})`;el.classList.remove('al-wait');}catch{}setTimeout(()=>requestAnimationFrame(pump),0);}
 function show(a){
  dialog.close();const sphere=a.box.clone().applyMatrix4(model.matrixWorld).getBoundingSphere(new THREE.Sphere());
  target.copy(sphere.center);distance=Math.max(sphere.radius/Math.sin(camera.fov*Math.PI/360)*1.2,camera.near*10);highlight(a.nodes.map(n=>n.object));draw();
  toast(`${a.name} · 再打开资产库继续`);
 }
 dialog.addEventListener('click',e=>{const act=e.target.closest('[data-act]')?.dataset.act;if(!act)return;
  if(act==='all'||act==='none'){for(const a of assets)a.checked=act==='all';render();}
  if(act==='merge'){const chosen=assets.filter(a=>a.checked);if(chosen.length<2)return;const nodes=chosen.flatMap(a=>a.nodes);const main=chosen.slice().sort((x,y)=>y.nodes.length-x.nodes.length)[0];
   const merged=build([{main:main.nodes[0].id,members:nodes.map(n=>n.id),name:main.name}],nodes)[0];merged.checked=false;
   assets=assets.filter(a=>!chosen.includes(a));assets.push(merged);writeEdits();render();}
  if(act==='reset'){try{localStorage.removeItem(storeKey());}catch{}analyse();render();}
  if(act==='codex')handToCodex();
  if(act==='export')exportZip().catch(e=>{statusEl.textContent='';toast('导出失败：'+e.message);});});
 dialog.querySelector('.al-x').onclick=()=>dialog.close();

 // The request for Codex: regroup in Blender without changing geometry, using this grouping as a draft.
 function codexRequest(){
  // One line per asset, short enough for the 8000-character request: name, main piece, bounds, and the pieces
  // (by name for small groups, else counted by family). Codex reads the scene itself for the details.
  const r=v=>+v.toFixed(2),counts=a=>{const c={};for(const n of a.nodes){const f=n.name.replace(/[._]?\d+$/,'');c[f]=(c[f]||0)+1;}return Object.entries(c).map(([k,v])=>v>1?k+'×'+v:k).join(' ');};
  const draft=assets.map(a=>`${a.name} | 主体 ${(a.nodes.find(n=>n.name===a.mainName)||a.nodes[0]).name} | 范围 [${a.box.min.toArray().map(r)}]–[${a.box.max.toArray().map(r)}] | ${a.nodes.length<=6?a.nodes.map(n=>n.name).join(' '):counts(a)}${a.animated?' | 有动画':''}`).join('\n');
  return '请把当前场景整理成可复用的资产分组，只改层级和命名，不改任何几何、材质、位置和动画。\n'+
   '做法：在 Blender 里为每个资产建一个空物体（Empty），放在资产底部中心；把属于它的部件设为它的子物体，并保持世界变换不变（keep transform）。'+
   '给每个空物体设置自定义属性 asset_id（小写英文、数字和下划线，全场唯一）和 asset_label（简短中文名，例如“电动车”“伸缩门”“树 03”；同类资产按编号）。'+
   '地面这类大平面也单独作为一个资产。有动画的物体保持原有动画通道和父子关系能正常播放。\n'+
   '下面是工作台按位置自动猜的分组，可能有错（例如一棵树的树干被分给了旁边的房子，或者一根树干单独成组）。请对照场景和渲染核对每一组，改正后再整理；拿不准的保留原样并在回复里列出。\n'+
   '完成后导出场景，回复：资产数量、每个资产的名字和部件数、你改正了哪些自动分组。\n自动分组草稿（每行一个资产：名字 | 主体部件 | 场景范围 min–max，glTF Y 向上 | 部件）：\n'+draft;
 }
 function handToCodex(){
  const box=$('instruction');if(!box)return;box.value=codexRequest();box.dispatchEvent(new Event('input',{bubbles:true}));dialog.close();
  if(!state.boot?.execution_enabled)toast('要求已填入对话框。这个工作台是只读的，换到可执行模式后才能发送给 Codex');
  else toast('要求已填入对话框，检查后点发送交给 Codex（会用模型额度）');
  try{box.focus({preventScroll:true});}catch{}
 }
 async function exportZip(){
  const chosen=assets.filter(a=>a.checked);if(!chosen.length)return;
  const files=[],used=new Set(),list=[],ks=kinds(assets),dec=s=>{const b=atob(s.split(',')[1]);const u=new Uint8Array(b.length);for(let i=0;i<b.length;i++)u[i]=b.charCodeAt(i);return u;};
  const unique=s=>{let n=s,i=2;while(used.has(n))n=s+'-'+i++;used.add(n);return n;};
  let i=0;
  for(const a of chosen){
   statusEl.textContent=`正在导出 ${++i}/${chosen.length}：${a.name}`;await new Promise(r=>setTimeout(r,0));
   const base=unique(slug(a.name)),glb=await exportGLB(a);a.thumb=a.thumb||thumb(a);
   files.push({name:`assets/${base}.glb`,bytes:glb.bytes},{name:`thumbnails/${base}.png`,bytes:dec(a.thumb)});
   list.push({name:a.name,kind:ks.find(k=>k.assets.includes(a))?.assets[0].name||a.name,file:`assets/${base}.glb`,thumbnail:`thumbnails/${base}.png`,
    size:a.size.map(v=>+v.toFixed(4)),parts:a.parts,triangles:a.tris,animated:a.animated,animation_clips:glb.clips,
    scene_placement:{position:glb.pivot.toArray().map(v=>+v.toFixed(4)),rotation_quaternion_xyzw:[0,0,0,1]},
    source_nodes:a.nodes.map(n=>n.name),grouping:a.nodes.length>1?'automatic or manual grouping of scene pieces':'single scene piece'});
  }
  const manifest={schema:'pooh-asset-library-v1',project:{id:state.project?.id,title:state.project?.title,version:state.project?.version},exported_at:new Date().toISOString(),
   coordinates:'glTF, Y up; units as in the scene (often metres, not guaranteed); each GLB origin is the asset bottom centre; scene_placement puts it back where it stood',
   white_model:true,assets:list};
  files.push({name:'manifest.json',bytes:new TextEncoder().encode(JSON.stringify(manifest,null,2))});
  const blob=zip(files),url=URL.createObjectURL(blob),link=document.createElement('a');
  link.href=url;link.download=slug((state.project?.title||'scene')+'-assets')+'.zip';document.body.append(link);link.click();link.remove();setTimeout(()=>URL.revokeObjectURL(url),5000);
  statusEl.textContent=`已导出 ${chosen.length} 个资产（${(blob.size/1e6).toFixed(1)} MB）`;
  return blob;
 }
 function open(){
  if(!state.project||!model)return toast('先打开一个有模型的项目');
  if(forModel!==model)analyse();if(!dialog.open)dialog.showModal();render();
 }

 // Open from More tools or Export.
 function addItem(menuId,label,act){const menu=$(menuId);if(!menu||menu.querySelector(`[data-act="${act}"]`))return;const b=document.createElement('button');b.setAttribute('role','menuitem');b.dataset.act=act;b.textContent=label;menu.append(b);
  menu.addEventListener('click',e=>{if(!e.target.closest(`[data-act="${act}"]`))return;e.stopImmediatePropagation();menu.hidden=true;open();},true);}
 const wire=()=>{addItem('flow-export-menu','资产库（按物体拆分）','asset-export');};
 wire();setTimeout(wire,1500);
 root.poohAssetLibrary={open,codexRequest,assets:()=>assets.map(a=>({name:a.name,parts:a.parts,nodes:a.nodes.length,animated:a.animated,ground:a.ground})),export:exportZip};
})(typeof window==='undefined'?globalThis:window);
