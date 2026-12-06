"""Real deployed timeline events; no model calls, project changes only on a copy."""
# Standalone browser validation. See docs/browser-validation.md. Environment: CHROMIUM_BIN.
import hashlib,json,os,sys
from pathlib import Path
from playwright.sync_api import sync_playwright
from browser_view_images import copy_project
url,source,root,out=sys.argv[1:];source,root,out=map(Path,[source,root,out]);path=out/'run-record.json';record=json.loads(path.read_text());record['generation']='none; timeline navigation only'
def save():path.write_text(json.dumps(record,ensure_ascii=False,indent=2))
protected={str(p):hashlib.sha256(p.read_bytes()).hexdigest() for p in [source/'project.json',source/'evidence/studio/previs-stage.json']}
try:
 copy_project(source,root)
 with sync_playwright() as pw:
  browser=pw.chromium.launch(executable_path=os.environ['CHROMIUM_BIN'],args=['--no-sandbox','--disable-dev-shm-usage','--use-angle=swiftshader','--enable-unsafe-swiftshader'])
  page=browser.new_page(viewport={'width':1500,'height':1100});page.set_default_timeout(180000)
  page.goto(url+'/?project='+root.name,wait_until='domcontentloaded');page.wait_for_function('window.workbenchReady&&window.poohCuts&&poohStage.ready()')
  page.evaluate("window.poohHome?.hide();document.querySelector('.entry-continue')?.click();poohShotMode.enter();document.body.classList.add('director-simple');poohStage.doc.cuts=[{t:0,camera:poohStage.doc.cameras[0].id},{t:5,camera:poohStage.doc.cameras[1].id}];poohStage.doc.length=10;poohCuts.refresh();")
  page.locator('#cut-track').wait_for();page.wait_for_function('document.querySelectorAll(".cut-block").length===2')
  for film in [False,True]:
   page.evaluate('v=>{poohShotMode.setActive(poohStage.doc.cameras[0].id);poohShotMode.setFilm(v);poohShotMode.seek(0)}',film)
   before=page.evaluate('({info:poohShotMode.info(),active:poohShotMode.activeCamera()})')
   for selector in ['.cut-ruler','.cut-sound','.cut-film .cut-block:nth-child(2)']:
    target=page.locator(selector)
    # The still-image project has no audio, so exercise the same bubbling path
    # through the waveform canvas without adding synthetic project media.
    if selector=='.cut-sound':page.evaluate("document.querySelector('.cut-sound').hidden=false")
    box=page.locator('.cut-body').bounding_box();point=dict(clientX=box['x']+box['width']*.7,clientY=box['y']+10,pointerId=7,button=0,bubbles=True)
    target.dispatch_event('pointerdown',point);target.dispatch_event('pointermove',dict(point,clientX=box['x']+box['width']*.75));target.dispatch_event('pointerup',point)
    after=page.evaluate('({info:poohShotMode.info(),active:poohShotMode.activeCamera()})')
    assert after['info']['film']==before['info']['film'],(selector,before,after)
    assert after['info']['lookThrough']==before['info']['lookThrough'] and after['active']==before['active']
    assert after['info']['t']>5
    record['cases'].append(dict(film=film,target=selector,before=before,after=after));save()
  record['protected_unchanged']=all(hashlib.sha256(Path(p).read_bytes()).hexdigest()==h for p,h in protected.items());assert record['protected_unchanged'];save();browser.close()
except BaseException as e:record.update(error=str(e));save();raise
