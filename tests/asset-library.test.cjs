const assert=require('node:assert/strict');
const fs=require('node:fs'),vm=require('node:vm');const ctx={TextEncoder,Blob,Uint8Array,DataView,ArrayBuffer};vm.createContext(ctx);
vm.runInContext(fs.readFileSync(__dirname+'/../src/spatial_harness/app/web/asset-library.js','utf8'),ctx);
const A=ctx.PoohAssets,plain=v=>JSON.parse(JSON.stringify(v));
const box=(id,name,min,max,animated=false)=>({id,name,min,max,animated});
// Two trees (crown + trunk + limb + twig each) 10 m apart whose crowns touch, a gate of posts and lattice, a
// person standing in a crown, a ground slab under everything.
const nodes=[
 box(0,'Deciduous_crown_00',[-3,4,-3],[3,10,3]),box(1,'Forked_trunk',[-.2,0,-.2],[.2,6,.2]),box(2,'Scaffold_limb',[0,3,-.1],[1.5,6,.1]),box(3,'Crown_twig',[.5,5,0],[1.5,7,1]),
 box(4,'Deciduous_crown_01',[2.9,4,-3],[8.9,10,3]),box(5,'Forked_trunk001',[5.7,0,-.2],[6.1,6,.2]),box(6,'Scaffold_limb001',[5.9,3,-.1],[7.4,6,.1]),box(7,'Crown_twig001',[6.4,5,0],[7.4,7,1]),
 box(8,'Gate_post',[20,0,0],[20.1,1,.1]),box(9,'Scissor_lattice',[20,.1,0],[20,1,1]),box(10,'Scissor_lattice001',[20,.1,.9],[20,1,1.9]),box(11,'Gate_post001',[20,0,1.9],[20.1,1,2]),
 box(12,'Student__footing',[0,0,1],[.6,1.8,1.4],true),
 box(13,'Entrance_asphalt',[-40,-.2,-40],[40,0,40]),
];
const groups=plain(A.group(nodes)).map(g=>g.members.slice().sort((a,b)=>a-b));
const has=ids=>groups.some(g=>JSON.stringify(g)===JSON.stringify(ids));
assert(has([0,1,2,3]),'first tree: crown with its trunk, limb and twig');
assert(has([4,5,6,7]),'second tree stays separate although the crowns touch');
assert(has([8,9,10,11]),'gate posts and lattice group without an anchor');
assert(has([12]),'animated person stays alone');assert(has([13]),'ground stays alone');
const ground=plain(A.group(nodes)).find(g=>g.members.includes(13));assert.equal(ground.ground,true);
assert.equal(A.family('Deciduous_crown_07'),'Deciduous crown');assert.equal(A.family('Parked_scooter__ground_transform'),'Parked scooter');
assert.equal(A.family('Guardhouse_·_surveyed_eaves'),'Guardhouse surveyed eaves');
const ks=A.kinds([{mainName:'Deciduous_crown_00',size:[6,6,6]},{mainName:'Deciduous_crown_01',size:[6.5,6,6]},{mainName:'Deciduous_crown_02',size:[1,1,1]},{mainName:'Gate_post',size:[.1,1,.1]}]);
assert.equal(ks[0].family,'Deciduous crown');assert.equal(ks[0].assets.length,2,'same family and similar size are one kind');assert.equal(ks.length,3,'a much smaller crown is its own kind');
assert.equal(A.crc32(new TextEncoder().encode('123456789')),0xCBF43926,'CRC-32 check value');
(async()=>{
 const blob=A.zip([{name:'a.txt',bytes:new TextEncoder().encode('hello')},{name:'资产/b.bin',bytes:new Uint8Array([1,2,3])}]);
 const buf=new Uint8Array(await blob.arrayBuffer()),dv=new DataView(buf.buffer);
 assert.equal(dv.getUint32(0,true),0x04034b50);const end=buf.length-22;assert.equal(dv.getUint32(end,true),0x06054b50);assert.equal(dv.getUint16(end+10,true),2);
 console.log('Asset library: anchor grouping, separate neighbours, gates, animated and ground pieces, kinds, CRC and ZIP layout passed');
})().catch(e=>{console.error(e);process.exitCode=1;});
