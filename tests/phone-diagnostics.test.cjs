const assert=require('node:assert/strict');
require('../src/spatial_harness/app/web/phone-core.js');
const {Diagnostics,rate}=globalThis.PoohDiagnostics;
const d=new Diagnostics('desktop');
for(const delay of [20,12,6,8,10]){
 const a=1000,b=a+200+delay/2,c=b+2;d.clock(a,b,c,a+delay+2);
}
assert.deepEqual(d.best().map(x=>x.rtt),[6,8,10]);
assert.equal(d.latency(1250,1060),10);
for(const age of [5,10,15,20])d.applied(1500+age,1500+age-200+age);
assert.equal(d.local().pose50,10);
assert.equal(d.local().pose95,20);
assert.equal(rate([100,200,300],300),10);
assert.equal(rate([100,200,300],6000),0);
(async()=>{
 const c={convertToBlob:async()=>{throw Error('asynchronous encoder unavailable');},toDataURL:()=> 'data:image/jpeg;base64,/9j/2Q=='};
 const jpeg=await globalThis.PoohPhoneCore.encodePreview(c,.6);
 assert.equal(jpeg.type,'image/jpeg');assert.equal(jpeg.size,4);
 console.log('Phone diagnostics: lowest-RTT clock samples, percentiles, render rate and JPEG fallback passed');
})().catch(e=>{console.error(e);process.exitCode=1;});
