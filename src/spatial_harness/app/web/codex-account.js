(function () {
 'use strict';
 const panel=document.getElementById('pooh-account-dialog');
 if(!panel)return;
 const get=id=>document.getElementById(id), start=get('codex-login'), cancel=get('codex-cancel'), logout=get('codex-logout'), refresh=get('codex-refresh');
 const use=get('codex-use');
 const status=get('codex-account-status'), loginBox=get('codex-device-login'), link=get('codex-device-link'), code=get('codex-device-code');
 let timer=null, busy=false, view={connected:false,login:null}, epoch=0;
 const request=(path,options)=>window.api(path,options);
 function officialLink(value){try{const u=new URL(value);return u.origin==='https://auth.openai.com'&&u.pathname==='/codex/device'&&!u.search&&!u.hash&&!u.username&&!u.password;}catch{return false;}}
 function clearLogin(){loginBox.hidden=true;link.removeAttribute('href');code.textContent='';}
 function buttons(){start.disabled=busy;cancel.disabled=busy;logout.disabled=busy;refresh.disabled=busy;use.disabled=busy||!view.execution_ready;logout.disabled=busy||!!view.busy;start.hidden=!!view.connected||!!view.login;cancel.hidden=!view.login;logout.hidden=!view.connected;use.hidden=!view.connected;get('account-codex-model-field').hidden=!view.connected;window.poohAccountPanel?.status('codex',{...view,checking:busy});}
 function render(value){
  view=value;window.poohSetCodexStatus?.(value);status.textContent=value.message||'尚未连接 ChatGPT。';clearLogin();
  if(value.login){
   if(!officialLink(value.login.verification_url)||!(/^[A-Za-z0-9-]{4,32}$/).test(value.login.user_code||''))throw Error('登录信息无法验证，请取消后重试。');
   loginBox.hidden=false;link.href=value.login.verification_url;code.textContent=value.login.user_code;
  }
  buttons();
 }
 function schedule(){clearTimeout(timer);if(panel.open&&view.login)timer=setTimeout(()=>run('status'),2500);}
 async function run(action){
  if(busy)return;busy=true;buttons();clearTimeout(timer);const stamp=epoch;
  try{
   let value;
   if(action==='login'){
    const result=await request('/api/codex/connection/login',{method:'POST'});
    value={connected:false,login:result.login,message:'请在官方页面输入下方验证码并完成授权。'};
   }else if(action==='cancel')value=await request('/api/codex/connection/cancel',{method:'POST'});
   else if(action==='logout')value=await request('/api/codex/connection',{method:'DELETE'});
   else value=await request('/api/codex/connection');
   if(stamp===epoch&&panel.open)render(value);
  }catch(error){
   if(stamp===epoch&&panel.open){status.textContent=error.message||'连接失败，请重试。';clearLogin();view={connected:false,login:null};window.poohSetCodexStatus?.(view);}
  }finally{busy=false;buttons();if(stamp===epoch)schedule();else if(panel.open)run('status');}
 }
 get('open-pooh-account').onclick=()=>{if(window.poohAccountPanel)return window.poohAccountPanel.open();if(!panel.open)panel.showModal();run('status');window.poohAgentAccounts?.refresh(get('account-agent-provider').value);};
 get('close-pooh-account').onclick=()=>panel.close();
 panel.addEventListener('close',()=>{epoch++;clearTimeout(timer);clearLogin();});
 use.onclick=()=>{if(!view.execution_ready)return;window.poohUseCodex?.();panel.close();};
 start.onclick=()=>run('login');cancel.onclick=()=>run('cancel');logout.onclick=()=>run('logout');refresh.onclick=()=>run('status');
 // No tokens, device codes or account payloads are written to browser storage.
 window.poohCodexAccount={refresh(){return run('status');},open(){if(window.poohAccountPanel)return window.poohAccountPanel.open('codex');get('open-pooh-account').onclick();}};
})();
