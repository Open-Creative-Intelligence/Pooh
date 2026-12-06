/* The import gate and the project’s saved shot list share the same inspection. */
(() => {
  'use strict';
  const tr = value => window.poohI18n?.t(value) || value;
  const element = (tag, value) => {
    const node = document.createElement(tag);
    if (value) node.textContent = tr(value);
    return node;
  };
  function button(label, action) {
    const node = element('button', label);
    node.type = 'button';
    node.onclick = action;
    return node;
  }
  const defaults = {seconds:90, shots:12, locations:1, threshold:.20};
  const configKey = 'pooh-video-breakdown-settings';
  const defaultAgent = {model:'gpt-6.2-astra',effort:'medium',timeout_seconds:420};
  const efforts = ['minimal','low','medium','high','xhigh','max'];
  const agentKey = 'pooh-video-breakdown-agent';
  function agentPreferences() {
    try { return {...defaultAgent, ...JSON.parse(localStorage.getItem(agentKey) || '{}')}; }
    catch { return {...defaultAgent}; }
  }
  function agentText(config) {
    const {model,effort,timeout_seconds:timeout} = config || defaultAgent;
    const label = tr('整理模型 {} · 推理强度 {}').replace('{}',model).replace('{}',effort);
    return timeout ? label+' · '+tr('单批超时 {} 秒').replace('{}',timeout) : label;
  }
  function settings() {
    try { return {...defaults, ...JSON.parse(localStorage.getItem(configKey) || '{}')}; }
    catch { return {...defaults}; }
  }
  const base = (pid, media) => '/api/projects/' + pid + '/videos/' + media.id;
  const projectFile = (pid, path) => '/api/projects/' + pid + '/files/' +
    path.split('/').map(encodeURIComponent).join('/');
  const post = (path, data) => api(path, {method:'POST', body:JSON.stringify(data)});
  const inspect = (pid, media) => post(base(pid, media) + '/inspection', {settings:settings(),agent_settings:agentPreferences()});
  const clock = value => {
    const seconds = Math.max(0, value);
    return [Math.floor(seconds/3600), Math.floor(seconds/60)%60, (seconds%60).toFixed(2)]
      .map((n,i) => String(n).padStart(i === 2 ? 5 : 2, '0')).join(':');
  };
  function modal(title) {
    const dialog = element('dialog');
    dialog.className = 'video-breakdown-dialog';
    const header = element('header');
    header.append(element('h2',title),button('关闭',()=>dialog.close()));
    dialog.append(header);
    dialog.addEventListener('close',()=>dialog.remove());
    document.body.append(dialog);
    dialog.showModal();
    return dialog;
  }
  const sheet = element('link');
  sheet.rel = 'stylesheet';sheet.href = '/video-breakdown.css?v=scene-first-1';document.head.append(sheet);

  function configure({agent=agentPreferences(), onSave}={}) {
    const dialog = modal(onSave?'自动整理设置':'长视频检查设置'), form = element('form');
    const fields = {seconds:'时长阈值（秒）',shots:'镜头数阈值',locations:'场地数阈值',threshold:'剪切检测阈值'};
    const values = settings();
    for (const [key,label] of onSave ? [] : Object.entries(fields)) {
      const field = element('label', label), input = element('input');
      input.name = key;input.type = 'number';input.required = true;
      input.min = key === 'threshold' ? '.05' : '1';
      input.max = key === 'threshold' ? '.95' : key === 'seconds' ? '86400' : '4000';
      input.step = key === 'threshold' ? '.01' : '1';
      input.value = values[key];field.append(input);form.append(field);
    }
    const modelLabel=element('label','整理模型'), model=element('input');
    model.name='model';model.required=true;model.maxLength=128;
    model.pattern='[a-zA-Z0-9][a-zA-Z0-9._\\-]{0,127}';model.value=agent.model;
    modelLabel.append(model);
    const effortLabel=element('label','推理强度'), effort=element('select');
    for (const value of efforts) {
      const option=element('option',value);option.value=value;effort.append(option);
    }
    effort.value=agent.effort;effort.name='effort';effortLabel.append(effort);
    const error=element('output'), save=element('button','保存');
    form.append(modelLabel,effortLabel,save,error);
    form.onsubmit = async event => {
      event.preventDefault();
      save.disabled=true;
      const next={model:model.value,effort:effort.value};
      try {
        if(onSave)await onSave(next);
        else {
          const data=new FormData(form);
          const inspection=Object.fromEntries(Object.keys(fields).map(key=>[key,Number(data.get(key))]));
          localStorage.setItem(configKey,JSON.stringify(inspection));
        }
        localStorage.setItem(agentKey,JSON.stringify(next));
        dialog.close();
      } catch(e) {error.textContent=e.message;}
      finally {save.disabled=false;}
    };
    dialog.append(form);
  }

  function rangePicker(dialog, pid, media, doc, finish) {
    const panel = element('section');
    const player = element('video');
    player.src = projectFile(pid,media.path);player.controls = true;player.preload = 'metadata';
    const a = element('input'), b = element('input'), output = element('output');
    for (const [input,label] of [[a,'片段起点'],[b,'片段终点']]) {
      input.type='range';input.min=0;input.max=doc.duration;input.step='any';
      input.setAttribute('aria-label',tr(label));
    }
    a.value=0;b.value=doc.duration;
    const update = input => {
      output.textContent = clock(Number(a.value)) + '–' + clock(Number(b.value));
      use.disabled = Number(a.value) >= Number(b.value);
      if (input && player.readyState) player.currentTime = Math.min(Number(input.value),doc.duration-.01);
    };
    a.oninput=()=>update(a);b.oninput=()=>update(b);
    const use = button('用这一段建模',()=>finish({type:'range',start:Number(a.value),end:Number(b.value)}));
    update();panel.append(player,a,b,output,use);dialog.append(panel);
  }

  function choose(pid, media, doc, count = 1) {
    return new Promise(resolve => {
      const dialog = modal('长视频导入检查');
      let answer = null;
      const finish = value => {answer=value;dialog.close();};
      const message = tr('时长 {}，检测到约 {} 个镜头，大约 {} 个场地。')
        .replace('{}',clock(doc.duration)).replace('{}',doc.shots.length).replace('{}',doc.locations);
      dialog.append(element('p', media.name),element('p',message),
        element('p','整段一起建模会很慢，不同地点可能混在一起。'));
      if (count > 1) dialog.append(element('p','其他已上传视频会保留在原项目中。'));
      const consent = element('label','用 Codex 自动整理（推荐）');
      const check = element('input');check.type='checkbox';check.checked=true;
      check.disabled=!state.boot?.execution_enabled;consent.prepend(check);
      const batches = doc.batches.length;
      const thumbs = doc.scene_plan
        ? doc.scene_plan.reduce((n,scene)=>n+Math.max(3,scene.representatives.length),0)+
          doc.batches.reduce((n,b)=>n+Math.min(4,b.start)*6,0)
        : doc.shots.length*3+doc.batches.reduce((n,b)=>n+Math.min(6,b.start),0);
      if (doc.scenes) dialog.append(element('p',tr('本地识别出约 {} 个场次。').replace('{}',doc.scenes.length)));
      const estimate = tr('缩略图会发送给你的 ChatGPT 账号并消耗额度。预计最多 {} 张图，{} 批。')
        .replace('{}',thumbs).replace('{}',batches);
      const current=doc.opened ? doc.agent : agentPreferences();
      dialog.append(consent,element('p',estimate),element('p',agentText(current)));
      const actions = element('nav');
      actions.append(button('拆解（推荐）',()=>finish({type:'split',agent:check.checked&&!check.disabled})),
        button('只取一段',()=>{
          if (dialog.querySelector('video')) return;
          rangePicker(dialog,pid,media,doc,finish);
        }),
        button('整段导入',()=>finish({type:'full'})));
      dialog.append(actions);
      dialog.addEventListener('close',()=>resolve(answer));
    });
  }

  async function show(pid, media, initial, {agent = false, onSegment} = {}) {
    const url = base(pid,media), dialog = modal('视频拆解');
    const info = element('section'), progress = element('section'), groups = element('section');
    const error = element('output'), chosen = new Set();
    let doc = initial, saving = false, stopped = false, observedRequest = 0, page = 0;
    dialog.append(info, progress, error, groups);
    const toolbar = element('nav'), selection = element('output'), crossLabel = element('label','包含跨时段镜头');
    const cross = element('input');cross.type='checkbox';crossLabel.prepend(cross);
    const verifyGPU=!!state.boot?.location_verification_enabled;
    const probeLabel=element('label','试对齐相似场地（增加 GPU 时间）');
    const probe=element('input');probe.type='checkbox';probe.checked=true;probeLabel.prepend(probe);
    const runsBox=element('section');
    let runs=[],shotResults=new Map();
    async function refreshRuns(){
      runs=await api(url+'/location-verification');
      shotResults=new Map(runs.flatMap(r=>(r.shots||[]).map(s=>[s.id,s])));
      runsBox.replaceChildren();
      for(const run of runs){
        const row=element('p'),link=element('a','打开场地项目');
        link.href='?project='+encodeURIComponent(run.project_id);
        const labels={done:'已完成',queued:'排队中',running:'核验中',failed:'失败',interrupted:'已中断'};
        row.append(link,element('span',' · '+tr(labels[run.state])+(run.message?' · '+run.message:'')));
        if(run.candidate?.suggested){
          const group=run.candidate.group;
          const name=doc.scenes?.find(s=>s.group===group)?.review?.name||group;
          row.append(element('span',tr('可能是同一场地：{}').replace('{}',name)));
          if(run.candidate.decision!=='confirmed')row.append(button('确认合并场地',async()=>{
            try{await post(url+'/location-verification/confirm',{project_id:run.project_id});
              doc=await api(url+'/inspection');await refreshRuns();render();}catch(e){error.textContent=e.message;}
          }));
        }
        runsBox.append(row);
      }
    }
    const extract = button('用这些建模', async () => {
      if (saving || !chosen.size) return;
      saving=true;extract.disabled=true;
      try {
        if(verifyGPU){
          await post(url+'/location-verification',{ids:[...chosen],compare:probe.checked});
          await refreshRuns();render();return;
        }
        const result=await post(url+'/segment',{ids:[...chosen],cross_time:cross.checked});
        dialog.close();
        if (onSegment) await onSegment(result);
        else await window.poohImportDialog.continueSegment(result);
      } catch (e) {error.textContent=e.message;toast(e.message);}
      finally {saving=false;updateSelection();}
    });
    toolbar.append(extract,verifyGPU?probeLabel:crossLabel,selection);info.append(runsBox);info.append(element('p',media.name),toolbar);
    const updateSelection = () => {
      selection.textContent=tr('已选 {} 个镜头').replace('{}',chosen.size);
      extract.disabled=saving||!chosen.size;
      const ids=[...chosen].sort((a,b)=>a-b);
      if (!verifyGPU && !cross.checked && ids.length > 1 && doc.shots.some(s=>s.id>ids[0]&&s.id<=ids.at(-1)&&
          ['possible','confirmed'].includes(s.jump))) {
        selection.textContent+=' · '+tr('默认只取第一个时段。');
      }
    };
    cross.onchange=updateSelection;
    const action = async (name, data = {}, quiet = true) => {
      const request=++observedRequest;
      try {
        const next=await post(url+'/breakdown',{action:name,language:window.poohI18n?.lang,...data});
        if (!stopped && request===observedRequest) {doc=next;render();}
      } catch(e) {if(!quiet)throw e;if(!stopped)error.textContent=e.message;}
    };
    const labels = {
      'extreme-wide':'远景',wide:'全景',medium:'中景',close:'近景','extreme-close':'特写',
      daytime:'白天',evening:'傍晚',night:'夜晚',flashback:'闪回',
      static:'固定',pan:'摇', 'zoom/dolly':'推拉',follow:'跟',handheld:'手持',unknown:'无法判断'
    };
    function shotRow(shot, canSplit) {
      const row=element('article');row.dataset.shot=shot.id;
      const check=element('input');check.type='checkbox';check.checked=chosen.has(shot.id);
      check.setAttribute('aria-label',tr('选择镜头 {}').replace('{}',shot.id));
      check.onchange=()=>{if(check.checked)chosen.add(shot.id);else chosen.delete(shot.id);updateSelection();};
      const thumb=element('img');
      thumb.loading='lazy';thumb.src=projectFile(pid,'evidence/video-breakdown/'+media.id+'/'+shot.thumb);
      thumb.alt=tr('镜头 {}').replace('{}',shot.id);
      const details=element('div'), description=element('p');
      details.append(element('strong',thumb.alt),element('span',' · '+clock(shot.start)+'–'+clock(shot.end)+' · '+(shot.end-shot.start).toFixed(2)+' s'));
      if (shot.transition) {
        const transition=shot.transition, type=transition.kind==='cross_dissolve'?'叠化':'淡出淡入';
        const tag=element('p',tr(type)+' · '+clock(transition.start)+'–'+clock(transition.end));
        tag.className='breakdown-transition';
        tag.dataset.transition=transition.kind;
        if (transition.black_start!=null) {
          tag.title=tr('黑场 {}–{}').replace('{}',clock(transition.black_start)).replace('{}',clock(transition.black_end));
        }
        details.append(tag);
      }
      if (shot.review) {
        description.textContent=shot.review.description;
        details.append(description,element('small',[
          tr(labels[shot.review.size]||shot.review.size),tr(labels[shot.review.movement]||shot.review.movement),
          ...((shot.review.time&&shot.review.time!=='unknown') ? [tr(labels[shot.review.time]||shot.review.time)] : []),
          ...shot.review.people,...shot.review.actions].filter(Boolean).join(' · ')));
        if (shot.group!==shot.local_group || shot.jump!==shot.local_jump) {
          details.append(element('p','Codex 已调整分类'));
        }
      }
      const tools=element('nav');
      const located=shotResults.get(shot.id);
      if(located){
        const labels={located:'已定位',unlocated:'属于此场地但未定位',suspect:'可能不是这里'};
        details.append(element('strong',labels[located.status]));
        if(located.reason==='frame_budget')details.append(element('small','受帧数上限影响，未抽到此镜头'));
        const field=element('label','镜头归属'),pick=element('select');
        for(const group of new Set(doc.shots.map(s=>s.group))){
          const option=element('option',doc.scenes?.find(s=>s.group===group)?.review?.name||group);
          option.value=group;pick.append(option);
        }
        pick.value=shot.group;pick.onchange=()=>action('assign-location',{shot:shot.id,group:pick.value});
        field.append(pick);tools.append(field);
      }
      if (canSplit) tools.append(button(doc.scenes?'从此镜头拆场次':'从此镜头拆组',
        ()=>action(doc.scenes?'scene-split':'split',{shot:shot.id})));
      if (shot.jump==='possible') tools.append(element('strong',shot.transition?'可能换场或换了时段':'可能换了时段'),
        button('确认时段变化',()=>action('jump',{shot:shot.id,jump:'confirmed'})),
        button('忽略',()=>action('jump',{shot:shot.id,jump:'ignored'})));
      if (shot.transition_hint && !shot.jump) tools.append(element('small','可能换场或换了时段'));
      if (shot.jump==='confirmed') tools.append(element('strong','已确认换了时段'),
        button('忽略',()=>action('jump',{shot:shot.id,jump:'ignored'})));
      row.append(check,thumb,details,tools);return row;
    }
    function render() {
      updateSelection();
      const done=doc.batches.filter(b=>b.state==='done').reduce((n,b)=>n+b.stop-b.start,0);
      const total=doc.scene_plan?.length||doc.shots.length;
      progress.replaceChildren(element('output',tr(doc.scene_plan?'已整理 {} / {} 个场次':'已整理 {} / {} 个镜头')
        .replace('{}',done).replace('{}',total)));
      const running=doc.batches.find(batch=>batch.state==='running');
      const config=doc.agent || defaultAgent;
      progress.append(element('p',agentText(running?.model ? running : config)));
      if (running?.model && (running.model!==config.model || running.effort!==config.effort)) {
        progress.append(element('p',tr('后续批次使用')+' · '+agentText(config)));
      }
      progress.append(button('自动整理设置',()=>configure({agent:config,
        onSave:value=>action('agent-settings',{agent_settings:value},false)})));
      if (state.boot?.execution_enabled) {
        const agentReady=doc.batches.some(b=>['pending','running'].includes(b.state));
        if (agentReady) progress.append(button(doc.paused?'继续整理':'暂停整理',()=>action(doc.paused?'resume':'pause')));
        progress.append(element('small','Codex 整理会发送缩略图并消耗账号额度，暂停会在当前批次结束后生效。'));
      }
      doc.batches.forEach((batch,i)=>{
        if (!['done','failed','undone'].includes(batch.state)) return;
        const label=tr('批次 {}').replace('{}',i+1);
        const b=button(label+' · '+tr(batch.state==='done'?'撤销整理':'重试整理'),
          ()=>action(batch.state==='done'?'undo':'retry',{batch:i}));
        b.title=[batch.model&&agentText(batch),batch.error].filter(Boolean).join('\n');
        progress.append(b);
      });
      const grouped = new Map();
      for (const shot of doc.shots) {
        if (!grouped.has(shot.group)) grouped.set(shot.group,[]);
        grouped.get(shot.group).push(shot);
      }
      const sceneOrder=new Map((doc.scenes||[]).map((scene,i)=>[scene.id,i+1]));
      const sceneEvidence={start:'视频起点',fade_through_black:'淡出淡入',cross_dissolve:'叠化',
        establishing_view:'外景空镜',lighting_change:'亮度或色温变化',new_view_context:'画面环境变化',
        manual_boundary:'手动拆分',review_boundary:'Codex 复核边界',palette_change:'色彩变化'};
      const groupNameFromScene=id=>doc.scenes?.find(scene=>scene.group===id&&scene.review?.name)?.review.name;
      const order=[...grouped.keys()], groupNumbers=new Map(order.map((id,i)=>[id,i+1]));
      let offset=0;
      const perPage=100;
      const totalPages=Math.ceil(doc.shots.length/perPage);
      page=Math.min(page,totalPages-1);
      groups.replaceChildren();
      if(totalPages>1) {
        const nav=element('nav');
        const prev=button('上一页',()=>{page--;render();});
        const next=button('下一页',()=>{page++;render();});
        prev.disabled=page===0;next.disabled=page>=totalPages-1;
        nav.append(prev,element('span',(page+1)+' / '+totalPages),next);groups.append(nav);
      }
      for (const [id, rows] of grouped) {
        const start=offset;offset+=rows.length;
        const visible=rows.slice(Math.max(0,page*perPage-start),Math.min(rows.length,(page+1)*perPage-start));
        if (start>=(page+1)*perPage || offset<=page*perPage) continue;
        const section=element('section');section.className='breakdown-group';section.dataset.group=id;
        const header=element('header');
        const groupName=groupNameFromScene(id)||rows.find(s=>s.review?.name)?.review.name||tr('场地 {}').replace('{}',groupNumbers.get(id));
        const heading=element('h3',groupName);heading.draggable=true;
        heading.ondragstart=e=>e.dataTransfer.setData('application/pooh-shot-group',id);
        header.ondragover=e=>e.preventDefault();
        header.ondrop=e=>{e.preventDefault();const from=e.dataTransfer.getData('application/pooh-shot-group');if(from&&from!==id)action('merge',{from,to:id});};
        header.append(heading,button('选择这一组',()=>{
          for(const shot of rows) chosen.add(shot.id);
          render();
        }));
        const n=groupNumbers.get(id)-1;
        if(n>0) header.append(button('并入上一组',()=>action('merge',{from:id,to:order[n-1]})));
        section.append(header);
        if (doc.scenes) {
          for (const scene of doc.scenes.filter(item=>item.group===id)) {
            const memberShots=visible.filter(shot=>shot.scene_id===scene.id);
            if (!memberShots.length) continue;
            const block=element('section');
            block.className='breakdown-scene';block.dataset.scene=scene.id;
            const bar=element('header'), title=element('h4',tr('场次 {}').replace('{}',sceneOrder.get(scene.id))
              +' · '+clock(scene.start)+'–'+clock(scene.end));
            const controls=element('nav');
            controls.append(button('选择此场次',()=>{
              for (const shot of rows) if (shot.scene_id===scene.id) chosen.add(shot.id);
              render();
            }));
            if (scene.first_shot>1) controls.append(button('并入上一场次',()=>action('scene-merge',{shot:scene.first_shot})));
            bar.append(title,controls);block.append(bar);
            const evidence=scene.evidence.map(item=>tr(sceneEvidence[item.kind]||item.kind));
            if (evidence.length) block.append(element('small',evidence.join(' · ')));
            if (scene.review) {
              const summary=[tr(labels[scene.review.time]||scene.review.time),scene.review.description].filter(Boolean);
              if(summary.length)block.append(element('p',summary.join(' · ')));
            }
            block.append(...memberShots.map(shot=>shotRow(shot,shot.id!==scene.first_shot)));
            section.append(block);
          }
        } else {
          section.append(...visible.map(shot=>shotRow(shot,shot!==rows[0])));
        }
        groups.append(section);
      }
    }
    if(verifyGPU){try{await refreshRuns();}catch(e){error.textContent=e.message;}}
    render();
    if (!doc.opened || agent) {
      await action('open',{agent,...(doc.opened?{}:{agent_settings:agentPreferences()})});
    }
    const timer=setInterval(async()=>{
      if(!stopped&&runs.some(r=>['running','queued'].includes(r.state))){
        try{await refreshRuns();if(!stopped)render();}catch(e){error.textContent=e.message;}
      }
      if(stopped||!doc.batches.some(b=>b.state==='running'||(!doc.paused&&b.state==='pending')))return;
      const request=observedRequest;
      try {
        const next=await api(url+'/inspection');
        if (!stopped&&request===observedRequest&&JSON.stringify(next.batches)!==JSON.stringify(doc.batches)) {
          doc=next;render();
        }
      } catch(e) {if(!stopped)error.textContent=e.message;}
    },1500);
    if (!dialog.open) {stopped=true;clearInterval(timer);}
    dialog.addEventListener('close',()=>{stopped=true;clearInterval(timer);});
    return dialog;
  }

  function projectChanged(project) {
    const previous=document.querySelector('#video-breakdown-project');
    if (project?.videos?.length && previous?.dataset.project===project.id) return;
    previous?.remove();
    if(project?.location_verification){
      const origin=project.location_verification, area=element('div');area.id='video-breakdown-project';
      const link=element('a','返回原视频镜头表');link.href='?project='+encodeURIComponent(origin.project_id);area.append(link);
      const report=button('查看逐镜头核验依据',async()=>{
        const dialog=modal('场地 3D 核验');
        try{
          const base=origin.path.slice(0,origin.path.lastIndexOf('/')+1);
          const job=await api(projectFile(project.id,base+'status.json'));
          if(job.state!=='done'){
            dialog.append(element('p',job.message||({running:'核验中',queued:'排队中',interrupted:'已中断'}[job.state])));return;
          }
          const record=await api(projectFile(project.id,origin.path));
          const labels={located:'已定位',unlocated:'属于此场地但未定位',suspect:'可能不是这里'};
          for(const [key,label] of Object.entries(labels)){
            const shots=record.shots.filter(s=>s.status===key),group=element('details');
            const summary=element('summary',tr(label)+' · '+shots.length);group.append(summary);
            group.open=key!=='located';
            for(const s of shots){
              const details=s.best?tr('共视点 {}').replace('{}',s.best.points):tr(s.count?'没有共视证据':'受帧数上限影响，未抽到此镜头');
              group.append(element('p',tr('镜头')+' '+s.id+' · '+clock(s.start)+'–'+clock(s.end)+' · '+details));
            }
            dialog.append(group);
          }
        }catch(e){dialog.append(element('output',e.message));}
      });area.append(' · ',report);
      document.querySelector('#input-videos > summary')?.after(area);return;
    }
    if (!state.boot?.video_breakdown_enabled || !project?.videos?.length) return;
    const area=element('div');area.id='video-breakdown-project';area.dataset.project=project.id;
    const origin=project.source_segment;
    if (origin) {
      const link=element('a');
      link.href='?project='+encodeURIComponent(origin.project_id);
      const first=origin.shots[0], last=origin.shots.at(-1);
      const consecutive=origin.shots.every((id,i)=>id===first+i);
      const shots=consecutive&&first!==last ? first+'–'+last : origin.shots.join(', ');
      link.textContent=tr('来自原视频')+' · '+origin.ranges.map(([a,b])=>clock(a)+'–'+clock(b)).join(', ')+
        ' · '+tr('镜头')+' '+shots;
      area.append(link);
    }
    area.append(button('视频拆解',async()=>{
      const picker=modal('视频拆解');
      for (const media of project.videos) picker.append(button(media.name,async()=>{
        try {
          picker.close();
          const doc=await inspect(project.id,media);
          await show(project.id,media,doc);
        } catch(e){toast(e.message);}
      }));
    }));
    document.querySelector('#input-videos > summary')?.after(area);
  }
  window.poohVideoBreakdown={inspect,choose,show,settings:configure,projectChanged,
    extract:(pid,media,range)=>post(base(pid,media)+'/segment',range)};
})();
