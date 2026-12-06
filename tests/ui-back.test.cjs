const test=require('node:test'),assert=require('node:assert'),fs=require('fs'),path=require('path'),vm=require('vm');
vm.runInThisContext(fs.readFileSync(path.resolve(__dirname,'../src/spatial_harness/app/web/ui-back.js'),'utf8'));const B=globalThis.PoohBack;
test('new layers go on top, closed ones drop out',()=>{
 assert.deepEqual(B.stack([],['director']),['director']);
 assert.deepEqual(B.stack(['look'],['director','look']),['look','director']);
 assert.deepEqual(B.stack(['director','look'],['look']),['look']);
 assert.deepEqual(B.stack(['a','b'],[]),[]);
});
test('history depth follows the stack',()=>{
 assert.deepEqual(B.history(0,2),{push:2});assert.deepEqual(B.history(3,1),{back:2});assert.deepEqual(B.history(1,1),{});
});
