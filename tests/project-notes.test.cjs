const test=require('node:test'), assert=require('node:assert/strict');
const fs=require('node:fs'), path=require('node:path'), vm=require('node:vm');
const web=path.join(__dirname,'../src/spatial_harness/app/web');
test('open project notes, edit, save and reopen the saved text',async()=>{
 const elements=new Map(), calls=[];
 function $(id){
  if(!elements.has(id))elements.set(id,{showModal(){this.open=true;},close(){this.open=false;},focus(){}});
  return elements.get(id);
 }
 let stored={content:'保留右侧岩点',updated_at:null};
 const window={addEventListener(){},poohI18n:{dateTime:t=>'time '+t}};
 const state={project:{id:'p1'}};
 const api=async(url,options={})=>{
  calls.push([url,options.method||'GET']);
  if(options.method==='PUT')stored={...JSON.parse(options.body),updated_at:42};
  return stored;
 };
 vm.runInNewContext(fs.readFileSync(path.join(web,'project-notes.js'),'utf8'),{$,window,api,state});
 await window.poohProjectNotes.open('p1');
 const field=$('project-notes-content'), save=$('project-notes-save');
 assert.equal($('project-notes-dialog').open,true);assert.equal(field.value,stored.content);
 field.value='🧗'.repeat(8001);await save.onclick();assert.equal(calls.length,1);
 field.value='主角穿蓝衣';await save.onclick();assert.equal(stored.content,field.value);
 assert.match($('project-notes-status').textContent,/time 42/);
 $('project-notes-close').onclick();await window.poohProjectNotes.open('p1');
 assert.equal(field.value,'主角穿蓝衣');
 state.project.id='p2';field.value='旧窗口';await save.onclick();
 assert.deepEqual(calls,[['/api/projects/p1/notes','GET'],['/api/projects/p1/notes','PUT'],['/api/projects/p1/notes','GET']]);
 assert.match(fs.readFileSync(path.join(web,'chat-panel.js'),'utf8'),/poohProjectNotes.open\(state.project.id\)/);
});
