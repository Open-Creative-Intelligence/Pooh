/* The 3D priors setup in More tools is shown only on machines with an NVIDIA GPU. The checklist shows what is
   installed and guides the user through runtime setup and the gated SAM 3 and VGGT-Ω downloads. */
'use strict';
(()=>{
 const menu=$('flow-more-menu');if(!menu||window.poohGpuSetup)return;
 const sep=document.createElement('hr');sep.className='menu-sep';sep.hidden=true;
 const item=document.createElement('button');item.type='button';item.setAttribute('role','menuitem');item.id='gpu-prior-item';item.hidden=true;
 menu.append(sep,item);
 const dialog=document.createElement('dialog');dialog.id='gpu-setup-dialog';dialog.setAttribute('aria-labelledby','gpu-setup-title');
 document.body.append(dialog);
 let status=null,timer=0,tokenValue='',consented=false;  // kept across re-renders while polling
 const ok='<svg viewBox="0 0 16 16" width="14" height="14" aria-hidden="true"><path d="m3.5 8.5 3 3 6-7" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"/></svg>';

 async function refresh(){
  clearTimeout(timer);
  try{status=await api('/api/gpu');}catch{status=null;}
  const gpu=!!status?.hardware?.length,ready=status?.state==='ready';
  item.hidden=sep.hidden=!gpu&&!ready;
  item.textContent=ready?'3D 先验 · 已开启':'3D 先验 · 可开启';
  if(dialog.open)render();
  const busy=Object.values(status?.setup||{}).some(c=>c.state==='installing');
  if(busy||status?.state==='checking')timer=setTimeout(refresh,1500);
  return status;
 }
 function row(title,detail,state,actions){
  const r=document.createElement('div');r.className='gs-row '+(state||'missing');
  const mark=document.createElement('span');mark.className='gs-mark';
  mark.innerHTML=state==='ready'?ok:state==='installing'?'<span class="spin"></span>':'';
  const text=document.createElement('div');text.className='gs-text';
  text.append(el('strong','',title));if(detail)text.append(el('small','',detail));
  r.append(mark,text);if(actions)r.append(actions);return r;
 }
 function act(label,fn,primary){const b=button(label,async()=>{b.disabled=true;try{await fn();}catch(e){toast(e.message);}finally{b.disabled=false;}},primary?'':'ghost');b.type='button';return b;}
 async function install(component,extra={}){
  await api('/api/gpu/setup',{method:'POST',body:JSON.stringify({component,...extra})});
  await refresh();
 }
 function link(text,href){const a=document.createElement('a');a.href=href;a.target='_blank';a.rel='noopener noreferrer';a.textContent=text+' ↗';return a;}
 function render(){
  const s=status||{},setup=s.setup||{},links=s.links||{},caps=s.capabilities||{};
  const c=k=>setup[k]||{state:'missing'},msg=k=>c(k).message||'';
  dialog.replaceChildren();
  const head=document.createElement('header');
  head.append(el('h2','','3D 先验'),act('关闭',()=>dialog.close()));head.querySelector('h2').id='gpu-setup-title';
  const intro=el('p','gs-intro','导入图片或视频时，GPU 分析可提供相机、点云、深度和物体分割，供 Codex 建模参考。');
  dialog.append(head,intro);
  if(s.custom_config){dialog.append(row('正在使用自定义配置',s.reason||'',s.state==='ready'?'ready':'missing'));return;}
  const list=document.createElement('div');list.className='gs-list';
  const gpu=(s.hardware||[])[0];
  list.append(row('NVIDIA 显卡',gpu?`${gpu.name}${gpu.memory_gb?` · ${gpu.memory_gb} GB`:''}`:'未检测到',gpu?'ready':'missing'));
  const env=c('env');
  list.append(row('运行环境','PyTorch 和 SAM 3 代码，装在工作台自己的目录里'+(msg('env')?` · ${msg('env')}`:''),env.state,
   env.state==='ready'||env.state==='installing'?null:act(env.state==='failed'?'重试':'一键安装',()=>install('env'),true)));
  // Gated models: the user requests access with their own Hugging Face account, then pastes a token.
  const gated=document.createElement('div');gated.className='gs-gated';
  const token=document.createElement('input');token.type='password';token.id='gpu-hf-token';token.placeholder='Hugging Face 访问令牌（hf_…）';token.autocomplete='off';token.spellcheck=false;token.value=tokenValue;token.oninput=()=>{tokenValue=token.value;};
  const tokenRow=document.createElement('div');tokenRow.className='gs-token';tokenRow.append(token,link('获取令牌',links.tokens||'https://huggingface.co/settings/tokens'));
  gated.append(el('div','gs-label','需要授权的模型'),tokenRow,el('small','gs-note','令牌只用于这次下载，不会保存。'));
  const need=()=>{if(!token.value.trim())throw Error('请先填入 Hugging Face 访问令牌');return token.value.trim();};
  const sam=c('sam3'),samDetail=document.createElement('span');
  samDetail.append('物体分割与跟踪 · 先在 ',link('Hugging Face 申请访问',links.sam3||'#'),msg('sam3')?` · ${msg('sam3')}`:'');
  const samRow=row('SAM 3','',sam.state,sam.state==='ready'||sam.state==='installing'||env.state!=='ready'?null:act(sam.state==='failed'?'重试':'下载',()=>install('sam3',{token:need()}),true));
  samRow.querySelector('.gs-text').append(samDetail);
  const vg=c('vggt'),vgDetail=document.createElement('span');
  vgDetail.append('估计相机、深度和点云 · 先在 ',link('Hugging Face 申请访问',links.vggt||'#'),msg('vggt')?` · ${msg('vggt')}`:'');
  const consent=document.createElement('label');consent.className='gs-consent';
  const box=document.createElement('input');box.type='checkbox';box.checked=consented;box.onchange=()=>{consented=box.checked;};
  consent.append(box,' 我确认只用于非商业研究，符合 ',link('VGGT-Ω 许可',links.vggt_license||'#'));
  const vgRow=row('VGGT-Ω','',vg.state,vg.state==='ready'||vg.state==='installing'||env.state!=='ready'?null:act(vg.state==='failed'?'重试':'下载',()=>{
   if(!box.checked)throw Error('请先确认 VGGT-Ω 的许可适用于你的用途');return install('vggt',{token:need(),confirm:true});},true));
  vgRow.querySelector('.gs-text').append(vgDetail);if(vg.state!=='ready')vgRow.querySelector('.gs-text').append(consent);
  gated.append(samRow,vgRow);
  list.append(gated);
  dialog.append(list);
  const on=[caps.image&&'单张图片',caps.multiview&&'多张图片',caps.video&&'视频'].filter(Boolean);
  dialog.append(el('p','gs-summary',on.length?`已开启：${on.join('、')}。可在导入窗口选择。`:'准备好 SAM 3 和可用的几何模型后，可在导入窗口选择 GPU 分析。'));
 }
 dialog.addEventListener('close',()=>{tokenValue='';consented=false;});
 item.onclick=async()=>{menu.hidden=true;await refresh();render();dialog.showModal();};
 dialog.addEventListener('click',e=>{if(e.target===dialog)dialog.close();});
 window.poohGpuSetup={refresh,open:()=>item.onclick()};
 (async()=>{for(let i=0;!state.token&&i<50;i++)await new Promise(r=>setTimeout(r,100));refresh();})();
})();
