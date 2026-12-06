const assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm');
const nodes=new Map();
function element(){return {open:false,options:[],value:'',events:{},loads:0,pauses:0,
 setAttribute(){},removeAttribute(k){delete this[k];},append(v){this.options.push(v);},replaceChildren(){this.options=[];},
 addEventListener(k,fn){this.events[k]=fn;},pause(){this.pauses++;},load(){this.loads++;},focus(){},
 showModal(){this.open=true;},close(){this.open=false;this.events.close?.();},
 querySelector(k){if(!nodes.has(k))nodes.set(k,element());return nodes.get(k);}};}
let dialog,scenePauses=0;
const browser={document:{body:{append(v){dialog=v;}},createElement:element,querySelector(){return dialog?.open?dialog:null;}},spatialSceneAnimation:{pause(){scenePauses++;}}};browser.window=browser;
vm.runInNewContext(fs.readFileSync(__dirname+'/../src/spatial_harness/app/web/generated-results.js','utf8'),browser);
const api=browser.spatialGeneratedResults,player=nodes.get('.generated-player'),version=nodes.get('.generated-version'),view=nodes.get('.generated-view');
view.options=['video','triple_comparison','previous_comparison'].map(value=>({value}));view.value='video';
const project={id:'a',title:'Test',h3_generation:{video:'work/old.mp4'},h3_generation_variants:[{label:'New candidate',video:'work/new.mp4',triple_comparison:'work/three.mp4',previous_comparison:'work/ab.mp4',quality_accepted:false}]};
api.refresh(project);assert.equal(dialog.open,true,'ready projects default to generated video');assert.equal(scenePauses,1);
assert.equal(player.src,'/api/projects/a/files/work/new.mp4');assert.equal(version.value,'work/new.mp4');
assert.equal(nodes.get('.generated-download').href,player.src+'?download=1');
let loads=player.loads;api.refresh(JSON.parse(JSON.stringify(project)));assert.equal(player.loads,loads,'polling must not restart playback');
view.value='previous_comparison';view.onchange();assert.equal(player.src,'/api/projects/a/files/work/ab.mp4');assert.match(nodes.get('.generated-caption').textContent,/旧结果、新结果/);
version.value='work/old.mp4';version.onchange();assert.equal(view.value,'video');assert.equal(player.src,'/api/projects/a/files/work/old.mp4');assert.equal(view.options[2].disabled,true);
nodes.get('.generated-close').onclick();assert.equal(dialog.open,false);assert.equal(player.src,undefined);api.refresh(project);assert.equal(dialog.open,false,'poll must respect returning to white model');
api.open();assert.equal(player.src,'/api/projects/a/files/work/old.mp4');
api.refresh({id:'b'});assert.equal(dialog.open,false);assert.equal(player.src,undefined);api.open();assert.equal(dialog.open,false);
api.refresh(project);api.open();dialog.close();assert.equal(player.src,undefined,'Escape/native close must release video');
api.open();api.refresh({id:'a'});assert.equal(dialog.open,false);assert.equal(player.src,undefined,'removed result must not leave stale playback');
api.refresh({id:'pending'});assert.equal(dialog.open,false);
api.refresh({id:'pending',h3_generation:{video:'work/ready.mp4'}});assert.equal(dialog.open,true,'first arriving result opens once');
dialog.close();api.refresh({id:'pending',h3_generation:{video:'work/ready.mp4'}});assert.equal(dialog.open,false);
nodes.get('.generated-default').checked=false;nodes.get('.generated-default').onchange();api.refresh(project);assert.equal(dialog.open,false,'opt-out keeps white comparison');api.open();assert.equal(dialog.open,true,'manual video view remains available');
console.log('Generated video viewer: candidate playback, comparisons, polling, close, missing results and project isolation passed');

// Studio opens the editable space even when an older preference requested videos.
const studio={document:{body:{classList:{contains:n=>n==='studio'},append(v){this.dialog=v;}},createElement:element,querySelector(){return null;}},localStorage:{getItem(){return 'true';}},spatialSceneAnimation:{pause(){throw Error('Studio must not autoplay generated results');}}};studio.window=studio;
vm.runInNewContext(fs.readFileSync(__dirname+'/../src/spatial_harness/app/web/generated-results.js','utf8'),studio);
studio.spatialGeneratedResults.refresh(project);assert.equal(studio.document.body.dialog.open,false);
console.log('Studio: existing generated results do not replace editable 3D on entry');
