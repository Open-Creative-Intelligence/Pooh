"""Real quick-edit routes on a fresh copy; two native calls only with --native."""
# Standalone browser validation. See docs/browser-validation.md. Environment: CHROMIUM_BIN, POOH_TEST_CJK_FONT.
import hashlib,json,os,sys,shutil,time
from pathlib import Path
import numpy as np
from PIL import Image
from playwright.sync_api import sync_playwright
from browser_view_images import copy_project
from spatial_harness.scene.view_image_scene import read_ids
url,source,root,out=sys.argv[1:5];native='--native' in sys.argv;source,root,out=map(Path,[source,root,out]);rp=out/'run-record.json';record=json.loads(rp.read_text());record['generation']='two native local edits; no adoption' if native else 'browser doubles; no model calls'
target_label=os.environ.get('POOH_TEST_OBJECT_LABEL','').strip()
person_label=os.environ.get('POOH_TEST_PERSON_LABEL','').strip()
if not target_label or (native and not person_label):raise ValueError('Set POOH_TEST_OBJECT_LABEL and, for native expression edits, POOH_TEST_PERSON_LABEL')
def save():rp.write_text(json.dumps(record,ensure_ascii=False,indent=2))
protected={str(p):hashlib.sha256(p.read_bytes()).hexdigest() for p in source.rglob('task.json')}
protected.update({str(p):hashlib.sha256(p.read_bytes()).hexdigest() for p in [source/'project.json',source/'evidence/studio/previs-stage.json',source/json.loads((source/'project.json').read_text())['model']]})
try:
 if not record.get('resume'):
  copy_project(source,root);shutil.copytree(source/'evidence/view-images',root/'evidence/view-images',dirs_exist_ok=True)
 for p in (root/'evidence/view-images').glob('*/task.json'):
  if not record.get('resume'):
   t=json.loads(p.read_text());t['project_id']=root.name;p.write_text(json.dumps(t,ensure_ascii=False))
 tasks=[json.loads(p.read_text()) for p in (root/'evidence/view-images').glob('*/task.json')];tasks=[t for t in tasks if t.get('results')]
 wide=max(tasks,key=lambda t:len(t.get('objects',[])));close=min((t for t in tasks if not any(r['purpose']=='design-card' for r in t.get('references',[]))),key=lambda t:len(t.get('objects',[])))
 with sync_playwright() as pw:
  browser=pw.chromium.launch(executable_path=os.environ['CHROMIUM_BIN'],args=['--no-sandbox','--disable-dev-shm-usage','--use-angle=swiftshader','--enable-unsafe-swiftshader'])
  page=browser.new_page(viewport={'width':1500,'height':1100});page.set_default_timeout(60000);errors=[];page.on('pageerror',lambda e:errors.append(str(e)));virtual={};calls=[]
  def routing(route):
   req=route.request;parts=req.url.split('?')[0].split('/');method=req.method
   if method=='POST' and parts[-1] in ('plan','generate'):calls.append(parts[-1])
   if method=='POST' and parts[-1]=='view-images':calls.append('snapshot')
   if not native and method=='POST' and parts[-1]=='quick-edit':
    payload=req.post_data_json;payload['submit']=False;response=route.fetch(post_data=json.dumps(payload),headers={**req.headers,'content-type':'application/json'});t=response.json()
    if response.status>=400:route.fulfill(response=response);return
    parent=next(x for x in tasks if x['id']==close['id']);t.update(status='candidate_available',results=[dict(parent['results'][0],accepted=False)]);virtual[t['id']]=t;route.fulfill(response=response,json=t);return
   if not native and method=='GET' and parts[-1]=='view-images':
    response=route.fetch();data=response.json();data['jobs']=[t for t in data['jobs'] if t['id'] not in virtual]+list(virtual.values());route.fulfill(response=response,json=data);return
   route.continue_()
  page.add_init_script("localStorage.setItem('pooh-lang','en')");page.route('**/view-images**',routing);page.route('**/view-images/**',routing)
  font=Path(os.environ.get('POOH_TEST_CJK_FONT',''));page.route('**/canvas-test-font.otf',lambda r:r.fulfill(path=str(font),content_type='font/otf') if font.is_file() else r.fulfill(status=404))
  page.goto(url+'/?project='+root.name,wait_until='domcontentloaded');page.wait_for_function('window.workbenchReady&&window.poohImageEdit&&window.poohImageCanvas',timeout=180000)
  page.add_style_tag(content="@font-face{font-family:CanvasTestHan;src:url('/canvas-test-font.otf')}body{--p-font:CanvasTestHan,sans-serif}button,input,select,textarea,dialog{font-family:CanvasTestHan,sans-serif!important}");page.evaluate("document.fonts.load('14px CanvasTestHan')")
  page.evaluate("window.poohHome?.hide();document.querySelector('.entry-continue')?.click()")
  if not native:page.evaluate("()=>{const b=document.createElement('div');b.textContent='Browser validation: simulated result';b.style='position:fixed;top:0;right:0;z-index:99999;background:#253244;color:white';document.body.append(b);}")
  for name,parent,tag,note in [('object',close,'Change colour','Change only the selected object to teal; preserve its shape, material, style and surroundings.'),('expression',wide,'Change expression','Make the selected person look more surprised; preserve identity, clothing, pose, style and surroundings.')]:
   if not native and name=='expression':break
   if any(c['name']==name and c['status']=='candidate_available' for c in record['cases']):continue
   record['stage']='open '+name;save();page.evaluate('async t=>poohImageEdit.open({j:t,r:t.results[0],index:0})',parent)
   overlay=page.locator('.vi-edit .ve-stage canvas').nth(1);overlay.wait_for();page.get_by_role('button',name='Object O',exact=True).click()
   ids=read_ids(root/'evidence/view-images'/parent['id']/'ids.png');matches=[o for o in parent['objects'] if o['asset_label']==(target_label if name=='object' else person_label)];assert len(matches)==1, 'Fixture label must identify one object';obj=matches[0]
   ys,xs=np.where(ids==obj['id']);assert len(xs), 'Fixture object has no visible mask';idx=len(xs)//2;box=overlay.bounding_box();overlay.click(position={'x':(float(xs[idx])+.5)/ids.shape[1]*box['width'],'y':(float(ys[idx])+.5)/ids.shape[0]*box['height']})
   page.get_by_role('button',name=tag,exact=True).click();page.locator('.vi-edit textarea').fill(note)
   page.screenshot(path=str(out/(name+'-mask.png')))
   before=set(p.parent.name for p in (root/'evidence/view-images').glob('*/task.json'));started=time.monotonic();record['stage']='generate '+name;save()
   with page.expect_response(lambda r:r.url.endswith('/quick-edit') and r.request.method=='POST',timeout=180000) as response:page.get_by_role('button',name='Quick regenerate',exact=True).click()
   task=response.value.json();assert response.value.status in (200,201,202),task
   row=dict(name=name,parent=parent['id'],task_id=task['id'],submitted_at=time.time(),status=task['status']);record['cases'].append(row);save()
   assert task['id'] not in before
   page.wait_for_function("document.querySelector('.vi-edit output')?.textContent.startsWith('Edit complete')",timeout=1200000)
   task=json.loads((root/'evidence/view-images'/task['id']/'task.json').read_text()) if native else virtual[task['id']]
   row.update(status=task['status'],elapsed_seconds=time.monotonic()-started,results=task['results']);save()
   assert task['status']=='candidate_available' and not any(r.get('accepted') for r in task['results'])
   shutil.copytree(root/'evidence/view-images'/task['id'],out/name,dirs_exist_ok=True);page.screenshot(path=str(out/(name+'-after.png')))
   if not native:
    page.get_by_role('button',name='v1',exact=True).click();page.get_by_role('button',name='Another variant',exact=True).click();page.get_by_role('button',name='v3',exact=True).wait_for(timeout=180000)
   page.locator('.vi-edit header').get_by_role('button',name='Close',exact=True).click()
  assert not calls,('Unexpected snapshot or model review',calls)
  record.update(protected_unchanged=all(hashlib.sha256(Path(p).read_bytes()).hexdigest()==sha for p,sha in protected.items()),browser_errors=errors,unexpected_calls=calls);assert record['protected_unchanged'] and not errors;save();browser.close()
except BaseException as exc:record.update(status='failed',error=str(exc));save();raise
