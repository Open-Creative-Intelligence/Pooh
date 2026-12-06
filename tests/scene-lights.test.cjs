const test=require('node:test'),assert=require('node:assert'),fs=require('fs'),path=require('path'),vm=require('vm');
vm.runInThisContext(fs.readFileSync(path.resolve(__dirname,'../src/spatial_harness/app/web/scene-lights.js'),'utf8'));const L=globalThis.PoohLights;
test('Blender values convert as Blender\'s glTF exporter does',()=>{
 assert.equal(L.convert('sun',3),3);assert(Math.abs(L.convert('point',1000)-79.577)<.001);assert.equal(L.convert('point',-5),0);assert.equal(L.convert('sun','x'),0);
});
test('Blender-like light only for a textured scene with its own lights',()=>{
 const v=L.look(true,true,{rgb:[.12,.12,.12],view:'Standard',exposure:0});
 assert.deepEqual(v,{physical:true,shadows:true,tone:'none',exposure:1,ambient:{rgb:[.12,.12,.12],intensity:Math.PI*2.5},own:[1,0,0]});
 assert.equal(L.look(true,true,{view:'AgX',exposure:1}).exposure,2.4);assert.deepEqual(L.look(true,true,null).ambient.rgb,[.05,.05,.05]);assert.equal(L.look(true,true,{rgb:[1,NaN,1]}).ambient.rgb[1],.05);
 for(const [a,b] of [[true,false],[false,true],[false,false]])assert.equal(L.look(a,b,null).physical,false);
});
