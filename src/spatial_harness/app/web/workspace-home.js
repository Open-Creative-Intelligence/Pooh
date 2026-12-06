/* The entry screen (entry.js) is the start page. It replaced the full-page project home, and
   projects live in the drawer. This keeps the open project in the address bar, and poohHome.show()
   for old callers now opens the entry screen. */
(()=>{
 function projectAddress(id){
  const url=new URL(location.href);
  if(url.searchParams.get('project')!==id)url.searchParams.delete('candidate');
  if(id)url.searchParams.set('project',id);else url.searchParams.delete('project');
  if(url.href===location.href)return;
  const other=new URL(location.href).searchParams.get('project');
  if(id&&other&&other!==id&&window.poohBack)window.poohBack.project(url);else history.replaceState(history.state,'',url);
 }
 function show(){window.poohEntry?.open();}
 function hide(){document.body.classList.remove('home-open');}
 const brand=document.querySelector('.brand');
 if(brand){brand.setAttribute('aria-label','Pooh · 回到开始页');brand.title='回到开始页';}
 window.poohHome={show,hide,projectAddress};
})();
