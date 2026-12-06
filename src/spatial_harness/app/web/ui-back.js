/* The Back button in the top bar, Esc and the browser Back button close tools and views.
   Every panel, menu and mode is a layer. The open layers form a stack in the order they were opened, each one has an
   entry in the browser history, and going back closes the last one. Opening another project is a history entry too. */
'use strict';
((root,make)=>{const core=make();if(typeof module==='object'&&module.exports)module.exports=core;root.PoohBack=core;})(typeof window==='undefined'?globalThis:window,()=>({
 // The stack after a look at the page: layers that closed drop out, new ones go on top.
 stack(before,open){const kept=before.filter(id=>open.includes(id));return [...kept,...open.filter(id=>!kept.includes(id))];},
 // What to do with the browser history so its depth matches the stack.
 history(depth,size){return size>depth?{push:size-depth}:size<depth?{back:depth-size}:{};},
}));
if(typeof window!=='undefined'&&window.document&&!window.poohBack)(()=>{
 const B=window.PoohBack,$=id=>document.getElementById(id),body=document.body;
 const shown=e=>!!e&&!e.hidden&&getComputedStyle(e).display!=='none',press=id=>$(id)?.click();
 const panel=(id,label,close,group)=>({id,label,group,open:()=>shown($(id)),close:close||(()=>{$(id).hidden=true;})});
 let entered=false;
 const layers=[
  {id:'director',label:'导演',esc:false,open:()=>body.classList.contains('director-on'),close:()=>document.querySelector('#director-tabs [data-tab=model]')?.click()},
  {id:'selection',label:'取消选择',open:()=>body.classList.contains('director-on')&&!!window.poohSelect?.list().length,close:()=>window.poohSelect.clear()},
  {id:'layout',label:'布置',open:()=>!!window.poohLayout?.active(),close:()=>window.poohLayout.exit()},
  {id:'compare',label:'原图对照',open:()=>!!window.poohCompare?.active(),close:()=>window.poohCompare.set(false)},
  {id:'source-look',label:'原片机位',open:()=>!window.poohCompare?.active()&&!!window.poohSourceCameras?.info?.().looking,close:()=>window.poohSourceCameras.exit()},
  {id:'look',label:'从镜头看',open:()=>!!window.poohShotMode?.info().lookThrough,close:()=>window.poohShotMode.leaveLook()},
  {id:'plan',label:'俯视图',open:()=>!!window.poohStage?.plan(),close:()=>window.poohStage.leavePlan()},
  {id:'brush',label:'涂抹选区',open:()=>!!window.poohSurfaceBrush?.active(),close:()=>window.poohSurfaceBrush.cancel()},
  {id:'region',label:'3D 选区',open:()=>shown($('region-box-bar')),close:()=>window.poohRegionBox.cancel()},
  {id:'fly',label:'漫游',open:()=>typeof state!=='undefined'&&state.mode==='fly',close:()=>setMode('orbit')},
  {id:'pen',label:'指点',open:()=>!!window.poohMarks?.pen(),close:()=>window.poohMarks.setPen(null)},
  {id:'projects',label:'项目',group:'left',open:()=>body.classList.contains('projects-open'),close:()=>setProjectSidebar(false)},
  {id:'versions',label:'场景与版本',group:'left',open:()=>body.classList.contains('show-assets'),close:()=>{body.classList.remove('show-assets');$('studio-layers')?.setAttribute('aria-pressed','false');}},
  {id:'references',label:'原图',group:'left',open:()=>!window.poohCompare?.active()&&body.classList.contains('source-open'),close:()=>press('studio-source')},
  {id:'history',label:'对话记录',open:()=>body.classList.contains('show-history'),close:()=>setHistoryOpen(false)},
  panel('scene-tools',()=>$('scene-tools').querySelector('h2')?.textContent||'工具',()=>press('tools-close'),'right'),
  panel('film-output','输出',()=>press('film-output-close'),'right'),
  panel('director-more','导出',()=>press('director-export')),
  panel('chat-model-pop','模型'),panel('chat-settings-pop','设置'),
  {...panel('flow-more-menu','菜单'),menu:true},{...panel('flow-export-menu','菜单'),menu:true},{...panel('project-menu','菜单'),menu:true},
  {id:'file-menu',label:'菜单',menu:true,open:()=>!!$('studio-file')?.open,close:()=>{$('studio-file').open=false;}},
  {id:'evidence-menu',label:'菜单',menu:true,open:()=>!!document.querySelector('.view-evidence[open]'),close:()=>{document.querySelector('.view-evidence').open=false;}},
  {id:'popover',label:'菜单',menu:true,open:()=>!!document.querySelector(':popover-open'),close:()=>document.querySelector(':popover-open').hidePopover()},
  // The start page shown on arrival is not a layer; the one opened later from the logo is.
  {id:'entry',label:'开始页',open:()=>{const on=body.classList.contains('entry-open');if(!on)entered=true;return on&&entered;},close:()=>window.poohEntry.close()},
  {id:'dialog',label:'窗口',esc:false,menu:true,open:()=>!!document.querySelector('dialog[open]'),close:()=>{
   const d=[...document.querySelectorAll('dialog[open]')].pop();if(d.dispatchEvent(new Event('cancel',{cancelable:true})))d.close();}},
 ];
 const byId=new Map(layers.map(l=>[l.id,l])),isOpen=l=>{try{return l.open();}catch{return false;}},text=l=>typeof l.label==='function'?l.label():l.label;

 const button=document.createElement('button');button.type='button';button.id='ui-back';button.hidden=true;button.setAttribute('aria-label','返回');
 button.innerHTML='<svg viewBox="0 0 16 16" width="14" height="14" aria-hidden="true"><path d="M10 3 5 8l5 5" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"/></svg><span>返回</span><small></small>';
 document.querySelector('.topbar .brand')?.after(button);

 let stack=[],depth=0,skip=0,resume=false,left=0;
 const TOOLS=['layout','compare','source-look','brush','region','scene-tools'];
 const project=()=>new URL(location.href).searchParams.get('project');
 history.replaceState({...history.state,pooh:0},'');
 function look(){
  const was=stack;
  const open=layers.filter(isOpen).map(l=>l.id),next=B.stack(stack,open),added=next.filter(id=>!stack.includes(id));stack=next.slice();
  // When a tool opened from Director is left, return to Director. Done follows the tool's own completion flow.
  if(was.includes('director')&&!next.includes('director')&&next.some(id=>TOOLS.includes(id)))resume=true;
  if(resume&&!next.some(id=>TOOLS.includes(id))){resume=false;if(Date.now()-left<1500&&!next.includes('director')){document.querySelector('#director-tabs [data-tab=director]')?.click();if(isOpen(byId.get('director')))stack.unshift('director');}}
  // One panel per side: the newest replaces the others.
  for(const id of added){const g=byId.get(id).group;if(g)for(const other of stack)if(other!==id&&byId.get(other).group===g&&isOpen(byId.get(other)))close(byId.get(other));}
  if(skip)return paint();
  const step=B.history(depth,stack.length);
  if(step.push){for(let i=0;i<step.push;i++)history.pushState({pooh:++depth},'');}
  else if(step.back){depth-=step.back;skip++;history.go(-step.back);}
  paint();
 }
 function paint(){
  const l=[...stack].reverse().map(id=>byId.get(id)).find(l=>!l.menu);button.hidden=!l;if(!l)return;
  const t=text(l),note=button.querySelector('small');if(note.textContent!==t){note.textContent=t;button.title='返回（Esc）';}
 }
 function close(l){left=Date.now();try{l.close();}catch(e){console.warn('返回',l.id,e);}}
 function top(){for(let i=stack.length-1;i>=0;i--){const l=byId.get(stack[i]);if(isOpen(l))return l;}return null;}
 function back(){look();const l=top();if(!l)return false;close(l);look();return true;}
 button.onclick=()=>{look();const l=[...stack].reverse().map(id=>byId.get(id)).find(l=>!l.menu&&isOpen(l));if(l)close(l);look();};

 window.addEventListener('popstate',async e=>{
  if(skip){skip--;look();return;}
  const id=project(),want=e.state?.pooh||0;
  if(id&&typeof state!=='undefined'&&state.project?.id!==id&&(state.boot?.projects||[]).some(p=>p.id===id)){
   depth=0;history.replaceState({pooh:0},'');try{await openProject(id);}catch(err){toast(err.message);}return;
  }
  if(want>depth){skip++;history.go(depth-want);return;}   // Forward cannot reopen a panel.
  const gone=depth-want;depth=want;
  for(let i=0;i<gone;i++){const l=top();if(!l)break;close(l);}
  look();
 });
 // Esc: whatever handles it first wins; if the top layer is still open afterwards, it closes.
 window.addEventListener('keydown',e=>{
  if(e.key!=='Escape'||e.isComposing)return;left=Date.now();look();const l=[...stack].reverse().map(id=>byId.get(id)).find(isOpen);if(!l||l.esc===false)return;
  setTimeout(()=>{if(!e.defaultPrevented&&isOpen(l))close(l);look();});
 },true);
 // A menu closes on a click anywhere else.
 document.addEventListener('pointerdown',e=>{for(const [id,sel] of [['evidence-menu','.view-evidence']])if(isOpen(byId.get(id))&&!e.target.closest(sel))close(byId.get(id));},true);
 for(const name of ['click','keyup'])document.addEventListener(name,()=>setTimeout(look),true);
 document.getElementById('director-tabs')?.addEventListener('pointerdown',()=>{resume=false;});
 setInterval(look,300);
 window.poohBack={back,look,
  // Called when the open project changes: a new history entry, or the one a panel holds.
  project(url){if(depth>0)history.replaceState({pooh:0},'',url);else history.pushState({pooh:0},'',url);depth=0;},
  info:()=>({stack:[...stack],depth})};
})();
