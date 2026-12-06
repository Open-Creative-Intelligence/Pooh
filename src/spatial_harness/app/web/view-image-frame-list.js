/* Presentation-only frame checklist. Submission remains owned by the canvas. */
window.PoohFrameList=(()=>{
 const tr=s=>window.poohI18n?.t(s)||s;
 const el=(tag,text,cls)=>{const n=document.createElement(tag);if(text!=null)n.textContent=tr(text);if(cls)n.className=cls;return n;};
 const button=(text,fn)=>{const b=el('button',text);b.type='button';b.onclick=fn;return b;};
 const common=(r,frames)=>r.connected!==false&&(!r.frames?.length||frames.every(f=>r.frames.includes(f.id)));
 const enabled=frames=>frames.filter(f=>f.enabled!==false);
 const state=f=>({idle:'待准备',preparing:'准备中',reviewed:'方案已核对',queued:'排队中',running:'生成中',candidate_available:'已出图',failed:'失败'}[f.status]||'待准备');
 const focal=f=>Math.round(f.pose.focal||36/(2*Math.tan((f.pose.fov||40)*Math.PI/360)*f.aspect));
 const caption=f=>`${f.name} · ${f.time.toFixed(2)} s · ${focal(f)} mm`;
 const comparison=f=>f.task?(f.task.plan?.workflow==='keyframe'?tr('当前动画帧 · 原图仅作风格参考'):f.task.comparison?.auto_mode==='new_view'?tr('新视角')+' · '+(f.task.comparison.delta?.rotation_deg||0)+'°':tr('接近原片 · 可以改原图')):tr('待准备');
 function create(ctx){
  const host=el('section',null,'ic-frame-list');let focused=null;const folded=new Set();
  const img=(src,alt)=>{const i=el('img');i.src=src||'';i.alt=alt||'';i.draggable=false;return i;};
  function raw(f){return f.task?ctx.path(f.task,'render.png'):f.preview||ctx.preview(f);}
  function focus(id){focused=id;ctx.current(id);host.querySelectorAll('[data-frame]').forEach(n=>{n.classList.toggle('is-current',n.dataset.frame===id);n.tabIndex=n.dataset.frame===id?0:-1;});}
  function zoom(id){let index=ctx.frames().findIndex(f=>f.id===id),mode='render';const d=el('dialog',null,'ic-dialog ic-frame-zoom'),nav=el('nav'),title=el('strong'),body=el('div',null,'ic-frame-zoom-body');
   function paint(){const f=ctx.frames()[index];if(!f)return d.close();focus(f.id);title.textContent=caption(f);body.replaceChildren();if(mode==='source'){const info=window.spatialSceneAnimation?.info?.();if(info?.videoPath){const video=el('video');video.controls=true;video.muted=true;video.src=ctx.file(info.videoPath);video.onloadedmetadata=()=>video.currentTime=Math.min(video.duration,(info.videoOrigin||0)+f.time);body.append(video);}else{const r=f.task?.references?.find(r=>['base','setting'].includes(r.purpose));body.append(r?img(ctx.path(f.task,r.path),tr('原片对应时刻')):el('p','没有对应的原片画面'));}}else body.append(img(mode==='render'?raw(f):f.task?ctx.path(f.task,'colour-ids.png'):raw(f),caption(f)));}
   const move=step=>{index=(index+step+ctx.frames().length)%ctx.frames().length;paint();};
   nav.append(button('上一帧',()=>move(-1)),button('下一帧',()=>move(1)));for(const [key,label] of [['render','白模'],['colour-ids','色块'],['source','原片对应时刻']])nav.append(button(label,()=>{mode=key;paint();}));nav.append(button('关闭',()=>d.close()));d.append(title,nav,body);d.onkeydown=e=>{if(e.key==='ArrowLeft'||e.key==='ArrowRight'){e.preventDefault();move(e.key==='ArrowLeft'?-1:1);}};d.onclose=()=>d.remove();document.body.append(d);d.showModal();paint();
  }
  function render(){const frames=ctx.frames(),refs=ctx.refs(),busy=ctx.busy();host.replaceChildren();if(!frames.some(f=>f.id===focused))focused=frames[0]?.id;
   const top=el('div',null,'ic-list-tools'),summary=el('strong',`${frames.length} ${tr('帧')} · ${new Set(frames.map(f=>f.cameraId||f.name)).size} ${tr('镜头')} · ${tr('已选')} ${enabled(frames).length}`);
   top.append(summary,button('全选',()=>{if(!busy){frames.forEach(f=>f.enabled=true);ctx.render();}}),button('全不选',()=>{if(!busy){frames.forEach(f=>f.enabled=false);ctx.render();}}));
   const prepare=button('为选中的帧准备方案',()=>ctx.prepare()),confirm=button('确认并出图',()=>ctx.confirm());prepare.disabled=busy||!enabled(frames).length;confirm.disabled=busy||!enabled(frames).some(f=>f.status==='reviewed')||!ctx.reviewing();top.append(prepare,confirm);host.append(top);
   const shared=el('div',null,'ic-list-shared');shared.append(el('span','这些参考图用于全部帧'));for(const r of refs.filter(r=>common(r,frames))){const b=button(r.person||window.poohViewReferencePicker?.roles[r.purpose]||r.name||r.purpose,()=>ctx.reference(r));b.prepend(img(r.src,r.name));shared.append(b);}host.append(shared);
   const groups=new Map();for(const f of frames){const key=f.cameraId||f.name;if(!groups.has(key))groups.set(key,[]);groups.get(key).push(f);}
   for(const [key,items] of groups){const group=el('section',null,'ic-list-group'),heading=button((folded.has(key)?'▸ ':'▾ ')+items[0].name,()=>{folded.has(key)?folded.delete(key):folded.add(key);render();});heading.setAttribute('aria-expanded',String(!folded.has(key)));group.append(heading);const grid=el('div',null,'ic-frame-grid');grid.hidden=folded.has(key);
    for(const f of items){const card=el('article',null,'ic-frame-tile');card.dataset.frame=f.id;card.tabIndex=f.id===focused?0:-1;card.classList.toggle('is-current',f.id===focused);card.draggable=!busy;card.onclick=()=>focus(f.id);card.onfocus=()=>focus(f.id);
     card.ondragstart=e=>e.dataTransfer.setData('application/pooh-frame',f.id);card.ondragover=e=>e.preventDefault();card.ondrop=e=>{e.preventDefault();e.stopPropagation();if(!busy)ctx.reorder(e.dataTransfer.getData('application/pooh-frame'),f.id);};
     const result=ctx.results(f).at(-1),preview=el('div',null,'ic-tile-preview'),base=raw(f),picture=img(result?ctx.file(result.r.path):base,caption(f));preview.append(picture);if(result){const inset=img(base,tr('白模'));inset.className='ic-tile-inset';preview.append(inset);}preview.onmouseenter=()=>{if(f.task)picture.src=ctx.path(f.task,'colour-ids.png');};preview.onmouseleave=()=>picture.src=result?ctx.file(result.r.path):base;
     const check=el('input');check.type='checkbox';check.checked=f.enabled!==false;check.disabled=busy;check.setAttribute('aria-label',tr('选择此帧'));check.onchange=()=>{f.enabled=check.checked;ctx.render();};check.onclick=e=>e.stopPropagation();const badge=el('span',result&&(!f.status||f.status==='idle')?tr('已出图'):state(f),'ic-frame-status');preview.append(check,badge);if(f.isNew)preview.append(el('em','新','ic-frame-new'));
     card.append(preview,el('strong',(frames.indexOf(f)+1)+'. '+caption(f)),el('small',comparison(f)));const local=refs.filter(r=>!common(r,frames)&&r.connected!==false&&r.frames?.includes(f.id)).length;if(local)card.append(el('small',tr('此帧参考')+' '+local));
     const tools=el('nav');tools.append(button('放大看',()=>zoom(f.id)),button('在画布中打开',()=>ctx.canvas(f.id)),button('在导演台中打开',()=>ctx.director(f)),button('删除这一帧',()=>{if(!busy)ctx.remove(f);}));card.append(tools);if(f.status==='reviewed')card.append(el('p',f.task?.plan?.review?.zh||f.task?.understanding_zh||tr('请核对方案')));if(f.error)card.append(el('p',f.error));if(result)card.append(ctx.resultTools(result));grid.append(card);
    }group.append(grid);host.append(group);
   }
  }
  function key(e){if(e.target.matches('input,textarea,select,button'))return;const frames=ctx.frames(),at=Math.max(0,frames.findIndex(f=>f.id===focused));let next=at;if(e.key.startsWith('Arrow')){if(e.key==='ArrowLeft'||e.key==='ArrowRight')next=Math.max(0,Math.min(frames.length-1,at+(e.key==='ArrowLeft'?-1:1)));else{const here=host.querySelector('[data-frame="'+focused+'"]')?.getBoundingClientRect();if(here){const candidates=[...host.querySelectorAll('[data-frame]')].filter(n=>n.offsetParent!==null).map(n=>({id:n.dataset.frame,r:n.getBoundingClientRect()})).filter(x=>e.key==='ArrowDown'?x.r.top>here.top+5:x.r.top<here.top-5).sort((a,b)=>Math.abs(a.r.top-here.top)-Math.abs(b.r.top-here.top)||Math.abs(a.r.left-here.left)-Math.abs(b.r.left-here.left));if(candidates.length)next=frames.findIndex(f=>f.id===candidates[0].id);}}}else if(e.code==='Space'){if(!ctx.busy()&&frames[at]){frames[at].enabled=frames[at].enabled===false;ctx.render();}}else if(e.key==='Enter'){if(frames[at])zoom(frames[at].id);}else return false;e.preventDefault();e.stopImmediatePropagation();if(frames[next]){focus(frames[next].id);host.querySelector('[data-frame="'+frames[next].id+'"]')?.focus();}return true;}
  return {host,render,key,zoom,focus};
 }
 return {create,common,enabled,state,caption,comparison};
})();
