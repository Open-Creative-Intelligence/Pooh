"""Same source camera, different animation times: real capture without paid calls."""
# Standalone browser validation. See docs/browser-validation.md. Environment: CHROMIUM_BIN, POOH_TEST_CJK_FONT.
import hashlib,json,os,sys
from pathlib import Path
from playwright.sync_api import sync_playwright
from browser_view_images import copy_project
url,source,root,out=sys.argv[1:];source,root,out=map(Path,[source,root,out]);rp=out/'run-record.json';record=json.loads(rp.read_text())
def save():rp.write_text(json.dumps(record,ensure_ascii=False,indent=2))
try:
 copy_project(source,root)
 protected={str(p):hashlib.sha256(p.read_bytes()).hexdigest() for p in [source/'project.json',source/'evidence/studio/previs-stage.json',*source.glob('evidence/view-images/*/task.json')]}
 with sync_playwright() as pw:
  browser=pw.chromium.launch(executable_path=os.environ['CHROMIUM_BIN'],args=['--no-sandbox','--disable-dev-shm-usage','--use-angle=swiftshader','--enable-unsafe-swiftshader'])
  page=browser.new_page(viewport={'width':1540,'height':1100});page.set_default_timeout(180000)
  def route(r):
   if r.request.method=='POST' and r.request.url.split('/')[-1] in ('generate','plan'):raise AssertionError('No model calls allowed')
   r.continue_()
  page.route('**/view-images/**',route)
  font=Path(os.environ.get('POOH_TEST_CJK_FONT', ''));page.route('**/canvas-test-font.otf',lambda r:r.fulfill(path=str(font),content_type='font/otf') if font.is_file() else r.fulfill(status=404))
  page.goto(url+'/?project='+root.name,wait_until='domcontentloaded');page.wait_for_function('window.workbenchReady&&window.poohImageCanvas')
  if font.is_file(): page.add_style_tag(content="@font-face{font-family:TestHan;src:url('/canvas-test-font.otf')}body{--p-font:TestHan,sans-serif}button,input,select,textarea{font-family:TestHan,sans-serif!important}")
  page.evaluate("window.poohHome?.hide();document.querySelector('.entry-continue')?.click();poohShotMode.enter()")
  page.wait_for_function('poohStage.ready()')
  record['stage']='capture two animation frames';save()
  page.evaluate("async()=>{const camera=poohStage.doc.cameras.find(c=>c.id==='source-camera-0')||poohStage.doc.cameras[0];await poohImageCanvas.open([2.339,4.216].map((t,i)=>poohImageCamera.frameFor({id:'test-frame-'+i,camera:camera.id,t})));}")
  tasks=page.evaluate('poohImageCanvas.frames().map(f=>f.task)');assert all(tasks),page.evaluate('poohImageCanvas.frames().map(f=>f.error)')
  for t in tasks:
   assert t['mode']=='new_view' and t['plan']['workflow']=='keyframe'
   assert all(k in t['controls'] for k in ('render','colour-ids','depth','skeleton')),t['controls']
   assert not any(r['purpose'] in ('base','setting','appearance') for r in t['references'])
   assert any(r['purpose']=='style' for r in t['references'])
   assert t['plan']['images'][0]['role']=='render'
  assert tasks[0]['camera']['position']==tasks[1]['camera']['position']
  renders=[hashlib.sha256((root/t['guide']).read_bytes()).hexdigest() for t in tasks];assert len(set(renders))==2
  page.screenshot(path=str(out/'keyframes.png'))
  (out/'packets.json').write_text(json.dumps(tasks,ensure_ascii=False,indent=2))
  record.update(cases=[dict(task_id=t['id'],time=t['camera']['time_seconds'],mode=t['mode'],workflow=t['plan']['workflow'],controls=t['controls'],roles=[r['purpose'] for r in t['references']]) for t in tasks],render_hashes=renders,generation='No model calls. Real same-camera captures at two animation times.',protected_unchanged=all(hashlib.sha256(Path(p).read_bytes()).hexdigest()==h for p,h in protected.items()))
  assert record['protected_unchanged'];save();browser.close()
except BaseException as e:record.update(error=str(e));save();raise
