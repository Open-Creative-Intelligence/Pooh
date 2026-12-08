const assert = require('node:assert/strict'), fs = require('node:fs'), vm = require('node:vm');
const web = __dirname + '/../src/spatial_harness/app/web/';
const source = fs.readFileSync(web + 'app.js', 'utf8');
const nodes = new Map();
function $(id) {
  if (!nodes.has(id)) nodes.set(id, {value:'', textContent:'', options:[], dataset:{}, selectedOptions:[{text:'Account Agent'}],
    replaceChildren(...children) { this.options = children; this.value = children[0]?.value || ''; }, append(child){this.options.push(child);}, focus(){}, close(){this.open=false;}, showModal(){this.open=true;}, removeAttribute(key){delete this[key];}, addEventListener(){}});
  return nodes.get(id);
}
const state = {boot:{execution_enabled:true,providers:[{provider:'deepseek',key_configured:true}]},project:{id:'project-A'}};
const calls = [], store = {};
const models = {minimax:'minimax/MiniMax-test#thinking','deepseek-harness':'["deepseek-account","test-model"]'};
const ctx = {state,$,URL,setTimeout,clearTimeout,renderFeedback(){},toast(){},poll:async()=>{},document:{getElementById:$},
  localStorage:{getItem:k=>store[k],setItem:(k,v)=>store[k]=v},
  Option:class {constructor(name,value){this.textContent=name;this.value=value;this.dataset={};}},
  api:async(path, options)=>{
    calls.push({path,...options});
    const key = path.split('/')[3];
    return {connected:true,execution_ready:true,model:models[key],models:[{id:models[key],name:key}]};
  }};
ctx.window = ctx;
vm.createContext(ctx);
vm.runInContext(source.slice(source.indexOf('function isAccountAgent('),source.indexOf('async function refreshBootstrap()')),ctx);
vm.runInContext(source.slice(source.indexOf('async function runFeedback('),source.indexOf('async function previewJob(')),ctx);
$('account-agent-provider').value = 'minimax';
vm.runInContext(fs.readFileSync(web + 'agent-accounts.js','utf8'),ctx);
(async()=>{
  for (const provider of Object.keys(models)) {
    $('backend').value = provider;
    assert.equal(ctx.modelReady(),false,'API credentials cannot enable the account-backed agent');
    ctx.poohSetCodexStatus({connected:true,execution_ready:true});
    assert.equal($('backend').value,provider,'background Codex status must not override the selected agent');
    $('account-agent-provider').value = provider;
    await ctx.poohAgentAccounts.refresh(provider);
    assert.equal(ctx.modelReady(),true);
    assert.equal($('agent-engine').value,'acp');
    $('account-agent-use').onclick();
    await ctx.runFeedback({id:'feedback-A'});
    const sent = JSON.parse(calls.at(-1).body);
    assert.equal(sent.engine,'acp');
    assert.equal(sent.backend,provider);
    assert.equal(sent.agent_model,models[provider]);
    assert.equal(sent.codex_model,undefined);
    assert.equal(sent.codex_effort,undefined);
  }
  models['deepseek-harness'] = '["deepseek-account","different-model"]';
  await ctx.poohAgentAccounts.refresh('deepseek-harness');
  assert.equal($('account-agent-use').disabled,true,'a removed model must not silently switch to another');
  assert.equal(ctx.poohAgentAccounts.selection().agent_model,'["deepseek-account","test-model"]');
  state.boot.execution_enabled=false;
  assert.equal(ctx.modelReady(),false,'read-only mode must disable all backends');
  assert.equal(calls.some(c=>c.path.includes('/api/codex/')),false);
  assert.equal(calls.filter(c=>c.path.endsWith('/jobs')).length,2,'checking a connection must not generate a scene');
  const html = fs.readFileSync(web+'index.html','utf8');
  assert.match(html, /value="deepseek-harness"/);
  assert.match(html, /value="deepseek">DeepSeek API/);
  console.log('Account Agent UI: readiness, provider isolation, opaque model IDs and explicit generation passed');
})().catch(error=>{console.error(error);process.exitCode=1;});
