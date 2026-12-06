const assert=require('assert'),fs=require('fs'),path=require('path'),vm=require('vm'),test=require('node:test'),os=require('os'),{execFileSync}=require('child_process');
const web=path.resolve(__dirname,'../src/spatial_harness/app/web');for(const f of ['previs-stage-core.js','previs-export-core.js'])vm.runInThisContext(fs.readFileSync(path.join(web,f),'utf8'));
const X=globalThis.PoohPrevisExport,S=globalThis.PoohPrevisStage;
test('frames: 30 s is exact, shots cover the film without gaps',()=>{
 for(const fps of [24,25,30])assert.equal(X.frameCount(30,fps),30*fps);assert.equal(X.frameCount(.01,24),1);
 for(const fps of [24,25,30])for(const end of [5,7.3,30]){const r=X.ranges([{t:0},{t:1.5},{t:4.1}],end,fps);assert.equal(r[0][0],0);let at=0;for(const [a,n] of r){assert.equal(a,at);assert(n>0);at+=n;}assert.equal(at,X.frameCount(end,fps));}
 assert.deepEqual(X.ranges([],2,24),[[0,48]]);assert.deepEqual(X.ranges([{t:0},{t:9}],2,24),[[0,48]]);
});
test('timecode',()=>{assert.equal(X.timecode(0,24),'00:00:00:00');assert.equal(X.timecode(24*61+5,24),'00:01:01:05');});
test('frame batch layout',()=>assert.deepEqual([...X.batch([new Uint8Array([9,8]),new Uint8Array([7])])],[0,0,0,2,9,8,0,0,0,1,7]));
test('zip opens in a normal unzip and keeps content and names',()=>{
 assert.equal(X.crc32(new TextEncoder().encode('123456789')),0xcbf43926);
 const file=path.join(fs.mkdtempSync(path.join(os.tmpdir(),'pooh-zip-')),'a.zip');fs.writeFileSync(file,Buffer.concat(X.zip([{name:'a/中文.txt',data:new TextEncoder().encode('你好')},{name:'b.bin',data:new Uint8Array(5000).fill(7)}]).map(Buffer.from)));
 const out=execFileSync('python3',['-c','import zipfile,sys;z=zipfile.ZipFile(sys.argv[1]);print(z.testzip(),z.namelist(),z.read("a/中文.txt").decode(),len(z.read("b.bin")))',file],{env:{...process.env,PYTHONIOENCODING:'utf8',PYTHONUTF8:'1'}}).toString().trim();
 assert.equal(out,"None ['a/中文.txt', 'b.bin'] 你好 5000");
});
test('shot text states the play: camera, size and actions',()=>{
 const key=(t,x,act='stand')=>({t,position:[x,0,0],act,hands:null,look:null,yaw:null}),ck=(t,x)=>({id:'k'+t,name:'',t,position:[x,1,4],target:[0,1,0],focal:35,ease:'smooth',roll:0});
 const doc={...S.empty(),actors:[{id:'a',name:'甲',color:'#5fb7e8',height:1.7,body:'man',keys:[key(0,0),key(4,5),key(6,5,'sit')]}],cameras:[{id:'x',name:'一',keys:[ck(0,0),ck(5,2)],follow:null},{id:'y',name:'二',keys:[],follow:{...S.newFollow('follow','a'),size:'close'}}],cuts:[{t:0,camera:'x'},{t:4,camera:'y'}]};S.validate(doc);
 const r=X.ranges(doc.cuts,8,24),one=X.describe(S,doc,r[0],1,24),two=X.describe(S,doc,r[1],2,24);
 assert(/35 mm/.test(one)&&/机位移动/.test(one)&&/甲：走/.test(one),one);assert(/近景，跟着甲/.test(two)&&/坐着/.test(two),two);assert(!/[㐀-鿿]/.test(X.describe(S,doc,r[1],2,24,'en').replace(/甲|二/g,'')));
 assert(/固定机位/.test(X.describe(S,{...doc,cameras:[{...doc.cameras[0],keys:[ck(0,0)]},doc.cameras[1]]},r[0],1,24)));
});

test('cuts inside a camera taken from an edited video are found; a fast move is not a cut',()=>{
 const X=globalThis.PoohPrevisExport,q=[0,0,0,1],jump=i=>({position:[i<50?i*.05:9,1,0],quaternion:i<80?q:[0,Math.sin(.4),0,Math.cos(.4)]});
 assert.deepEqual(X.hardCuts([0,20],120,jump),[0,20,50,80]);assert.deepEqual(X.hardCuts([0],120,i=>({position:[i*.2,0,0],quaternion:[0,Math.sin(i*.03),0,Math.cos(i*.03)]})),[0]);assert.deepEqual(X.hardCuts([0,51],120,jump),[0,51,80]);
});
