/* The films of a project as cards. Nothing is guessed: what a record does not say is left out. Pure. */
'use strict';
(root=>{
 const text=(v,n=200)=>typeof v==='string'?v.trim().slice(0,n):'';
 function card(job,cameras=[]){
  const c=cameras.find(k=>k.id===job.camera),facts=[];
  if(Number.isFinite(job.steps)&&job.steps>0)facts.push(Math.round(job.steps)+' 步');
  if(Number.isFinite(job.seconds)&&job.seconds>0)facts.push(job.seconds<90?Math.round(job.seconds)+' 秒':Math.round(job.seconds/60)+' 分钟');
  return {id:job.id,name:text(job.name)||job.id.slice(0,6),note:text(job.note),film:job.film,camera:c?c.id:null,cameraName:c?c.name:'',compare:job.compare===true,facts,created:job.created_at||0};
 }
 /* Finished films: of this camera first, then the rest; newest first in both; comparisons last. */
 function list(jobs,cameras,active,hidden=[]){
  const all=jobs.filter(j=>j.status==='done'&&typeof j.film==='string'&&!hidden.includes(j.id)).map(j=>card(j,cameras)).sort((a,b)=>a.compare-b.compare||b.created-a.created);
  return {mine:all.filter(c=>c.camera&&c.camera===active),others:all.filter(c=>!c.camera||c.camera!==active)};
 }
 // At most four chosen; choosing a fifth lets the first go.
 function choose(chosen,id,max=4){return chosen.includes(id)?chosen.filter(x=>x!==id):[...chosen,id].slice(-max);}
 const drift=(master,other,limit=.06)=>Math.abs(master-other)>limit;
 root.PoohFilms={card,list,choose,drift};
})(typeof globalThis!=='undefined'?globalThis:window);
