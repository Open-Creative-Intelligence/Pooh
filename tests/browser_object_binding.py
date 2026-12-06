"""Real prepared packet and persisted object binding on a project copy; no generation."""
# Standalone browser validation. See docs/browser-validation.md. Environment: CHROMIUM_BIN.
import hashlib,json,os,sys,shutil
from pathlib import Path
from playwright.sync_api import sync_playwright
from browser_view_images import copy_project
url,source,root,out=sys.argv[1:];source,root,out=map(Path,[source,root,out]);rp=out/'run-record.json';record=json.loads(rp.read_text())
def save():rp.write_text(json.dumps(record,ensure_ascii=False,indent=2))
try:
 copy_project(source,root)
 shutil.rmtree(root/'evidence/view-image-bindings',ignore_errors=True)
 source_tasks=[json.loads(p.read_text()) for p in source.glob('evidence/view-images/*/task.json')]
 model_hash=hashlib.sha256((root/json.loads((root/'project.json').read_text())['model']).read_bytes()).hexdigest()
 target='圆腹双足角色'
 seed=next(t for t in sorted(source_tasks,key=lambda t:t['created_at'],reverse=True) if abs(t['camera']['time_seconds']-2.339)<.01 and t.get('scene',{}).get('sha256')==model_hash and any(o['asset_label']==target for o in t.get('objects',[])))
 with sync_playwright() as pw:
  browser=pw.chromium.launch(executable_path=os.environ['CHROMIUM_BIN'],args=['--no-sandbox','--disable-dev-shm-usage','--use-angle=swiftshader','--enable-unsafe-swiftshader'])
  page=browser.new_page(viewport={'width':1500,'height':1050});page.set_default_timeout(180000)
  def reject(r):
   if r.request.method=='POST' and r.request.url.split('/')[-1] in ('generate','plan'):raise AssertionError('No model calls authorized by this test')
   r.continue_()
  page.route('**/view-images/**',reject)
  page.goto(url+'/?project='+root.name,wait_until='domcontentloaded');page.wait_for_function('window.workbenchReady&&window.poohImageCanvas')
  page.evaluate("window.poohHome?.hide();document.querySelector('.entry-continue')?.click();poohShotMode.enter()")
  page.wait_for_function('poohStage.ready()')
  page.evaluate('''async c=>{window.bindingFrame=()=>PoohImageCanvasCore.freeze({position:c.position,quaternion:c.quaternion,projection_matrix:c.projection_matrix,fov:THREE.MathUtils.radToDeg(2*Math.atan(1/c.projection_matrix[5]))},c.time_seconds,c.width/c.height,'绑定验收');const f=bindingFrame();f.director=false;await poohImageCanvas.open([f]);}''',seed['camera'])
  page.get_by_role('button',name='＋ 参考图',exact=True).click()
  page.get_by_role('button',name='项目图片',exact=True).click()
  page.locator('#vi-picker button').filter(has_text='download.png').click()
  page.locator('#vi-picker-role').select_option('design-card')
  options=page.locator('#vi-picker-who option').all_text_contents();assert target in options,dict(options=options,frame=page.evaluate('poohImageCanvas.frames()[0]'))
  page.locator('#vi-picker-who').select_option(label=target)
  page.screenshot(path=str(out/'object-selector.png'))
  with page.expect_response(lambda r: r.url.endswith('/view-images/reference-binding')
                            and r.request.method=='POST') as saved:
   page.locator('#vi-picker-use').click()
  binding=saved.value.json()['binding']
  assert saved.value.ok and binding['person']==target
  page.wait_for_function("poohImageCanvas.references().some(r=>r.purpose==='design-card'&&r.person==='圆腹双足角色')")
  page.evaluate('poohImageCanvas.close()');page.reload(wait_until='domcontentloaded');page.wait_for_function('window.workbenchReady&&window.poohImageCanvas')
  page.evaluate("window.poohHome?.hide();document.querySelector('.entry-continue')?.click();poohShotMode.enter()")
  page.wait_for_function('poohStage.ready()')
  page.evaluate('''async c=>{const f=PoohImageCanvasCore.freeze({position:c.position,quaternion:c.quaternion,projection_matrix:c.projection_matrix,fov:THREE.MathUtils.radToDeg(2*Math.atan(1/c.projection_matrix[5]))},c.time_seconds,c.width/c.height,'绑定验收');f.director=false;await poohImageCanvas.open([f]);}''',seed['camera'])
  task=page.evaluate('poohImageCanvas.frames()[0].task')
  cards=[r for r in task['references'] if r['purpose']=='design-card'];assert len(cards)==1 and cards[0]['person']==target and cards[0]['object_id']==31,cards
  page.locator('.ic-reference').filter(has_text=target).click()
  assert page.locator('.ic-metadata select').nth(1).input_value()=='31'
  page.screenshot(path=str(out/'bound-target.png'))
  record.update(cases=[dict(task_id=task['id'],target=target,object_id=31,reference_id=cards[0]['reference_id'],persisted_after_reload=True,selector_options=options)],generation='No review or generation calls; real scene capture and prepared image packet only')
  save();browser.close()
except BaseException as e:record.update(error=str(e));save();raise
