/* Finished film generation sends the white-model film, source stills and shot notes to the video model selected by the operator
   (app/film_generate.py); the result comes back joined at the same cuts with the original sound. No backend, no button. */
'use strict';
(()=>{
 const S=window.PoohPrevisStage,X=window.PoohPrevisExport,shot=window.poohShotMode,stage=window.poohStage,$=id=>document.getElementById(id);if(!S||!X||!shot||!window.poohFilmExport?.white||window.poohGenerate)return;
 const tr=t=>window.poohI18n?.t(t)??t,lang=()=>window.poohI18n?.lang==='en'?'en':'zh',el=(t,c,x)=>{const e=document.createElement(t);if(c)e.className=c;if(x!==undefined)e.textContent=x;return e;};
 const open=el('button','shot-btn shot-primary','生成成片');open.type='button';open.id='film-generate';open.hidden=true;$('film-pack').before(open);
 const row=el('div');row.id='film-job';row.hidden=true;$('film-pack').after(row);
 const dialog=el('dialog');dialog.id='generate-dialog';dialog.setAttribute('aria-labelledby','generate-title');
 dialog.innerHTML='<h2 id="generate-title">生成成片</h2><p>把白模影片、原片截图和镜头说明交给你配置的视频模型，再按现在的剪辑拼好，配上原声。</p><label for="generate-backend">模型</label><select id="generate-backend"></select><label for="generate-look">画面要求（可不填，默认按原片的样子）</label><textarea id="generate-look" rows="3" maxlength="2000" placeholder="例如：真人实拍，傍晚暖光，浅景深"></textarea><div id="generate-first-row"><label for="generate-first">首帧（决定画面的样子）</label><select id="generate-first"><option value="">不用</option><option value="original">原片第一帧（要求成片开头就是原片机位）</option><option value="upload">上传一张真实感图片</option></select><input type="file" id="generate-file" accept="image/*" hidden></div><p id="generate-cost"></p><label class="generate-check"><input type="checkbox" id="generate-confirm"><span></span></label><footer><button type="button" class="shot-btn" id="generate-close">取消</button><button type="button" class="shot-btn shot-primary" id="generate-go">开始</button></footer>';document.body.append(dialog);
 let list=[],job=null,pid=null,poll=0,failed=0,all=[];
 const picked=()=>list.find(b=>b.id===$('generate-backend').value)||list[0];
 function terms(){const b=picked(),box=dialog.querySelector('.generate-check');box.hidden=!b?.notice;box.querySelector('span').textContent=b?.notice?b.notice+' '+tr('我确认有权使用。'):'';$('generate-go').disabled=!b||!!b.notice&&!$('generate-confirm').checked;$('generate-first-row').hidden=!b?.first_frame;$('generate-cost').hidden=b?.prompt!=='six-part';$('generate-cost').textContent=tr('每段约 14 秒以内，用 1 次 Codex 写画面说明，写得不合格会再用 1 次。');$('generate-file').hidden=$('generate-first').value!=='upload';}
 $('generate-first').onchange=terms;
 async function picture(file){const i=await createImageBitmap(file),k=Math.min(1,1920/Math.max(i.width,i.height)),c=document.createElement('canvas');c.width=Math.round(i.width*k);c.height=Math.round(i.height*k);c.getContext('2d').drawImage(i,0,0,c.width,c.height);return c.toDataURL('image/jpeg',.94);}
 $('generate-backend').onchange=()=>{$('generate-confirm').checked=false;terms();};$('generate-confirm').onchange=terms;$('generate-close').onclick=()=>dialog.close();
 open.onclick=()=>{if(active())return shot.say('正在生成另一条影片，请等它结束。');$('generate-backend').replaceChildren(...list.map(b=>{const o=new Option(b.name,b.id);o.dataset.noI18n='';return o;}));$('generate-confirm').checked=false;terms();$('generate-first').value='';terms();dialog.showModal();};
 const active=()=>job&&['queued','running'].includes(job.status);
 function show(){
  open.hidden=!list.length;row.hidden=!job;if(!job)return;row.replaceChildren();
  if(active()){const t=el('p','',tr(job.message||'正在排队…')+(job.stage?' · '+job.stage:''));t.dataset.noI18n='';const bar=el('progress');bar.max=1;if(job.progress!==undefined)bar.value=job.progress;const stop=el('button','shot-btn','停止');stop.type='button';stop.onclick=async()=>{stop.disabled=true;try{job=await api(`/api/projects/${pid}/generate/${job.id}`,{method:'DELETE'});}catch(e){shot.say(e.message);}show();};row.append(t,bar,stop);}
  else if(job.status==='done'){const v=el('video');v.controls=true;v.playsInline=true;v.preload='metadata';v.src=assetURL(job.film);const a=el('a','shot-btn','下载成片');a.href=`/api/projects/${pid}/files/${job.film}?download=1`;a.download='film.mp4';row.append(v,a);}
  else row.append(el('p','director-bad',job.message||'没有完成'));
 }
 async function refresh(){
  const id=state.project?.id||null;if(id!==pid){pid=id;job=null;list=[];all=[];failed=0;show();}if(!id||document.hidden)return;
  try{const v=await api(`/api/projects/${id}/generate`);if(state.project?.id!==id)return;list=v.backends;all=v.jobs;const next=v.jobs[v.jobs.length-1]||null,key=JSON.stringify(next);if(key!==JSON.stringify(job)||open.hidden!==!list.length){job=next;show();}failed=0;}catch{failed++;}
 }
 async function tick(){clearTimeout(poll);await refresh();poll=setTimeout(tick,active()?3000:failed?30000:20000);}
 $('generate-go').onclick=async()=>{
  const b=picked(),look=$('generate-look').value.trim();if(!b||b.notice&&!$('generate-confirm').checked)return;let first=b.first_frame&&$('generate-first').value||null;if(first==='upload'){const f=$('generate-file').files[0];if(!f)return $('generate-file').focus();try{first=await picture(f);}catch{return shot.say('这张图片读不出来');}}dialog.close();const codex=window.poohCodexModels?.selection?.()||{};
  const id=state.project.id,sound=$('film-sound').hidden||$('film-sound').getAttribute('aria-checked')==='true';
  const r=await window.poohFilmExport.white();if(!r||state.project?.id!==id)return;
  try{
   let feet=null;try{feet=stage.contacts?.(stage.doc)||null;}catch(e){console.warn('physics',e);}
   const doc=stage.doc,stills=(await window.poohWatch?.originals?.())||[],total=Math.max(...r.ranges.map(([a,n])=>a+n)),starts=X.hardCuts(r.ranges.map(v=>v[0]),total,i=>r.plan?.pose(i/r.fps),doc.scale.units),of=f=>r.ranges.findIndex(([a,n])=>f>=a&&f<a+n),reading=window.poohDirector?.reading?.()||[];
   const blockNote=r.blocks?(lang()==='en'?'The guide video uses solid blocks as placeholders for people, animals and moving props. Preserve their motion, identity and facing; render the intended subjects, not literal boxes.':'引导视频中人物、动物和动态道具以体块占位。保留走位、身份和朝向；生成真实主体，不要把方块当成最终外观。'):'';
   const payload={backend:b.id,export:r.film.split('/')[2],starts,shots:starts.map(f=>((blockNote?blockNote+'\n':'')+X.describe(S,doc,r.ranges[of(f)],of(f)+1,r.fps,lang(),feet)).slice(0,2000)),
    scene:reading.map(m=>`${m.t.toFixed(1)} s: ${m.see}`+m.people.filter(p=>p.looks_at).map(p=>` ${name(p.who)} → ${name(p.looks_at)}.`).join('')).join('\n').slice(0,6000),look,references:stills.map(f=>f.canvas.toDataURL('image/jpeg',.92)),
    origin:Math.max(0,window.spatialSceneAnimation?.info?.().videoOrigin||0),sound,...(first?{first}:{}),...(b.prompt==='six-part'?{...(codex.codex_model?{model:codex.codex_model}:{}),...(codex.codex_effort?{effort:codex.codex_effort}:{})}:{}),...(b.notice?{confirmed:true}:{})};
   const reviewDialog=el('dialog'),sheet=poohGenerationPlan.sheet({confirmLabel:'确认并生成成片'});
   const close=el('button','shot-btn','取消');close.onclick=()=>reviewDialog.close();
   reviewDialog.append(sheet.element,close);document.body.append(reviewDialog);
   const describe=language=>{
    const shots=starts.map(f=>X.describe(S,doc,r.ranges[of(f)],of(f)+1,r.fps,language,feet));
    return [b.name,blockNote,...shots,...stills.map((s,i)=>(language==='en'?'Source frame ':'原片参考 ')+(i+1)+' · '+s.t+' s'),payload.look].filter(Boolean).join('\n');
   };
   const display=()=>sheet.display({zh:describe('zh'),en:describe('en')});
   sheet.revise.onclick=()=>{if(sheet.note.value.trim())payload.look=sheet.note.value.trim();sheet.note.value='';display();};
   sheet.go.onclick=async()=>{if(state.project?.id!==id||sheet.note.value.trim())return;
    sheet.go.disabled=true;
    try{job=await api(`/api/projects/${id}/generate`,{method:'POST',body:JSON.stringify(payload)});pid=id;reviewDialog.close();show();tick();}
    catch(e){shot.say(e.message);sheet.go.disabled=false;}
   };
   reviewDialog.onclose=()=>reviewDialog.remove();display();reviewDialog.showModal();
  }catch(e){shot.say(e.message);}
 };
 const name=id=>stage.thing(id)?.name||stage.doc.actors.find(a=>a.id===id)?.name||String(id).replace(/^set:/,'').replace(/__.*$/,'').replace(/_/g,' ');
 tick();setInterval(()=>{if((state.project?.id||null)!==pid)tick();},1500);
 window.poohGenerate={refresh:tick,info:()=>({list,job,all,id:pid})};
})();
