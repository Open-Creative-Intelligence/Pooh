const assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm');
const nodes=new Map(),calls=[],timers=new Map();let timerId=0,reply={connected:false,message:'尚未连接'},fail=false;
function node(id){if(!nodes.has(id))nodes.set(id,{hidden:false,disabled:false,textContent:'',open:false,events:{},
 addEventListener(k,fn){this.events[k]=fn;},removeAttribute(k){delete this[k];},showModal(){this.open=true;},
 close(){this.open=false;this.events.close?.();}});return nodes.get(id);}
const context={URL,document:{getElementById:node},setTimeout(fn){timers.set(++timerId,fn);return timerId;},
 clearTimeout(id){timers.delete(id);},api:async(path,options)=>{calls.push({path,options});if(fail)throw Error('连接不可用');return reply;}};
context.window=context;
vm.runInNewContext(fs.readFileSync(__dirname+'/../src/spatial_harness/app/web/codex-account.js','utf8'),context);
const flush=()=>new Promise(resolve=>setImmediate(resolve));
(async()=>{
 assert.equal(calls.length,0,'loading page must not launch Codex');
 context.poohCodexAccount.open();await flush();
 assert.equal(node('codex-login').hidden,false);assert.equal(node('codex-logout').hidden,true);
 reply={login:{verification_url:'https://auth.openai.com/codex/device',user_code:'ABCD-1234'}};
 await node('codex-login').onclick();
 assert.equal(node('codex-device-link').href,reply.login.verification_url);
 assert.equal(node('codex-device-code').textContent,'ABCD-1234');assert.equal(timers.size,1);
 assert.equal(node('codex-login').hidden,true);assert.equal(node('codex-cancel').hidden,false);
 reply={connected:true,message:'ChatGPT 已连接',execution_ready:true};
 await node('codex-refresh').onclick();
 assert.equal(node('codex-logout').hidden,false);assert.equal(node('codex-device-login').hidden,true);
 assert.equal(node('codex-device-code').textContent,'');assert.equal(timers.size,0);assert.equal(node('codex-use').disabled,false);
 reply={connected:false};await node('codex-logout').onclick();assert.equal(calls.at(-1).options.method,'DELETE');
 reply={login:{verification_url:'https://auth.openai.com.evil.test/codex/device',user_code:'ABCD-1234'}};
 await node('codex-login').onclick();assert.equal(node('codex-device-link').href,undefined);assert.equal(timers.size,0);
 fail=true;await node('codex-refresh').onclick();assert.equal(node('codex-account-status').textContent,'连接不可用');
 fail=false;reply={login:{verification_url:'https://auth.openai.com/codex/device',user_code:'ABCD-1234'}};
 await node('codex-login').onclick();node('close-pooh-account').onclick();
 assert.equal(timers.size,0);assert.equal(node('codex-device-code').textContent,'');
 // Late replies may not restore a code into a closed dialog.
 reply={connected:false};context.poohCodexAccount.open();await flush();
 let resolve;context.api=()=>new Promise(r=>resolve=r);
 const pending=node('codex-login').onclick();assert.equal(node('codex-login').disabled,true);
 node('close-pooh-account').onclick();resolve({login:{verification_url:'https://auth.openai.com/codex/device',user_code:'ABCD-1234'}});await pending;
 assert.equal(node('codex-device-code').textContent,'');assert.equal(timers.size,0);
 console.log('Codex account UI: pending, connected, logout, unsafe links, errors, polling and late replies passed');
})().catch(error=>{console.error(error);process.exitCode=1;});
