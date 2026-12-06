/* Pure selection rules shared by the quick-edit view and its tests. */
'use strict';
(()=>{
 const fast=(regions,locked,direction)=>locked&&regions.length>0&&regions.length<=3&&new Set(regions.flatMap(r=>r.object_ids||[])).size<=3&&direction.length+regions.reduce((n,r)=>n+(r.instruction||'').length,0)<=200;
 const objectId=(rgba,x,y,width)=>{const i=(Math.floor(y)*width+Math.floor(x))*4;return rgba[i]*65536+rgba[i+1]*256+rgba[i+2];};
 const objectMask=(rgba,id)=>{const mask=new Uint8Array(rgba.length/4);for(let i=0;i<mask.length;i++)mask[i]=(rgba[i*4]*65536+rgba[i*4+1]*256+rgba[i*4+2]===id)?255:0;return mask;};
 const references=(refs,regions,tag,locked,excluded=[])=>refs.map((r,index)=>({r,index})).filter(({r,index})=>{const subject=regions.some(x=>[x.object_id,...(x.object_ids||[])].some(id=>id!=null&&String(id)===String(r.object_id))||x.label===r.person||(x.labels||[]).includes(r.person));return (r.purpose==='style'||!excluded.includes(index))&&(r.purpose==='style'||subject&&['identity','design-card'].includes(r.purpose)||subject&&r.purpose==='expression'&&tag==='expression'||r.purpose==='established-look'&&tag==='restore'||(!locked||tag==='lighting')&&['setting','lighting'].includes(r.purpose));});
 window.PoohImageEditCore={fast,objectId,objectMask,references};
})();
