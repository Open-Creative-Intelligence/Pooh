const fs=require('node:fs'),vm=require('node:vm'),path=require('node:path'),assert=require('node:assert/strict');
const ctx={};vm.createContext(ctx);vm.runInContext(fs.readFileSync(path.join(__dirname,'../src/spatial_harness/app/web/evidence-picks.js'),'utf8'),ctx);
const {add}=ctx.SpatialEvidencePicks;
const item={reference_id:'r',bbox:[0,.1,.8,1],target:'Chair',note:'shape'};
const first=add([],item);item.bbox[0]=.5;assert.equal(first[0].bbox[0],0);
let list=[];for(let i=0;i<8;i++)list=add(list,item);
assert.throws(()=>add(list,item));assert.throws(()=>add([],{bbox:[1,0,0,1]}));
console.log('Evidence picks: immutable regions, limits and invalid boxes passed');
