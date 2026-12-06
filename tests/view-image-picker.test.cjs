const assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm');
const elements=[];
function node(tag){const e={tagName:tag,children:[],style:{},dataset:{},value:'',width:100,height:100,append(...items){this.children.push(...items);if(tag==='select'&&!this.value)this.value=items[0]?.value||'';},replaceChildren(...items){this.children=items;},setAttribute(){},addEventListener(){},showModal(){this.open=true;},remove(){this.removed=true;},getBoundingClientRect:()=>({left:0,top:0,width:100,height:100}),setPointerCapture(){},click(){return this.onclick?.();},pause(){},load(){},removeAttribute(){},get firstChild(){return this.children[0];},getContext:()=>({drawImage(){}}),toDataURL:()=> 'data:image/png;base64,test'};elements.push(e);return e;}
const ctx={window:{},document:{createElement:node,body:node('body')},Option:function(label,value){return {textContent:label,value,dataset:{}};},console,createImageBitmap:async()=>({width:100,height:80,close(){}})};
vm.createContext(ctx);vm.runInContext(fs.readFileSync('src/spatial_harness/app/web/view-image-picker.js','utf8'),ctx);
(async()=>{
 let chosen;const picker=ctx.window.poohViewReferencePicker;
 await picker.open({catalogue:{videos:[{id:'v',path:'evidence/video.mp4',fps:24}],images:[{reference_id:'photo',name:'photo',source_path:'evidence/photo.png'}],generated:[{task_id:'t',result_index:0,name:'generated',source_path:'evidence/result.png',accepted:true}]},file:x=>'/files/'+x,objects:[{id:1,person:true,asset_label:'Person'},{id:2,animal:true,asset_label:'Panda'},{id:3,asset_label:'Lamp'}],onselect:s=>chosen=s});
 const byId=id=>elements.find(e=>e.id===id),tabs=elements.filter(e=>e.dataset.sourceTab);
 assert.equal(tabs.length,4);
 const video=elements.find(e=>e.tagName==='video');video.duration=4;video.currentTime=1;video.readyState=2;video.videoWidth=100;video.videoHeight=80;
 video.onloadedmetadata();elements.find(e=>e.textContent==='下一帧').click();assert.equal(video.currentTime,1+1/24);
 byId('vi-use-frame').click();
 const preview=elements.find(e=>e.onpointerdown);preview.onpointerdown({clientX:80,clientY:90,pointerId:1});preview.onpointermove({clientX:20,clientY:10});preview.onpointerup();
 byId('vi-picker-who').value='2';byId('vi-picker-note').value='Only fur';byId('vi-picker-use').click();
 assert.equal(chosen.source.video_id,'v');assert.equal(chosen.person,'Panda');assert.equal(chosen.purpose,'identity');assert.deepEqual(Array.from(chosen.crop_fraction),[.2,.1,.8,.9]);
 assert.equal(chosen.note,'Only fur');assert.ok(byId('vi-picker').removed);
 tabs[1].click();assert.ok(elements.some(e=>e.src==='/files/evidence/photo.png'));
 tabs[2].click();assert.ok(elements.some(e=>e.textContent==='generated · 已采用'));
 tabs[3].click();assert.equal(byId('vi-picker-upload').accept,'image/*');
 byId('vi-picker-role').value='design-card';byId('vi-picker-role').onchange();assert.equal(byId('vi-picker-who').hidden,false);assert.equal(byId('vi-picker-who').children.length,4);byId('vi-picker-who').value='2';byId('vi-picker-use').click();assert.equal(chosen.purpose,'design-card');assert.equal(chosen.person,'Panda');
 console.log('View reference picker: four sources, exact FPS step, crop, animal role, note and provenance passed');
})().catch(e=>{console.error(e);process.exitCode=1;});
