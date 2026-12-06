// Up-direction estimate and PLY rotation (scan-upright.js), without a page.
const test=require('node:test'),assert=require('node:assert/strict'),fs=require('fs'),path=require('path'),vm=require('vm');
const ctx={TextDecoder,TextEncoder,DataView,Uint8Array,Uint32Array,Float32Array,Float64Array,ArrayBuffer};vm.createContext(ctx);
vm.runInContext(fs.readFileSync(path.join(__dirname,'..','src/spatial_harness/app/web/scan-upright.js'),'utf8'),ctx);
const U=ctx.poohUpright,n=v=>{const l=Math.hypot(...v);return v.map(x=>x/l);};
// A box-shaped table (top and four sides, no bottom), turned so that `up` is its real up.
function table(up){
 const R=U.rotation(up),V=[],F=[],g=14;
 const quad=(o,a,b)=>{const s=V.length;for(let i=0;i<=g;i++)for(let j=0;j<=g;j++)V.push([0,1,2].map(k=>o[k]+a[k]*i/g+b[k]*j/g));
  for(let i=0;i<g;i++)for(let j=0;j<g;j++){const q=s+i*(g+1)+j;F.push([q,q+g+1,q+g+2],[q,q+g+2,q+1]);}};
 quad([0,1,0],[0,0,2],[2,0,0]);quad([0,0,0],[2,0,0],[0,1,0].map(x=>x));quad([0,0,2],[2,0,0],[0,1,0]);quad([0,0,0],[0,0,2],[0,1,0]);quad([2,0,0],[0,0,2],[0,1,0]);
 return {V:V.map(v=>[0,1,2].map(c=>R[c]*v[0]+R[3+c]*v[1]+R[6+c]*v[2])),F};
}
function ply({V,F}){
 const h=Buffer.from(`ply\nformat binary_little_endian 1.0\nelement vertex ${V.length}\nproperty float x\nproperty float y\nproperty float z\nproperty uchar red\nelement face ${F.length}\nproperty list uchar int vertex_indices\nend_header\n`);
 const b=Buffer.alloc(V.length*13+F.length*13);let o=0;for(const v of V){v.forEach(x=>{b.writeFloatLE(x,o);o+=4;});b[o++]=77;}for(const f of F){b[o++]=3;f.forEach(x=>{b.writeInt32LE(x,o);o+=4;});}
 const all=Buffer.concat([h,b]);return all.buffer.slice(all.byteOffset,all.byteOffset+all.length);
}
test('the up direction of a table is found',()=>{
 const up=n([.1,-.7,-.65]),{P,F}=U.read(ply(table(up))),e=U.estimate(P,F);
 const best=e.map(c=>c.u[0]*up[0]+c.u[1]*up[1]+c.u[2]*up[2]);assert.ok(best.slice(0,3).some(d=>Math.abs(d)>.999),best.join());
});
test('rotation is proper and turns up onto Y',()=>{
 for(const up of [[0,1,0],[0,0,-1],[1,0,0],n([.2,-.7,.4])]){const R=U.rotation(up);
  const y=[0,1,2].map(r=>R[r*3]*up[0]+R[r*3+1]*up[1]+R[r*3+2]*up[2]);assert.ok(Math.abs(y[1]-1)<1e-6&&Math.hypot(y[0],y[2])<1e-6);
  const det=R[0]*(R[4]*R[8]-R[5]*R[7])-R[1]*(R[3]*R[8]-R[5]*R[6])+R[2]*(R[3]*R[7]-R[4]*R[6]);assert.ok(Math.abs(det-1)<1e-6);}
});
test('apply stands the scan on the ground and keeps size, faces and colours',()=>{
 const up=n([.1,-.7,-.65]),src=ply(table(up)),out=U.apply(src,U.rotation(up)),a=U.read(src),b=U.read(out),y=[...b.P].filter((_,i)=>i%3===1);
 assert.ok(Math.abs(Math.min(...y))<1e-5&&Math.abs(Math.max(...y)-1)<1e-4);assert.deepEqual([...b.F],[...a.F]);
 const l=U.layout(out);assert.ok(l.header.includes('comment pooh_upright'));assert.equal(new Uint8Array(out)[l.start+12],77);
});
test('splats and ASCII files are left alone',()=>{
 const head=(f,p)=>{const b=Buffer.from(`ply\nformat ${f} 1.0\nelement vertex 1\nproperty float x\nproperty float y\nproperty float z\n${p}end_header\n`+'\0'.repeat(64));return b.buffer.slice(b.byteOffset,b.byteOffset+b.length);};
 assert.equal(U.layout(head('ascii','')),null);assert.equal(U.layout(head('binary_little_endian','property float rot_0\n')),null);assert.ok(U.layout(head('binary_little_endian','')));
});
