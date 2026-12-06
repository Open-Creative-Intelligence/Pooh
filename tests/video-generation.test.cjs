const assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm');
const path=require('node:path');
async function fixture(cancelAfter=0){
 const elements=new Map(),uploads=[];
 const $=id=>{if(!elements.has(id))elements.set(id,{value:'v1',hidden:false,disabled:false,focus(){}});return elements.get(id);};
 class Player extends EventTarget{
  constructor(){super();this.duration=2;this.videoWidth=320;this.videoHeight=240;this.time=0;}
  load(){if(this.src)setImmediate(()=>this.dispatchEvent(new Event('loadeddata')));}
  set currentTime(t){this.time=t;setImmediate(()=>this.dispatchEvent(new Event('seeked')));}
  get currentTime(){return this.time;}
  pause(){} removeAttribute(){this.src='';}
 }
 const state={project:{id:'p1',videos:[{id:'v1',name:'clip.mp4',path:'evidence/video.mp4'}],references:[]}};
 let frameIndex=0;
 const context={SpatialVideoQuality:{measure(){return {sharpness:100,pixels:[Math.floor(frameIndex++/3)*20]};},select(candidates){return {selected:candidates.filter((c,i)=>i%3===0),blurred:0,duplicates:0,fallback:false};}},$,state,AbortController,Error,Number,Math,String,Promise,setTimeout,clearTimeout,
  document:{createElement(type){if(type==='video')return new Player();return {getContext(){return {drawImage(){},getImageData(){return {data:[]};}};},toBlob(cb){cb({type:'image/jpeg'});}}; }},
  autoGenerate(instruction){$('instruction').value=instruction;},assetURL:p=>p,renderReferences(){},toast(){},setHistoryOpen(){},
  async api(url,args){uploads.push({url,headers:args.headers});if(cancelAfter===uploads.length)$('video-cancel').onclick();return {id:'r'+uploads.length,source_video:{id:args.headers['x-video-id'],time_seconds:Number(args.headers['x-video-time'])}};}
 };
 context.window=context;
 vm.createContext(context);
 vm.runInContext(fs.readFileSync(path.join(__dirname,'../src/spatial_harness/app/web/video-generation.js'),'utf8'),context);
 await $('video-sample').onclick();return {$,state,uploads,videoTools:context.poohVideoTools};
}
(async()=>{
 const full=await fixture();assert.equal(full.uploads.length,8);
 assert.deepEqual(full.uploads.map(x=>Number(x.headers['x-video-time'])),Array.from({length:8},(_,i)=>2*(i*3+.5)/24));
 assert.ok(full.uploads.every(x=>x.headers['x-video-id']==='v1'));
 full.$('video-generate').onclick();assert.match(full.$('instruction').value,/静态白模/);
 await full.videoTools.prompt(null,'dynamic');
 for(const required of ['每帧的时间戳','穿模','头和胸口朝向'])assert.ok(full.$('instruction').value.includes(required));
 assert.equal(full.$('video-sample').disabled,false);
 const stopped=await fixture(2);assert.equal(stopped.uploads.length,2);assert.equal(stopped.state.project.references.length,2);
 assert.match(stopped.$('video-status').textContent,/停止/);assert.equal(stopped.$('video-cancel').hidden,true);
 console.log('Video sampling timestamps, reference provenance, cancellation and generation prompt passed');
})().catch(e=>{console.error(e);process.exitCode=1;});
