const assert=require('node:assert/strict');
const fs=require('node:fs'),vm=require('node:vm');const context={module:{exports:{}}};vm.createContext(context);vm.runInContext(fs.readFileSync(__dirname+'/../src/spatial_harness/app/web/screen-recorder.js','utf8'),context);const {createRecorder,toMp4}=context.module.exports;
function setup(options={}){
 const states=[],notices=[],files=[];let ended,stops=0,timeoutCleared=0,instance;
 const track={stop(){stops++;},addEventListener(type,fn){ended=fn;}};
 class Recorder{static isTypeSupported(type){return type==='video/webm';}constructor(stream,options){this.mimeType=options.mimeType;this.state='inactive';instance=this;}start(){this.state='recording';}stop(){this.state='inactive';this.ondataavailable({data:new Blob(['recorded bytes'],{type:this.mimeType})});this.onstop();}}
 if(options.mp4)Recorder.isTypeSupported=type=>type==='video/mp4'||type==='video/webm';
 const env={MediaRecorder:Recorder,Blob,getStream:async ()=>{return {getTracks:()=>[track],getVideoTracks:()=>[track]};},setTimeout:()=>1,clearTimeout:()=>timeoutCleared++,onState:s=>states.push(s),onNotice:s=>notices.push(s),onComplete:(blob,extension)=>files.push({blob,extension}),...options};
 return {controller:createRecorder(env),states,notices,files,end:()=>ended(),get stops(){return stops;},get instance(){return instance;},get timeoutCleared(){return timeoutCleared;}};
}
(async()=>{
 let s=setup();await s.controller.start();assert.equal(s.controller.phase,'recording');s.controller.stop();assert.equal(s.controller.phase,'idle');assert.equal(s.files.length,1);assert.equal(s.files[0].extension,'webm');assert.equal(await s.files[0].blob.text(),'recorded bytes');assert.equal(s.stops,1);assert.equal(s.timeoutCleared,1);s.controller.stop();assert.equal(s.files.length,1);
 s=setup();await s.controller.start();s.end();assert.equal(s.files.length,1);assert.equal(s.stops,1);
 s=setup({getStream:async()=>{throw Object.assign(Error('cancel'),{name:'NotAllowedError'});}});await s.controller.start();assert.equal(s.controller.phase,'idle');assert.equal(s.files.length,0);assert.match(s.notices[0],/取消/);
 s=setup();await s.controller.start();s.controller.dispose();assert.equal(s.files.length,0);assert.equal(s.stops,1);
 let resolve;s=setup({getStream:()=>new Promise(r=>resolve=r)});const pending=s.controller.start();s.controller.dispose();let stopped=0;resolve({getTracks:()=>[{stop(){stopped++;}}]});await pending;assert.equal(stopped,1);assert.equal(s.files.length,0);
 s=setup({mp4:true});await s.controller.start();s.controller.stop();assert.equal(s.files[0].extension,'mp4');
 const webm=new Blob(['webm'],{type:'video/webm'}),mp4=new Blob(['ftyp'],{type:'video/mp4'});let requests=0;
 assert.equal(await toMp4(mp4,()=>{throw Error('should not convert native MP4');}),mp4);
 const converted=await toMp4(webm,async(path,options)=>{requests++;assert.equal(path,'/api/export/mp4');assert.equal(options.body,webm);return {ok:true,blob:async()=>mp4};});assert.equal(converted,mp4);assert.equal(requests,1);
 await assert.rejects(()=>toMp4(webm,async()=>({ok:false,json:async()=>({error:'conversion failed'})})),/conversion failed/);
 await assert.rejects(()=>toMp4(webm,async()=>({ok:true,blob:async()=>webm})),/有效 MP4/);
 console.log('Screen recorder: stop/download, browser stop sharing, denied permission, disposal and pending selection cleanup passed');
})().catch(error=>{console.error(error);process.exitCode=1;});

// Saved results remain downloadable without video metadata or recording support.
{
 const elements=new Map();
 function el(){return {style:{},hidden:false,attrs:{},append(){},getContext(){return {};},setAttribute(k,v){this.attrs[k]=v;},getAttribute(k){return this.attrs[k];},removeAttribute(k){delete this.attrs[k];delete this[k];},querySelector(k){if(!elements.has(k))elements.set(k,el());return elements.get(k);}};}
 const browser={document:{getElementById:()=>el(),createElement:el,querySelector:()=>null},state:{project:{id:'case-a',version:1,comparison_video:'work/comparison.mp4'}},AbortController,toast(){}};browser.window=browser;vm.createContext(browser);
 vm.runInContext(fs.readFileSync(__dirname+'/../src/spatial_harness/app/web/screen-recorder.js','utf8'),browser);
 const link=elements.get('.prepared');assert.equal(link.hidden,false);assert.equal(link.getAttribute('aria-disabled'),'false');assert.equal(link.href,'/api/projects/case-a/files/work/comparison.mp4?v=1&download=1');
 browser.spatialVideoDownloads.refresh({id:'case-b',version:2});assert.equal(link.href,undefined);assert.equal(link.getAttribute('aria-disabled'),'true');let blocked=false;link.onclick({preventDefault(){blocked=true;}});assert.ok(blocked);
 browser.spatialVideoDownloads.refresh({id:'case-b',version:2,comparison_video:'work/new.mp4',quality_status:'failed_visual_review'});assert.equal(link.href,'/api/projects/case-b/files/work/new.mp4?v=2&download=1');assert.equal(link.getAttribute('aria-disabled'),'false');
 browser.spatialVideoDownloads.refresh({id:'case-c',version:1,h3_generation:{video:'work/h3-generated.mp4',triple_comparison:'work/h3-source-white-generated.mp4',quality_accepted:false}});
 const generated=elements.get('.generated'),triple=elements.get('.generated-comparison');assert.equal(generated.hidden,false);assert.equal(triple.hidden,false);assert.equal(generated.href,'/api/projects/case-c/files/work/h3-generated.mp4?download=1');assert.equal(triple.download,'Spatial-source-white-generated.mp4');
 const variants={id:'case-c',version:1,h3_generation:{video:'work/h3-generated.mp4'},h3_generation_variants:[{label:'v37 待验收',video:'work/v37.mp4',previous_comparison:'work/ab.mp4',quality_accepted:false}]};
 browser.spatialVideoDownloads.refresh(variants);const version=elements.get('.generation-version');assert.equal(version.hidden,false);assert.equal(version.value,'work/h3-generated.mp4');
 version.value='work/v37.mp4';version.onchange();assert.equal(generated.href,'/api/projects/case-c/files/work/v37.mp4?download=1');assert.equal(elements.get('.generated-ab').href,'/api/projects/case-c/files/work/ab.mp4?download=1');
 version.innerHTML='stable options';browser.spatialVideoDownloads.refresh(variants);assert.equal(version.value,'work/v37.mp4');assert.equal(version.innerHTML,'stable options');
 browser.spatialVideoDownloads.refresh({id:'case-c',version:1,h3_generation:{video:'work/h3-generated.mp4'}});assert.equal(version.value,'work/h3-generated.mp4');assert.equal(version.hidden,true);assert.equal(elements.get('.generated-ab').href,undefined);
 browser.spatialVideoDownloads.refresh({id:'case-d',version:1});assert.equal(generated.hidden,true);assert.equal(generated.href,undefined);assert.equal(triple.hidden,true);assert.equal(triple.href,undefined);
 assert.equal(version.hidden,true);assert.equal(elements.get('.generated-ab').hidden,true);
 console.log('Saved MP4 download: available without recorder/video, project switching, late result and failed-quality candidate supported');
}
