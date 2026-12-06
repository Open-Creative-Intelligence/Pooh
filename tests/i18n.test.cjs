// Language switch: the English dictionary lookup (i18n.js), loaded without a browser.
const test=require('node:test'),assert=require('node:assert/strict'),fs=require('fs'),path=require('path'),vm=require('vm');
const web=path.join(__dirname,'..','src','spatial_harness','app','web');
function load(lang){
 const store={'pooh-lang':lang};
 const el=()=>({dataset:{},style:{},setAttribute(){},classList:{add(){},remove(){}},append(){}});
 const ctx={window:{dispatchEvent(){}},localStorage:{getItem:k=>store[k]??null,setItem:(k,v)=>{store[k]=v;}},
  document:{title:'',documentElement:{lang:''},addEventListener(){},createElement:el,querySelector:()=>null,body:null,createTreeWalker:()=>({nextNode:()=>null})},
  MutationObserver:class{observe(){}disconnect(){}},NodeFilter:{},WeakRef,setInterval(){},CustomEvent:class{}};
 vm.createContext(ctx);
 vm.runInContext(fs.readFileSync(path.join(web,'i18n-en.js'),'utf8'),ctx);
 vm.runInContext(fs.readFileSync(path.join(web,'i18n.js'),'utf8'),ctx);
 return ctx.window.poohI18n;
}
test('Chinese is the default and leaves text alone',()=>{const i=load(null);assert.equal(i.lang,'zh');assert.equal(i.t('环绕'),'环绕');});
test('exact entries, patterns and split text translate',()=>{
 const i=load('en');
 assert.equal(i.t('环绕'),'Orbit');
 assert.equal(i.t(' 原图对照 '),' Source compare ');
 assert.equal(i.t('机位 2.3 秒'),'Key 2.3 s');
 assert.equal(i.t('3D 选区 · 1 个对象'),'3D selection · 1 object');
 assert.equal(i.t('布置 · 移动、旋转、缩放场景里的物体'),'Layout · move, rotate and scale objects in the scene');
});
test('director stage labels translate',()=>{
 const i=load('en');
 for(const [zh,en] of [['片段库','Clip library'],['搜索片段','Search clips'],['人物第一视角 · 纯白模','Character POV · white model only'],['原片机位 · 纯白模','Source camera · white model only'],
  ['整段 MP4','Full MP4'],['导演台体检 · 37 项异常','Director stage check · 37 issues'],['预览第一视角机位','Preview POV camera'],['镜头 3：只有 0.4 s，看不清','Shot 3: only 0.4 s, too short to read']])
  assert.equal(i.t(zh),en);
 assert.match(i.t('一键下载白模（4）'),/^Download all white-model clips \(4\)\s*$/);
});
test('text that cannot be fully translated is kept as written',()=>{
 const i=load('en');
 assert.equal(i.t('校门口对话 · 动作防抖 v5'),'校门口对话 · 动作防抖 v5');
 assert.equal(i.t('Already English'),'Already English');
});
test('every dictionary entry has English without Chinese characters',()=>{
 const ctx={window:{}};vm.createContext(ctx);vm.runInContext(fs.readFileSync(path.join(web,'i18n-en.js'),'utf8'),ctx);
 const bad=Object.entries(ctx.window.POOH_EN).filter(([,en])=>/[㐀-鿿]/.test(en));
 assert.deepEqual(bad,[]);
});
