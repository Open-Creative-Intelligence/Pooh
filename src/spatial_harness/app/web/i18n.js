/* The Chinese and English language switch applies to the whole page.
   The UI is written in Chinese throughout the modules. Rather than touching every module, this file watches the
   DOM and swaps Chinese text nodes and the title / placeholder / aria-label / alt attributes for their English
   entries in i18n-en.js (window.POOH_EN). Switching back restores the exact original text.
   - Lookup order: exact text, then patterns ("{}" stands for a run-time value such as a count), then the text split
     at separators (" · ", "：", "，" …) with every piece found. Text that cannot be fully translated is left as it
     is, so user content (project names, chat messages, agent replies) never turns into a half-translated mix.
   - User-written text is skipped: inputs, textareas, editable areas and the user's chat turns.
   - The choice is kept in localStorage ("pooh-lang"); Chinese is the default.
   Must load before the other scripts so the page never flashes Chinese in English mode. */
'use strict';
(()=>{
 if(window.poohI18n)return;
 const KEY='pooh-lang',HAN=/[㐀-鿿豈-﫿]/,ATTRS=['title','placeholder','aria-label','alt'];
 const SKIP='script,style,textarea,input,select option[data-user],[contenteditable],code,pre,.turn-user,[data-no-i18n]';
 let lang='zh';try{lang=localStorage.getItem(KEY)==='en'?'en':'zh';}catch(e){}
 const dict=window.POOH_EN||{};
 const englishKeys={
  'No camera is available at this time':'这个时间没有可用的机位',
  'AI images':'AI 出图',
  'Match reference colors':'按参考图配色',
  'Primary reference photo':'主参考图',
  'Use as primary reference':'设为主参考图',
  'Apply to current scene':'应用到当前场景',
  'Reference materials':'参考图材质',
  'Object or part':'物体或部件',
  'Base color':'主色',
  'Save color':'保存颜色',
  'Material slot':'材质槽',
  'Video':'视频',
  'Image':'图片',
  'Import':'导入',
  'Image project':'图片项目',
  'Uploading photos':'正在上传照片',
  'Preparing reference materials':'正在准备参考图材质',
  'New scenes use colors from the primary photo.':'新场景默认使用主参考图的配色。',
  'The primary photo guides new materials. Saved colors stay locked.':'主参考图用于新材质，已保存的配色保持锁定。',
  'Build a scene from the imported photos':'根据导入的图片搭建场景',
  'Wait for the current edit or reload the latest scene version.':'请等待当前修改完成，或刷新至最新场景版本。',
  'Select an uploaded reference photo from this project.':'请选择本项目中上传的一张参考图。',
  'Select a primary reference photo before generating reference materials.':'生成参考图材质前，请先选一张主参考图。',
  'The primary reference photo could not be read.':'无法读取主参考图。',
  'Blender could not save the reference materials.':'Blender 无法保存参考图材质。',
  'No visible photo regions matched this scene. Generate a version with the primary photo registered.':'当前场景没有与主图匹配的可见取色区域。生成一个已配准主图的版本后再试。',
  'Open an editable scene before changing its materials.':'请先打开可编辑场景。',
  'Enable reference colors before changing reference materials.':'请先启用按参考图配色。',
  'Select a valid object material and color.':'请选择可修改的物体材质和颜色。',
  'The scene changed while the materials were being prepared. Reload and try again.':'准备材质期间场景已变化，请刷新后重试。',
  'Reference colors applied':'已应用参考图配色',
  'Object color edited':'已修改物体颜色',
  'Accepted edit':'接受修改',
  'GPU spatial evidence':'GPU 空间证据',
  'Current':'当前',
  'Restore this version':'恢复这个版本',
  'Version restored. The previous version is still available.':'已恢复版本，恢复前的版本仍保留'
 };
 const exact=new Map(),patterns=[];
 const norm=s=>s.replace(/\s+/g,' ').trim();
 for(const [zh,en] of Object.entries(dict)){
  const k=norm(zh);
  if(k.includes('{}')){
   const parts=k.split('{}').map(p=>p.replace(/[.*+?^${}()|[\]\\]/g,'\\$&'));
   patterns.push({re:new RegExp('^'+parts.join('(.+?)')+'$'),en,weight:k.replace(/\{\}/g,'').length});
  }else exact.set(k,en);
 }
 patterns.sort((a,b)=>b.weight-a.weight);
 const PUNCT=[[/（/g,' ('],[/）/g,') '],[/：/g,': '],[/，/g,', '],[/。/g,'. '],[/；/g,'; '],[/、/g,', '],[/！/g,'! '],[/？/g,'? '],[/[「」“”]/g,'"'],[/[『』]/g,"'"],[/…/g,'…']];
 const tidy=s=>{for(const [re,r] of PUNCT)s=s.replace(re,r);return s.replace(/ {2,}/g,' ').replace(/\( /g,'(').replace(/ \)/g,')').replace(/ ([,.;:!?])/g,'$1');};
 const cache=new Map();
 function core(k){
  if(!HAN.test(k))return k;
  if(exact.has(k))return exact.get(k);
  for(const p of patterns){const m=k.match(p.re);if(!m)continue;
   const vals=m.slice(1).map(v=>{const t=core(norm(v));return t==null?v:t;});let i=0;
   const out=p.en.replace(/\{\}/g,()=>vals[i++]??'');if(!HAN.test(out))return out;}
  // Split at separators and translate each piece; give up if any piece stays Chinese.
  const pieces=k.split(/(\s*[·|｜:：，,。；;、\n（）()「」“”"]\s*|\s+—\s+|\s+→\s+)/);
  if(pieces.length>1){let ok=true;const out=pieces.map(p=>{if(!HAN.test(p))return p;const t=core(norm(p));if(t==null){ok=false;return p;}return t;});
   if(ok)return tidy(out.join(''));}
  // A number can appear next to a known phrase, such as a count or a duration written without spaces.
  const m=k.match(/^([\d.,%+\-×x/ ]+)(.+)$/)||k.match(/^(.+?)([\d.,%+\-×x/ ]+)$/);
  if(m){const a=HAN.test(m[1])?core(norm(m[1])):m[1],b=HAN.test(m[2])?core(norm(m[2])):m[2];if(a!=null&&b!=null)return (a+' '+b).replace(/ {2,}/g,' ').trim();}
  return null;
 }
 // "1 objects" → "1 object"
 const one=s=>s.replace(/(^|[^\d.,])1 (objects|points|assets|kinds|frames|parts|faces|requests|steps|annotations|models|keys|photos|videos|regions|triangles|calls|pieces|images|shots|views|results)\b/g,(x,a,w)=>a+'1 '+w.slice(0,-1));
 function t(s){
  if(Object.hasOwn(englishKeys,s))return lang==='en'?s:englishKeys[s];
  if(lang!=='en'||!s||!HAN.test(s))return s;
  if(cache.has(s))return cache.get(s);
  const m=s.match(/^(\s*)([\s\S]*?)(\s*)$/);const r=core(norm(m[2]));
  const out=r==null?s:m[1]+one(r)+m[3];if(cache.size>5000)cache.clear();cache.set(s,out);return out;
 }

 // ---- DOM
 const texts=new WeakMap(),attrs=new WeakMap(),seen=[];   // seen: WeakRefs for switching back
 const skipped=el=>!!(el&&el.closest&&el.closest(SKIP)&&!el.closest('.turn-user .turn-chips'));   // the chips on a user turn are UI labels
 function doText(n){
  const rec=texts.get(n);if(rec&&n.data===rec.en)return;
  if(!HAN.test(n.data)||skipped(n.parentElement))return;
  const en=t(n.data);if(en===n.data)return;
  if(!rec)seen.push(new WeakRef(n));texts.set(n,{zh:n.data,en});n.data=en;
 }
 function doAttrs(el){
  if(el.nodeType!==1||el.closest('[data-no-i18n]'))return;
  let map=attrs.get(el);
  for(const a of ATTRS){const v=el.getAttribute(a);if(v==null||!HAN.test(v))continue;
   const rec=map?.[a];if(rec&&v===rec.en)continue;const en=t(v);if(en===v)continue;
   if(!map){map={};attrs.set(el,map);seen.push(new WeakRef(el));}map[a]={zh:v,en};el.setAttribute(a,en);}
 }
 function walk(root){
  if(!root)return;
  if(root.nodeType===3)return doText(root);
  if(root.nodeType!==1&&root.nodeType!==9&&root.nodeType!==11)return;
  if(root.nodeType===1)doAttrs(root);
  // Attributes are translated everywhere (labels of inputs too); text only outside user-written areas.
  const w=document.createTreeWalker(root,NodeFilter.SHOW_ELEMENT|NodeFilter.SHOW_TEXT);
  for(let n=w.nextNode();n;n=w.nextNode()){if(n.nodeType===3)doText(n);else doAttrs(n);}
 }
 let busy=false;
 const observer=new MutationObserver(list=>{
  if(busy)return;busy=true;
  try{for(const m of list){
   if(m.type==='characterData')doText(m.target);
   else if(m.type==='attributes')doAttrs(m.target);
   else for(const n of m.addedNodes)walk(n);
  }}finally{busy=false;}
  if(HAN.test(document.title))document.title=t(document.title);
 });
 function start(){observer.observe(document.documentElement,{subtree:true,childList:true,characterData:true,attributes:true,attributeFilter:ATTRS});walk(document.body||document.documentElement);document.title=t(document.title);}
 function restore(){
  observer.disconnect();
  for(const ref of seen){const n=ref.deref();if(!n)continue;
   const rec=texts.get(n);if(rec&&n.data===rec.en)n.data=rec.zh;
   const map=attrs.get(n);if(map)for(const [a,r] of Object.entries(map))if(n.getAttribute(a)===r.en)n.setAttribute(a,r.zh);}
  // Keep the list: a node translated again later still has its record, and must be found again on the next switch back.
  for(let i=seen.length-1;i>=0;i--)if(!seen[i].deref())seen.splice(i,1);
  cache.clear();
 }
 const titleZh=document.title;
 function set(next){
  next=next==='en'?'en':'zh';if(next===lang)return;
  try{localStorage.setItem(KEY,next);}catch(e){}
  if(next==='zh'){lang='zh';restore();document.title=titleZh;}else{lang='en';start();}
  document.documentElement.lang=next==='en'?'en':'zh-CN';sync();
  window.dispatchEvent(new CustomEvent('pooh-language',{detail:{lang:next}}));
 }

 // Language switch in the top bar, or in the top-right corner when there is no bar.
 const sw=document.createElement('button');sw.type='button';sw.id='lang-switch';sw.dataset.noI18n='';
 sw.innerHTML='<span data-l="zh">中</span><span data-l="en">EN</span>';
 sw.onclick=()=>set(lang==='en'?'zh':'en');
 function sync(){sw.dataset.lang=lang;sw.title=lang==='en'?'Language: English · 切换到中文':'语言：中文 · Switch to English';sw.setAttribute('aria-label',sw.title);}
 function place(){
  const bar=document.body?.classList.contains('entry-open')?null:document.querySelector('.topbar, .phone-controller #phone-settings-tools');   // start page covers the bar
  if(bar){if(sw.parentNode!==bar||bar.lastElementChild!==sw)bar.append(sw);sw.classList.remove('floating');}
  else if(document.body&&sw.parentNode!==document.body){document.body.append(sw);sw.classList.add('floating');}
 }
 sync();
 if(lang==='en'){document.documentElement.lang='en';start();}
 document.addEventListener('DOMContentLoaded',()=>{place();if(lang==='en')walk(document.body);});
 setInterval(place,400);
 window.poohI18n={breakdownLabels:{scene:"场次 {}",selectScene:"选择此场次",mergeScene:"并入上一场次",fade:"淡出淡入",dissolve:"叠化",transitionHint:"可能换场或换了时段",organizer:"自动整理设置",model:"整理模型",effort:"推理强度",title:"视频拆解",settings:"长视频检查设置",location:"场地 {}",shot:"镜头 {}"},frameListLabels:{"清单": "清单", "画布": "画布", "只看这一帧": "只看这一帧", "帧": "帧", "已选": "已选", "全选": "全选", "全不选": "全不选", "为选中的帧准备方案": "为选中的帧准备方案", "确认并出图": "确认并出图", "这些参考图用于全部帧": "这些参考图用于全部帧", "共用参考": "共用参考", "用于全部 {} 帧": "用于全部 {} 帧", "上一帧": "上一帧", "下一帧": "下一帧", "白模": "白模", "原片对应时刻": "原片对应时刻", "没有对应的原片画面": "没有对应的原片画面", "选择此帧": "选择此帧", "新": "新", "方案已核对": "方案已核对", "已出图": "已出图", "此帧参考": "此帧参考", "放大看": "放大看", "在画布中打开": "在画布中打开", "在导演台中打开": "在导演台中打开", "删除这一帧": "删除这一帧", "已移除出图帧，结果保留在历史中": "已移除出图帧，结果保留在历史中"},editLabels:{queueTime:'排队用时',upper:'上半部',lower:'下半部',left:'左半部',right:'右半部',title:'修改结果',quick:'快速重出',variant:'再来一张',locked:'其余不变',mask:'修改遮罩'},canvasLabels:{keyframe:'动画关键帧',keyframeSource:'当前动画帧 · 原图仅作风格参考',bindingScope:'外观卡只用于所选物体，不改变其他物体',title:'AI 出图画布',pins:'已选出图帧',storyboard:'分镜表'},viewImageRoles:{'design-card':'物体外观卡','established-look':'已确定外观',identity:'认人图',expression:'表情和动作细节',setting:'布景图',prop:'道具参考',style:'风格参考',lighting:'光线参考',base:'编辑底图'},get lang(){return lang;},set,t,
  dateTime:seconds=>new Date(seconds*1000).toLocaleString(lang==='en'?'en-GB':'zh-CN')
 };
})();
