"""Three one-attempt native calls on a fresh copy; preserve source and failed tasks."""
# Standalone browser validation. See docs/browser-validation.md. Environment: CHROMIUM_BIN, POOH_TEST_CJK_FONT.
import hashlib,json,os,sys,shutil
from pathlib import Path
from playwright.sync_api import sync_playwright
from browser_view_images import copy_project
url,source,root,out=sys.argv[1:5];source,root,out=map(Path,[source,root,out]);recordpath=out/'run-record.json';record=json.loads(recordpath.read_text())
target_label=os.environ.get('POOH_TEST_OBJECT_LABEL','').strip()
if not target_label:raise ValueError('Set POOH_TEST_OBJECT_LABEL to one unique visible object label in the fixture')
def save():recordpath.write_text(json.dumps(record,ensure_ascii=False,indent=2))
protected={str(p):hashlib.sha256(p.read_bytes()).hexdigest() for p in [source/'project.json',source/'evidence/studio/previs-stage.json',source/json.loads((source/'project.json').read_text())['model']]}
try:
 copy_project(source,root)
 with sync_playwright() as pw:
  browser=pw.chromium.launch(executable_path=os.environ['CHROMIUM_BIN'],args=['--no-sandbox','--disable-dev-shm-usage','--use-angle=swiftshader','--enable-unsafe-swiftshader'])
  page=browser.new_page(viewport={'width':1600,'height':1100});page.set_default_timeout(60000)
  page.goto(url+'/?project='+root.name,wait_until='domcontentloaded');page.wait_for_function('window.workbenchReady&&window.poohImageCanvas&&poohStage.ready()',timeout=180000)
  font=Path(os.environ.get('POOH_TEST_CJK_FONT',''));page.route('**/canvas-test-font.otf',lambda r:r.fulfill(path=str(font),content_type='font/otf') if font.is_file() else r.fulfill(status=404));page.add_style_tag(content="@font-face{font-family:CanvasTestHan;src:url('/canvas-test-font.otf')}body{--p-font:CanvasTestHan,sans-serif}button,input,select,textarea{font-family:CanvasTestHan,sans-serif!important}")
  page.evaluate("document.fonts.load('14px CanvasTestHan')")
  page.evaluate("window.poohHome?.hide();document.querySelector('.entry-continue')?.click();poohShotMode.enter()")
  page.evaluate("async()=>{const c=poohStage.doc.cameras[0];window.lookWide=poohImageCamera.frameFor({camera:c.id,t:.5});lookWide.frozen=true;await poohImageCanvas.open([lookWide]);}")
  page.locator('.ic-composer button:enabled').wait_for(timeout=600000)
  page.evaluate("""label=>{const f=lookWide,matches=f.snapshot.objects.filter(o=>o.asset_label===label);if(matches.length!==1)throw Error('Fixture object label must identify one visible object');const subject=matches[0];const target=new THREE.Vector3().fromArray(subject.center),old=new THREE.Vector3().fromArray(f.pose.position),direction=old.sub(target).normalize();const span=Math.max(...subject.max.map((v,i)=>v-subject.min[i]));const eye=target.clone().addScaledVector(direction,span*3.6);const cam=new THREE.PerspectiveCamera(35,16/9,.001,1000);cam.position.copy(eye);cam.lookAt(target);cam.updateMatrixWorld();window.lookNear=PoohImageCanvasCore.freeze({position:eye.toArray(),quaternion:cam.quaternion.toArray(),fov:35,focal:32,projection_matrix:cam.projectionMatrix.toArray()},f.time,16/9,'Object close-up');lookNear.director=true;}""",target_label)
  for name,frame,enabled in [('wide','lookWide',False),('close-baseline','lookNear',False),('close-established','lookNear',True)]:
   record['stage']='prepare '+name;save()
   task=page.evaluate("""async args=>{const f=window[args.frame];f.frozen=true;const t=await poohImageCanvasAPI.prepare(f,{strength:'strict',controls:['render','source-colour','colour-ids'],mode:'new_view',consistency:args.enabled});return t;}""",dict(frame=frame,enabled=enabled))
   row=dict(name=name,task_id=task['id'],status=task['status'],references=task['references']);record['cases'].append(row);save()
   if enabled:
    assert any(r['purpose']=='established-look' for r in task['references']), 'Missing projected established appearance'
    assert any(r['purpose']=='design-card' and r.get('person')==target_label for r in task['references']), 'Missing selected object card'
   task=page.evaluate("async id=>poohImageCanvasAPI.review(id,'Preserve the reference style and each established object design. Follow the specified camera and layout.')",task['id'])
   row.update(status=task['status'],sha256=task['plan_sha256']);record['stage']='generate '+name;save()
   page.evaluate('async t=>{await poohImageCanvasAPI.generate(t.id,t.sha);}',dict(id=task['id'],sha=task['plan_sha256']))
   task=page.evaluate('async id=>poohImageCanvasAPI.wait(id)',task['id']);row.update(status=task['status'],results=task.get('results',[]));save()
   assert task['status']=='candidate_available' and len(task['results'])==1,task.get('error',task['status'])
   if name=='wide':
    task=page.evaluate('async id=>poohImageCanvasAPI.adopt(id,0)',task['id']);row['adopted']=True;save()
   folder=root/'evidence/view-images'/task['id'];shutil.copytree(folder,out/name)
   page.evaluate('async items=>poohImageCanvas.openResults(items)',[dict(taskId=task['id'],name=name)])
   page.screenshot(path=str(out/(name+'.png')))
  record['protected_unchanged']=all(hashlib.sha256(Path(p).read_bytes()).hexdigest()==h for p,h in protected.items());assert record['protected_unchanged'];record['stage']='complete';save();browser.close()
except BaseException as e:
 record.update(status='failed',error=str(e));save();raise
