/* Shared bilingual confirmation sheet for still-image and film generation. */
'use strict';
window.poohGenerationPlan=(()=>{
 function sheet({language,understanding,direction,review,confirm,confirmLabel}){
  const field=document.createElement('fieldset');
  const make=(tag,id,text)=>{const e=document.createElement(tag);if(id)e.id=id;if(text)e.textContent=text;return e;};
  const lang=make('select',language);lang.setAttribute('aria-label','方案语言');
  lang.append(new Option('中文','zh'),new Option('English','en'));lang.value=window.poohI18n?.lang||'zh';
  const text=make('p',understanding);text.dataset.noI18n='';text.style.whiteSpace='pre-wrap';
  const note=make('textarea',direction);note.maxLength=2000;note.rows=2;
  const label=make('label',null,'用一句话修改方案');label.append(note);
  const revise=make('button',review,'核对方案'),go=make('button',confirm,confirmLabel);
  go.className='primary';go.disabled=true;revise.type=go.type='button';
  field.append(make('legend',null,'生成方案确认'),lang,text,label,revise,go);
  let bilingual=null;
  const draw=()=>{text.textContent=bilingual?.[lang.value]||'';};
  lang.addEventListener('change',draw);
  note.addEventListener('input',()=>{go.disabled=!!note.value.trim()||!bilingual;});
  return {element:field,lang,note,revise,go,display(content){bilingual=content;draw();go.disabled=!content||!!note.value.trim();}};
 }
 return {sheet};
})();

