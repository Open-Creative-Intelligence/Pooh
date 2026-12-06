// Conservative pixel heuristics, not a learned image-quality or coverage model.
(()=>{
 function measure(rgba,width,height){
  const gray=new Float32Array(width*height);
  for(let i=0;i<gray.length;i++)gray[i]=.299*rgba[i*4]+.587*rgba[i*4+1]+.114*rgba[i*4+2];
  let sum=0,sum2=0,n=0;
  for(let y=1;y<height-1;y++)for(let x=1;x<width-1;x++){
   const i=y*width+x,l=4*gray[i]-gray[i-1]-gray[i+1]-gray[i-width]-gray[i+width];sum+=l;sum2+=l*l;n++;
  }
  return {pixels:gray,sharpness:n?Math.max(0,sum2/n-(sum/n)**2):0};
 }
 function difference(a,b){let sum=0;for(let i=0;i<a.length;i++)sum+=Math.abs(a[i]-b[i]);return sum/a.length;}
 function select(candidates,limit=8){
  if(!candidates.length)return {selected:[],blurred:0,duplicates:0,fallback:false};
  const sharp=candidates.filter(c=>c.sharpness>=40),fallback=!sharp.length,pool=sharp.length?sharp:[...candidates].sort((a,b)=>b.sharpness-a.sharpness).slice(0,1);
  // One clearest candidate per time bin first, to preserve temporal coverage.
  const ordered=[];
  for(let bin=0;bin<limit;bin++){
   const group=pool.filter(c=>Math.min(limit-1,Math.floor(c.index*limit/candidates.length))===bin).sort((a,b)=>b.sharpness-a.sharpness);
   if(group.length)ordered.push(...group);
  }
  const selected=[];let duplicates=0;const usedBins=new Set();
  for(const c of ordered){
   const bin=Math.min(limit-1,Math.floor(c.index*limit/candidates.length));
   if(usedBins.has(bin))continue;
   if(selected.some(s=>difference(c.pixels,s.pixels)<3)){duplicates++;continue;}
   selected.push(c);usedBins.add(bin);if(selected.length===limit)break;
  }
  return {selected:selected.sort((a,b)=>a.at-b.at),blurred:candidates.length-sharp.length,duplicates,fallback};
 }
 window.SpatialVideoQuality={measure,select};
})();
