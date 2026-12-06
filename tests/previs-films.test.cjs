const assert=require('assert'),fs=require('fs'),path=require('path'),vm=require('vm'),test=require('node:test');
vm.runInThisContext(fs.readFileSync(path.resolve(__dirname,'../src/spatial_harness/app/web/previs-films-core.js'),'utf8'));const F=globalThis.PoohFilms;
const cams=[{id:'a',name:'A'},{id:'b',name:'B'}],job=(id,o={})=>({id,name:id,status:'done',film:'x/'+id+'/film.mp4',created_at:1,...o});
test('only finished films with a file are listed, this shot first, newest first, comparisons last',()=>{
 const l=F.list([job('1',{camera:'a',created_at:1}),job('2',{camera:'a',created_at:5}),job('3',{camera:'b',created_at:9}),job('4',{compare:true,camera:'a',created_at:20}),job('5',{status:'running'}),job('6',{film:null}),job('7',{camera:'gone',created_at:3})],cams,'a',[]);
 assert.deepEqual(l.mine.map(c=>c.id),['2','1','4']);assert.deepEqual(l.others.map(c=>c.id),['3','7']);assert.equal(l.others[1].cameraName,'');
 assert.deepEqual(F.list([job('1'),job('2')],cams,null,['1']).others.map(c=>c.id),['2']);
});
test('a card says only what the record says',()=>{assert.deepEqual(F.card(job('1'),cams).facts,[]);assert.deepEqual(F.card(job('1',{steps:4,seconds:300,note:' 场景换森林 '}),cams).facts,['4 步','5 分钟']);assert.equal(F.card(job('1',{note:7}),cams).note,'');assert.equal(F.card(job('1',{steps:'4'}),cams).facts.length,0);});
test('at most four are compared',()=>{let c=[];for(const i of '12345')c=F.choose(c,i);assert.deepEqual(c,['2','3','4','5']);assert.deepEqual(F.choose(c,'3'),['2','4','5']);assert(F.drift(1,1.1)&&!F.drift(1,1.05));});
