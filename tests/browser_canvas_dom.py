"""Fast offline DOM interaction test. No workbench server or model service is contacted."""
# Standalone browser validation. See docs/browser-validation.md. Environment: CHROMIUM_BIN.
import json,os
from pathlib import Path
from playwright.sync_api import sync_playwright
ROOT=Path(__file__).resolve().parents[1]/'src/spatial_harness/app/web'
with sync_playwright() as pw:
 browser=pw.chromium.launch(executable_path=os.environ['CHROMIUM_BIN'],args=['--no-sandbox','--disable-dev-shm-usage'])
 page=browser.new_page(viewport={'width':1500,'height':1000});errors=[];page.on('pageerror',lambda e:(errors.append(str(e)),print(str(e),flush=True)))
 page.set_content('<div id="scene-tools"></div>')
 page.add_script_tag(path=str(ROOT/'view-image-canvas-core.js'))
 page.evaluate("""()=>{
 window.state={project:{id:'project',version:'version',history:[]}};window.calls=[];window.jobs=[];
 const pic='data:image/svg+xml,'+encodeURIComponent('<svg xmlns="http://www.w3.org/2000/svg" width="320" height="180"><rect width="320" height="180" fill="#888"/></svg>');
 window.poohI18n={t:s=>s};window.poohStage={doc:{cameras:[]},ready:()=>true};window.PoohPrevisStage={filmEnd:()=>2};window.poohShotMode={pause(){},seek(){}};
 window.poohImageCamera={current:()=>({...PoohImageCanvasCore.freeze({position:[1,2,3],quaternion:[0,0,0,1],fov:40},.5,16/9),frozen:false}),bind(f,canvas){f.preview=pic;canvas.width=320;canvas.height=180;},render(){}};
 const initial=[{purpose:'identity',name:'one',source_path:'one',src:pic,source:{reference_id:'one'},manual:false},{purpose:'style',name:'two',source_path:'two',src:pic,source:{reference_id:'two'},manual:false}];
 window.poohImageCanvasAPI={bindReference:async()=>({}),file:()=>pic,path:()=>pic,list:async()=>({jobs:window.jobs,versions:{version:'work/scene.glb'}}),sources:async()=>({videos:[],images:[],generated:[]}),references:t=>t.references,
 async prepare(f,o,refs){f.snapshot={};calls.push(['prepare',refs]);return {id:'task-'+calls.length,project_id:'project',created_at:Date.now(),status:'ready_for_review',references:refs||initial,guide:'render.png',layout_strength:o.strength,controls:o.controls,base_version:'version',mode:'new_view',objects:[],plan:{images:[]},comparison:{auto_mode:'new_view'},camera:{position:f.pose.position,quaternion:f.pose.quaternion,projection_matrix:[0,0,0,0,0,1/Math.tan(f.pose.fov*Math.PI/360)],time_seconds:f.time,width:1024,height:576},results:[]};},
 async review(id,direction){calls.push(['review',id,direction]);const t={id,comparison:{auto_mode:'new_view'},status:'reviewed',plan_sha256:'hash',plan:{review:{zh:'已核对',en:'Reviewed'}},references:initial,camera:{position:[1,2,3],quaternion:[0,0,0,1],projection_matrix:[0,0,0,0,0,1/Math.tan(40*Math.PI/360)],time_seconds:.5},guide:'render.png',results:[]};window.reviewTask=t;return t;},async generate(id,sha){calls.push(['generate',id,sha]);},async wait(id){const t={...window.reviewTask,status:'candidate_available',results:[{path:'result.png',accepted:false,checks:{edge_alignment:.8}}]};window.jobs=[t];return t;},async adopt(id,index){calls.push(['adopt',id,index]);window.jobs[0].results[0].accepted=true;},async cancel(){},async importResult(){}};
 window.poohViewReferencePicker={roles:{identity:'认人',style:'风格'},open:async o=>o.onselect({source:{reference_id:'manual'},manual:true,purpose:'style',name:'manual',src:pic})};
 }""")
 page.add_style_tag(path=str(ROOT/'view-image-canvas.css'));page.add_script_tag(path=str(ROOT/'view-image-frame-list.js'));page.add_script_tag(path=str(ROOT/'view-image-canvas.js'))
 page.evaluate('poohImageCanvas.open()');assert page.locator('.ic-reference').count()==2
 assert page.locator('.ic-generation img[src=""]').count()==0
 page.locator('.ic-wires path[role=button]').first.focus();page.locator('.ic-wires path[role=button]').first.press('Enter')
 assert page.evaluate('poohImageCanvas.references().filter(r=>r.connected===false).length')==1
 page.locator('.ic-add').click();assert page.locator('.ic-reference').count()==3
 page.locator('.ic-reference').last.click();page.locator('.ic-metadata input').fill('Colour only');page.get_by_role('button',name='完成',exact=True).click();assert page.evaluate('poohImageCanvas.references().at(-1).note')=='Colour only'
 page.locator('.ic-shutter').click();page.locator('.ic-composer textarea').fill('Golden hour');page.locator('.ic-composer button').click();page.locator('.ic-plan').wait_for()
 assert page.evaluate("calls.filter(c=>c[0]==='generate').length")==0
 refs=page.evaluate("calls.filter(c=>c[0]==='prepare').at(-1)[1]");assert len(refs)==2,refs
 page.get_by_role('button',name='确认出图',exact=True).click();page.locator('.ic-result').wait_for()
 assert page.evaluate("calls.filter(c=>c[0]==='generate').length")==1
 page.locator('.ic-result').hover();page.get_by_role('button',name='放大对比',exact=True).click();assert page.locator('.ic-compare figure').count()==3;page.locator('.ic-dialog header button').click()
 page.locator('.ic-result').hover();page.get_by_role('button',name='采用',exact=True).click();page.locator('.is-adopted').wait_for()
 page.locator('.ic-result').hover();page.get_by_role('button',name='作为参考图',exact=True).click();assert page.locator('.ic-reference').count()==4
 # Controls preview is distinct from the camera; changing tabs does not silently change attachments.
 page.get_by_role('button',name='深度',exact=True).click()
 assert page.evaluate("poohImageCanvas.frames()[0].controlPreview")=='depth'
 page.evaluate("()=>{poohImageCanvasAPI.establish=async(id,index)=>{calls.push(['establish',id,index]);};}")
 page.get_by_role('button',name='＋ 机位',exact=True).click();page.get_by_role('button',name='＋ 机位',exact=True).click()
 page.get_by_role('button',name='⋯',exact=True).first.click()
 page.locator('.ic-dialog select').last.select_option('temporary');page.locator('.ic-dialog header button').click()
 page.evaluate('''()=>{window.batchWait=0;const wait=poohImageCanvasAPI.wait;poohImageCanvasAPI.wait=async id=>{const t=await wait(id);if(++window.batchWait===2){t.status='failed';t.results=[];}return t;};}''')
 page.get_by_role('button',name='画布',exact=True).click();page.locator('.ic-composer button').click();page.get_by_role('button',name='确认出图',exact=True).wait_for();page.get_by_role('button',name='确认出图',exact=True).click()
 page.wait_for_function("poohImageCanvas.frames().every(f=>['candidate_available','failed'].includes(f.status))")
 assert page.evaluate("poohImageCanvas.frames().map(f=>f.status)")==['candidate_available','failed','candidate_available']
 assert page.evaluate("calls.filter(c=>c[0]==='generate').length")==4
 assert page.evaluate("calls.filter(c=>c[0]==='establish').length")==1,page.evaluate("calls")

 # Multiple-frame checklist, selected-only preparation, ordering and compact graph.
 page.evaluate("async()=>{const frames=Array.from({length:6},(_,i)=>PoohImageCanvasCore.freeze({position:[1,2,3],quaternion:[0,0,0,1],fov:40},i*.1,16/9,'Shot '+(i%3),'cam-'+(i%3)));await poohImageCanvas.open(frames);}")
 assert page.locator('.ic-frame-list').is_visible() and not page.locator('.ic-viewport').is_visible()
 assert page.locator('.ic-frame-tile').count()==6
 page.locator('.ic-frame-tile').first.focus();page.keyboard.press('Space')
 selected=page.evaluate('poohImageCanvas.frames().filter(f=>f.enabled!==false).length');assert selected==5
 before=page.evaluate("calls.filter(c=>c[0]==='review').length")
 page.get_by_role('button',name='为选中的帧准备方案',exact=True).click();page.wait_for_function("poohImageCanvas.frames().filter(f=>f.enabled!==false).every(f=>f.status==='reviewed')")
 assert page.evaluate("calls.filter(c=>c[0]==='review').length")==before+5
 page.locator('.ic-frame-tile').first.get_by_role('button',name='放大看',exact=True).click();page.keyboard.press('ArrowRight');page.keyboard.press('Escape');page.locator('.ic-frame-zoom').wait_for(state='detached')
 page.get_by_role('button',name='画布',exact=True).click();assert page.locator('.ic-camera:not(.is-collapsed)').count()==1
 page.wait_for_function('document.querySelectorAll(".ic-wires .ic-shared-wire").length===1')
 page.get_by_label('只看这一帧',exact=True).check();assert page.locator('.ic-frame').count()==1
 assert not errors,errors
 browser.close();print('Canvas DOM: open, graph disconnect, picker add, frozen capture, review-before-confirm, result compare/adopt/reference passed')
