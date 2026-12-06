const assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm');
const source=fs.readFileSync(__dirname+'/../src/spatial_harness/app/web/codex-models.js','utf8');
function setup(saved=''){
 const nodes=new Map(),storage=new Map([['pooh-codex-model',saved]]),pending=[];
 const node=()=>({children:[],value:'',replaceChildren(){this.children=[];},append(x){this.children.push(x);}});
 const get=id=>{if(!nodes.has(id))nodes.set(id,node());return nodes.get(id);};
 const context={document:{getElementById:get,createElement:node},localStorage:{getItem:k=>storage.get(k),setItem:(k,v)=>storage.set(k,v)},api:()=>new Promise((resolve,reject)=>pending.push({resolve,reject})),poohRefreshProviderUI(){}};
 context.window=context;vm.createContext(context);vm.runInContext(source,context);
 return {get,storage,pending,picker:context.poohCodexModels};
}
const catalog={models:[{model:'model-A',display_name:'Model A',supports_images:true,is_default:true,reasoning_efforts:['low','medium']},{model:'model-B',display_name:'Model B',supports_images:true},{model:'text-only',display_name:'Text only',supports_images:false}]};
const tick=()=>new Promise(r=>setImmediate(r));
(async()=>{
 const s=setup('model-B');s.picker.status({connected:true},true);
 assert.equal(s.pending.length,1);assert.throws(()=>s.picker.selection(),/刷新/);
 s.pending[0].resolve(catalog);await tick();
 assert.equal(s.get('codex-model').value,'model-B');assert.equal(s.picker.label(),'Model B');
 assert.equal(s.picker.selection().codex_model,'model-B');
 assert.equal(s.get('codex-model').children.find(x=>x.value==='text-only').disabled,true);
 s.get('codex-model').value='model-A';s.get('codex-model').onchange();
 s.get('codex-effort').value='medium';s.get('codex-effort').onchange();
 assert.equal(s.picker.selection().codex_effort,'medium');
 s.get('codex-model').value='model-B';s.get('codex-model').onchange();assert.throws(()=>s.picker.selection(),/推理强度/);
 s.get('codex-model').value='model-A';s.get('codex-model').onchange();
 s.get('codex-effort').value='';s.get('codex-effort').onchange();
 assert.equal(s.storage.get('pooh-codex-model'),'model-A');assert.equal(s.pending.length,1,'choosing never generates or fetches');
 s.picker.status({connected:true,busy:true},true);assert.equal(s.get('codex-model-refresh').disabled,true);
 s.picker.status({connected:false},true);assert.throws(()=>s.picker.selection());
 s.picker.status({connected:true},true);s.pending[1].resolve({models:[]});await tick();
 assert.equal(s.get('codex-model').value,'model-A','unavailable choice must not silently fall back');assert.throws(()=>s.picker.selection());
 s.get('codex-model').value='';s.get('codex-model').onchange();assert.equal(JSON.stringify(s.picker.selection()),'{}');
 s.picker.status({connected:true},false);assert.equal(s.get('codex-model-settings').hidden,true);
 const late=setup();late.picker.status({connected:true},true);late.picker.status({connected:false},true);
 late.pending[0].resolve(catalog);await tick();assert.equal(late.get('codex-model').children.length,1,'late account response ignored');
 console.log('Codex picker: account catalog, preference restore, unavailable choices, no implicit runs and stale response isolation passed');
})().catch(e=>{console.error(e);process.exitCode=1;});
