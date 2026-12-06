(function(root){
 'use strict';
 function groupProjects(projects,search=''){
  const groups=new Map(),query=search.trim().toLowerCase();
  for(const p of [...projects].sort((a,b)=>(b.created_at-a.created_at)||a.id.localeCompare(b.id))){
   if(query&&!p.title.toLowerCase().includes(query))continue;
   const key=p.project_series?'series:'+p.project_series:'project:'+p.id;
   if(!groups.has(key))groups.set(key,{key,label:p.title,current:p,history:[]});
   else groups.get(key).history.push(p);
  }
  // Pinned projects stay on top; the stable sort keeps newest-first order inside each group.
  return [...groups.values()].sort((a,b)=>Number(!!b.current.pinned)-Number(!!a.current.pinned));
 }
 root.SpatialProjectGroups={groupProjects};
 if(typeof module!=='undefined')module.exports={groupProjects};
})(typeof window==='undefined'?globalThis:window);
