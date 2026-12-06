"""Offline quick-edit interactions; generation is an explicit browser test double."""
# Standalone browser validation. See docs/browser-validation.md. Environment: CHROMIUM_BIN.
import base64,io,json,os
from pathlib import Path
from PIL import Image
from playwright.sync_api import sync_playwright
ROOT=Path(__file__).resolve().parents[1]/'src/spatial_harness/app/web'
def data(im):
 b=io.BytesIO();im.save(b,format='PNG');return 'data:image/png;base64,'+base64.b64encode(b.getvalue()).decode()
base=Image.new('RGB',(160,100),'#b4b178');ids=Image.new('RGB',base.size);ids.paste((0,0,1),(20,15,75,90));ids.paste((0,0,2),(100,10,140,90))
with sync_playwright() as pw:
 browser=pw.chromium.launch(executable_path=os.environ['CHROMIUM_BIN'],args=['--no-sandbox','--disable-dev-shm-usage']);page=browser.new_page(viewport={'width':1400,'height':1000});errors=[];page.on('pageerror',lambda e:errors.append(str(e)));page.set_content('<body></body>')
 page.evaluate('''data=>{window.pic=data.base;window.idpic=data.ids;window.state={project:{id:'project'}};window.poohI18n={t:s=>s};window.calls=[];window.baseTask={id:'base',created_at:1,objects:[{id:1,asset_label:'Gate'},{id:2,asset_label:'Person',person:true}],references:[{purpose:'style',path:'style.png'}],results:[{path:'base.png',accepted:false}]};window.jobs=[baseTask];window.api=async()=>({jobs});window.poohImageCanvasAPI={file:()=>pic,path:(t,n)=>n==='ids.png'?idpic:pic,list:async()=>({jobs}),quickEdit:async(id,data)=>{calls.push(data);const j={...baseTask,id:'edit-'+calls.length,created_at:calls.length+1,edit:{root_task:'base',parent_task:id},status:'candidate_available',results:[{path:'v'+calls.length+'.png',accepted:false,timing:{kind:'quick',queue_seconds:0,generation_seconds:1,review_seconds:0},edit_checks:{outside_mean_absolute_difference:0}}]};jobs.push(j);return {...j,status:'queued'};},deleteVersion:async(id,index)=>{jobs.find(j=>j.id===id).results[index].deleted=true;}};if(!crypto.randomUUID)crypto.randomUUID=()=>Math.random().toString(36).repeat(3); }''',dict(base=data(base),ids=data(ids)))
 for f in ['view-image-edit-core.js','view-image-edit.js']:page.add_script_tag(path=str(ROOT/f))
 page.add_style_tag(path=str(ROOT/'view-image-edit.css'))
 page.evaluate("poohImageEdit.open({j:baseTask,r:baseTask.results[0],index:0})")
 overlay=page.locator('.ve-stage canvas').nth(1);box=overlay.bounding_box();assert box
 page.get_by_role('button',name='点物体 O',exact=True).click();overlay.click(position={'x':box['width']*.3,'y':box['height']*.5})
 assert 'Gate' in page.locator('.ve-regions').inner_text()
 page.get_by_role('button',name='改颜色',exact=True).click();assert page.locator('.vi-edit textarea').input_value()
 page.get_by_role('button',name='快速重出',exact=True).click();page.get_by_role('button',name='v2',exact=True).wait_for();assert page.evaluate('calls.length')==1
 payload=page.evaluate('calls[0]');assert payload['regions'][0]['object_id']==1 and payload['locked'];assert payload['tag']=='colour'
 page.get_by_role('button',name='v1',exact=True).click();page.wait_for_function("document.querySelector('.ve-versions .selected')?.getAttribute('aria-label')==='v1'")
 page.get_by_role('button',name='再来一张',exact=True).click();page.get_by_role('button',name='v3',exact=True).wait_for();assert page.evaluate('calls[1].variant')
 # Multiple region tools, erase, undo, keyboard shortcuts, and the global-edit boundary.
 page.get_by_role('button',name='＋ 区域',exact=True).click();page.get_by_role('button',name='框选 R',exact=True).click();box=overlay.bounding_box();page.mouse.move(box['x']+10,box['y']+10);page.mouse.down();page.mouse.move(box['x']+50,box['y']+40);page.mouse.up();assert page.locator('.ve-regions label').count()==1
 page.get_by_role('button',name='＋ 区域',exact=True).click();page.get_by_role('button',name='涂抹 B',exact=True).click();overlay.click(position={'x':80,'y':50});assert page.locator('.ve-regions label').count()==2
 page.get_by_role('button',name='橡皮 E',exact=True).click();overlay.click(position={'x':80,'y':50});page.get_by_role('button',name='撤销涂抹',exact=True).click()
 page.get_by_label('其余不变',exact=True).uncheck();assert page.get_by_role('button',name='准备完整核对',exact=True).is_visible()
 page.locator('.vi-edit header').get_by_role('button',name='关闭',exact=True).click()
 page.locator('.vi-edit').wait_for(state='detached')
 page.evaluate("poohImageEdit.open({j:baseTask,r:baseTask.results[0],index:0,repair:{object_id:1,box:[0,0,1,.5]}})")
 assert 'Gate' in page.locator('.ve-regions').inner_text()
 page.get_by_role('button',name='快速重出',exact=True).click();page.wait_for_function('calls.length===3')
 repair=page.evaluate('calls[2]');assert repair['tag']=='restore' and repair['regions'][0]['object_id']==1
 selected=Image.open(io.BytesIO(base64.b64decode(repair['regions'][0]['mask'].split(',')[1]))).convert('L')
 assert selected.getpixel((30,25))==255 and selected.getpixel((30,75))==0 and selected.getpixel((110,25))==0
 assert not errors,errors;browser.close();print('Quick edit DOM: object selection, preset, quick v2, rollback v1, variant v3, rectangle/brush/eraser/undo and full-review boundary passed')
