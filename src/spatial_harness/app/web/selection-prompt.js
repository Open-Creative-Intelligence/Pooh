/* A small prompt next to the current selection: select, then say what to change right there.
   It is the chat composer in another place: same text (kept in sync), same send (the chat form), so the
   selection, painted triangles and the timeline moment go with it and the turn shows in the chat history.
   Appears when a selection is finished, follows it while the view moves, hides while dragging or painting,
   Esc / click elsewhere closes it (the selection stays). */
'use strict';
(()=>{
 if(window.poohSelectionPrompt||typeof THREE==='undefined')return;
 const textarea=document.getElementById('instruction'),form=document.getElementById('feedback-form'),send=document.getElementById('submit-feedback');
 if(!textarea||!form||!send)return;
 const box=document.createElement('div');box.id='selection-prompt';box.hidden=true;box.setAttribute('role','dialog');box.setAttribute('aria-label','修改选中部分');
 box.innerHTML='<div class="sp-ref" hidden></div><textarea rows="1" placeholder="这里要怎么改？" aria-label="这里要怎么改"></textarea><button type="button" class="sp-send" aria-label="发送"><svg viewBox="0 0 16 16" width="14" height="14" aria-hidden="true"><path d="M8 13V3M3.5 7.5 8 3l4.5 4.5" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"/></svg></button>';
 viewport.append(box);
 const input=box.querySelector('textarea'),go=box.querySelector('.sp-send'),ref=box.querySelector('.sp-ref');
 // Photo references for this selection (boxes drawn on the source photo while it was selected).
 function syncRef(){
  const linked=window.poohInlineAnnotations?.linked?.()||[],open=document.body.classList.contains('source-open');
  let html='';
  if(linked.length)html='<span class="sp-chip">参考原图 '+linked.map(n=>'#'+n).join(' ')+'</span>';
  else if(open)html='<span class="sp-tip">在左边原图上框出对应的地方，模型会参考它修</span>';
  if(ref.innerHTML!==html)ref.innerHTML=html;ref.hidden=!html;
  input.placeholder=linked.length?'哪里不对？可以直接发送：按原图修':'这里要怎么改？';
  go.disabled=!input.value.trim()&&!linked.length;
 }

 let markShown=null,dismissed=null,dragging=false;
 const busy=()=>send.classList.contains('is-stop');

 // World-space bounds of what is selected.
 function bounds(mark){
  const b=new THREE.Box3();
  const add=(min,max)=>{if(min&&max)b.union(new THREE.Box3(new THREE.Vector3(...min),new THREE.Vector3(...max)));};
  if(mark.surface_selection?.bounds)add(mark.surface_selection.bounds.min,mark.surface_selection.bounds.max);
  else if(mark.region_3d?.aabb)add(mark.region_3d.aabb.min,mark.region_3d.aabb.max);
  else for(const o of mark.objects||[])add(o.bounds?.min,o.bounds?.max);
  if(b.isEmpty())for(const s of mark.samples||[])if(s.point)b.expandByPoint(new THREE.Vector3(...s.point));
  return b.isEmpty()?null:b;
 }
 // Its rectangle on screen, in viewport pixels (null when behind the camera).
 function screenRect(b){
  const v=viewport.getBoundingClientRect(),vp=renderer.getViewport(new THREE.Vector4());
  let x0=Infinity,y0=Infinity,x1=-Infinity,y1=-Infinity,front=0;
  for(let i=0;i<8;i++){
   const p=new THREE.Vector3(i&1?b.max.x:b.min.x,i&2?b.max.y:b.min.y,i&4?b.max.z:b.min.z).project(camera);
   if(p.z>1)continue;front++;
   const x=vp.x+(p.x+1)/2*vp.z,y=v.height-(vp.y+(p.y+1)/2*vp.w);
   x0=Math.min(x0,x);x1=Math.max(x1,x);y0=Math.min(y0,y);y1=Math.max(y1,y);
  }
  return front?{x0,y0,x1,y1}:null;
 }
 // Free space: the viewport minus the chat panel and the bottom bars.
 function area(){
  const v=viewport.getBoundingClientRect(),a={left:12,top:60,right:v.width-12,bottom:v.height-72};
  const chat=document.getElementById('pooh-chat');
  if(chat&&!chat.hidden&&getComputedStyle(chat).display!=='none'){const r=chat.getBoundingClientRect();if(r.left>v.left+v.width/2)a.right=Math.min(a.right,r.left-v.left-12);}
  const pane=document.getElementById('pair-frame');  // Keep the prompt in the model pane during source comparison.
  if(pane&&!pane.hidden){const r=pane.getBoundingClientRect();a.left=Math.max(a.left,r.left-v.left+10);a.right=Math.min(a.right,r.right-v.left-10);a.top=Math.max(a.top,r.top-v.top+10);a.bottom=Math.min(a.bottom,r.bottom-v.top-10);}
  const tl=document.getElementById('pooh-timeline');
  if(tl&&!tl.hidden){const r=tl.getBoundingClientRect();a.bottom=Math.min(a.bottom,r.top-v.top-10);}
  return a;
 }
 function place(){
  const b=bounds(state.mark),r=b&&screenRect(b);if(!r){box.hidden=true;return;}
  const a=area(),w=box.offsetWidth||300,h=box.offsetHeight||44,gap=14;
  const cy=Math.max(a.top,Math.min(a.bottom-h,(Math.max(r.y0,a.top)+Math.min(r.y1,a.bottom))/2-h/2));
  let x,y=cy;
  if(r.x1+gap+w<=a.right)x=r.x1+gap;                       // right of the selection
  else if(r.x0-gap-w>=a.left)x=r.x0-gap-w;                 // left of it
  else{x=Math.max(a.left,Math.min(a.right-w,(r.x0+r.x1)/2-w/2));  // below, else above
   y=r.y1+gap+h<=a.bottom?r.y1+gap:Math.max(a.top,r.y0-gap-h);}
  box.style.left=Math.round(x)+'px';box.style.top=Math.round(y)+'px';
 }
 function wanted(){
  const m=state.mark;
  return !!(m&&m.mode!=='none'&&state.project&&!state.preview&&!busy()&&!dragging&&dismissed!==m
   &&!document.body.classList.contains('entry-open')&&!window.poohSourceCameras?.info().looking);
 }
 function autosize(){input.style.height='auto';input.style.height=Math.min(120,input.scrollHeight)+'px';}
 let linkedCount=0;
 function sync(){
  const n=(window.poohInlineAnnotations?.linked?.()||[]).length;if(n>linkedCount&&dismissed===state.mark)dismissed=null;linkedCount=n;
  const show=wanted();
  if(show&&box.hidden){input.value=textarea.value;autosize();}
  box.hidden=!show;
  if(show){syncRef();place();if(markShown!==state.mark){markShown=state.mark;requestAnimationFrame(()=>{if(!box.hidden&&document.activeElement!==textarea)input.focus({preventScroll:true});});}}
 }
 input.addEventListener('input',()=>{textarea.value=input.value;textarea.dispatchEvent(new Event('input',{bubbles:true}));autosize();syncRef();place();});
 function submit(){
  const linked=window.poohInlineAnnotations?.linked?.()||[];
  if(!input.value.trim()){if(!linked.length)return;input.value='按原图框出的地方修复选中的部分';}
  textarea.value=input.value;textarea.dispatchEvent(new Event('input',{bubbles:true}));
  dismissed=state.mark;box.hidden=true;form.requestSubmit();
 }
 input.addEventListener('keydown',e=>{
  if(e.key==='Enter'&&!e.shiftKey&&!e.isComposing){e.preventDefault();submit();}
  else if(e.key==='Escape'){e.preventDefault();e.stopPropagation();dismissed=state.mark;box.hidden=true;}
 });
 go.onclick=submit;
 // Hide while the user drags (orbit, paint, move the box); a press on empty canvas without a new selection closes it.
 renderer.domElement.addEventListener('pointerdown',()=>{dragging=true;box.hidden=true;},true);
 window.addEventListener('pointerup',()=>{if(!dragging)return;dragging=false;requestAnimationFrame(sync);});
 document.addEventListener('pointerdown',e=>{if(!box.hidden&&!box.contains(e.target)&&e.target!==renderer.domElement&&!e.target.closest?.('#pooh-chat,#source-video-comparison,.pi-note,.pi-tools'))dismissed=state.mark;},true);

 (function loop(){sync();requestAnimationFrame(loop);})();
 window.poohSelectionPrompt={sync,shown:()=>!box.hidden};
})();
