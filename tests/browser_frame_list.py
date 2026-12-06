"""Six frozen frames on a copied project with three cameras and a generated image; review and output are browser doubles."""
# Standalone browser validation. See docs/browser-validation.md. Environment: CHROMIUM_BIN, POOH_TEST_CJK_FONT.
import hashlib,json,os,shutil,sys
from pathlib import Path
from playwright.sync_api import sync_playwright
from browser_view_images import copy_project
url,source,root,out=sys.argv[1:];source,root,out=map(Path,[source,root,out]);rp=out/'run-record.json';record=json.loads(rp.read_text());record['generation']='browser doubles; no model calls'
def save():rp.write_text(json.dumps(record,ensure_ascii=False,indent=2))
protected={str(p):hashlib.sha256(p.read_bytes()).hexdigest() for p in [source/'project.json',source/'evidence/studio/previs-stage.json',*source.glob('evidence/view-images/*/task.json')]}
try:
 copy_project(source,root);pic=next(source.glob('evidence/view-images/*/result-*.png'));fixture='evidence/frame-list-fixture.png';shutil.copy2(pic,root/fixture);tasks={};calls=[];snapshots=[]
 with sync_playwright() as pw:
  browser=pw.chromium.launch(executable_path=os.environ['CHROMIUM_BIN'],args=['--no-sandbox','--disable-dev-shm-usage','--use-angle=swiftshader','--enable-unsafe-swiftshader'])
  page=browser.new_page(viewport={'width':1540,'height':1100});page.set_default_timeout(180000);errors=[];page.on('pageerror',lambda e:errors.append(str(e)))
  def route(r):
   req=r.request;parts=req.url.split('?')[0].split('/');method=req.method
   if method=='POST' and parts[-1]=='plan':
    tid=parts[-2];t=json.loads((root/'evidence/view-images'/tid/'task.json').read_text());t.update(status='reviewed',plan_sha256=hashlib.sha256(tid.encode()).hexdigest());t['plan']['review']={'zh':'浏览器测试方案：保留机位、构图和外观。生成结果使用已有图作为替身。','en':'Browser test double; no model calls.'};tasks[tid]=t;calls.append(['review',t['camera']['time_seconds']]);r.fulfill(json=t);return
   if method=='POST' and parts[-1]=='generate':
    t=tasks[parts[-2]];assert req.post_data_json['plan_sha256']==t['plan_sha256'];t.update(status='candidate_available',results=[dict(path=fixture,accepted=False,checks={})]);calls.append(['generate',t['camera']['time_seconds']]);r.fulfill(json=t);return
   if method=='GET' and parts[-1]=='view-images':
    response=r.fetch();data=response.json();data['jobs']=[j for j in data['jobs'] if j['id'] not in tasks]+list(tasks.values());r.fulfill(response=response,json=data);return
   if method=='POST' and parts[-1]=='view-images':snapshots.append(req.post_data_json)
   r.continue_()
  page.route('**/view-images**',route);page.route('**/view-images/**',route)
  font=Path(os.environ.get('POOH_TEST_CJK_FONT', ''));page.route('**/canvas-test-font.otf',lambda r:r.fulfill(path=str(font),content_type='font/otf') if font.is_file() else r.fulfill(status=404))
  page.goto(url+'/?project='+root.name,wait_until='domcontentloaded');page.wait_for_function('window.workbenchReady&&window.poohImagePins&&window.PoohFrameList')
  if font.is_file(): page.add_style_tag(content="@font-face{font-family:CanvasTestHan;src:url('/canvas-test-font.otf')}body{--p-font:CanvasTestHan,sans-serif}button,input,select,textarea{font-family:CanvasTestHan,sans-serif!important}");page.evaluate("document.fonts.ready")
  page.evaluate("window.poohHome?.hide();document.querySelector('.entry-continue')?.click();poohShotMode.enter()")
  page.wait_for_function('poohStage.ready()&&poohStage.doc.cameras.length>=3')
  page.evaluate("()=>{poohStage.edit(()=>{poohStage.doc.image_frames=[];for(let i=0;i<3;i++)for(let j=0;j<2;j++)PoohImageCanvasCore.pin(poohStage.doc,poohStage.doc.cameras[i].id,.2+i*.4+j*.1,state.project.version);});}")
  record['stage']='open six frames';save();page.evaluate('poohImageCanvas.open(poohImagePins.selected().map(poohImageCamera.frameFor))');page.locator('.ic-list-tools button',has_text='为选中的帧准备方案').wait_for();page.wait_for_function('!document.querySelector("#image-canvas").classList.contains("is-busy")',timeout=600000)
  assert page.locator('.ic-frame-list').is_visible() and page.locator('.ic-frame-tile').count()==6
  page.evaluate("()=>{const e=document.createElement('div');e.textContent='浏览器验收：不调用出图模型，结果为测试替身';e.style='position:fixed;right:12px;bottom:4px;z-index:9999;background:#202b40;color:white';document.body.append(e);}")
  page.screenshot(path=str(out/'list-wide.png'));page.set_viewport_size({'width':430,'height':900});page.screenshot(path=str(out/'list-narrow.png'));page.set_viewport_size({'width':1540,'height':1100})
  page.locator('.ic-frame-tile').first.get_by_role('button',name='放大看',exact=True).click();page.keyboard.press('ArrowRight');page.screenshot(path=str(out/'enlarged.png'));page.keyboard.press('Escape');page.locator('.ic-frame-zoom').wait_for(state='detached')
  page.get_by_label('选择此帧',exact=True).nth(1).uncheck()
  original=page.evaluate('poohImageCanvas.frames().map(f=>f.id)');a,b=original[2],original[0]
  page.locator('[data-frame="'+a+'"]').drag_to(page.locator('[data-frame="'+b+'"]'))
  expected=page.evaluate('poohImageCanvas.frames().filter(f=>f.enabled!==false).map(f=>f.time)');assert page.evaluate('poohImageCanvas.frames()[0].id')==a
  # Deletion is undoable and does not discard retained results.
  page.locator('.ic-frame-tile').last.get_by_role('button',name='删除这一帧',exact=True).click();assert page.evaluate('poohStage.doc.image_frames.length')==5
  page.locator('.ic-composer').get_by_role('button',name='撤销',exact=True).click();page.wait_for_function('poohImageCanvas.frames().length===6');assert page.evaluate('poohStage.doc.image_frames.length')==6
  # Director changes: move a pin, add one, remove it, then return to the checklist.
  page.locator('.ic-frame-tile').first.get_by_role('button',name='在导演台中打开',exact=True).click()
  page.evaluate("()=>{poohStage.edit(()=>{const p=poohStage.doc.image_frames[0];PoohImageCanvasCore.movePin(poohStage.doc,p.id,.25);PoohImageCanvasCore.pin(poohStage.doc,p.camera,1.8,state.project.version);});}")
  page.evaluate('poohImageCanvas.open(poohImagePins.selected().map(poohImageCamera.frameFor))');page.wait_for_function('!document.querySelector("#image-canvas").classList.contains("is-busy")',timeout=600000);assert page.locator('.ic-frame-tile').count()==7 and page.locator('.ic-frame-new').count()>0
  page.evaluate("()=>{const tile=[...document.querySelectorAll('.ic-frame-tile')].find(x=>x.textContent.includes('1.80 s'));tile.querySelectorAll('nav button')[3].click();}");page.wait_for_function('poohImageCanvas.frames().length===6')
  # Explicitly turn off cross-frame waiting for this browser-double queue.
  page.get_by_role('button',name='出图设置',exact=True).click();page.locator('.ic-dialog input[type=checkbox]').uncheck();page.locator('.ic-dialog header button').click()
  expected=page.evaluate('poohImageCanvas.frames().filter(f=>f.enabled!==false).map(f=>f.time)');assert len(expected)==5
  record['stage']='prepare selected';save();before=len([c for c in calls if c[0]=='review']);page.get_by_role('button',name='为选中的帧准备方案',exact=True).click();page.get_by_role('button',name='确认并出图',exact=True).wait_for();page.wait_for_function('!document.querySelector("#image-canvas").classList.contains("is-busy")',timeout=600000)
  assert [c[1] for c in calls if c[0]=='review'][before:]==expected
  page.get_by_role('button',name='确认并出图',exact=True).click();page.wait_for_function('poohImageCanvas.frames().filter(f=>f.enabled!==false).every(f=>f.status==="candidate_available")',timeout=600000)
  assert [c[1] for c in calls if c[0]=='generate']==expected
  page.screenshot(path=str(out/'generated-list.png'));page.get_by_role('button',name='分镜表',exact=True).click();captions=page.locator('.ic-storyboard figcaption').all_text_contents();assert len(captions)==5;page.locator('.ic-dialog header button').click()
  page.get_by_role('button',name='画布',exact=True).click();page.wait_for_function('document.querySelectorAll(".ic-camera:not(.is-collapsed)").length===1');page.screenshot(path=str(out/'compact-canvas.png'))
  shared=page.locator('.ic-shared-wire').count();assert shared<=1
  page.get_by_label('只看这一帧',exact=True).check();assert page.locator('.ic-frame').count()==1
  record.update(cases=[dict(selected_order=expected,generation_calls=calls,storyboard=captions,shared_wires=shared)],interaction_counts=dict(old_minimum=2,new_minimum=2,new_review_select_reorder=5,note='From already-open workspace: enlarge once (arrow keys review frames, Esc closes), deselect once, drag once, prepare once, confirm once = 4 clicks + 1 drag. Minimal all-frame prepare/confirm remains 2 clicks before/after. Old canvas lacked checklist deselection/reordering; no directly comparable old count for that scenario. Test-only undo/director sync/settings excluded.'),protected_unchanged=all(hashlib.sha256(Path(p).read_bytes()).hexdigest()==h for p,h in protected.items()),browser_errors=errors);assert record['protected_unchanged'] and not errors;save();browser.close()
except BaseException as e:record.update(error=str(e));save();raise
