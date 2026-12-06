"""Real browser source-to-3D smoke; point at a temporary annotation-only workbench.
Requires Playwright/Chromium, --fixture-dir with scene.glb/scene.png and --video.
Does not run a model. Creates synthetic projects in the supplied test workbench.
"""
import json,urllib.request
from pathlib import Path
from playwright.sync_api import sync_playwright
import argparse
parser=argparse.ArgumentParser()
parser.add_argument('--url',default='http://127.0.0.1:8766')
parser.add_argument('--fixture-dir',type=Path,required=True)
parser.add_argument('--video',type=Path,required=True)
parser.add_argument('--screenshot',default='/tmp/pooh-source-details-browser.png')
args=parser.parse_args()
B=args.url.rstrip('/')
boot=json.load(urllib.request.urlopen(B+'/api/bootstrap'));assert not boot['execution_enabled']
TOKEN=boot['token']
def api(path,data=None,headers=None):
 req=urllib.request.Request(B+path,data=data,headers={'x-workbench-token':TOKEN,**(headers or {})})
 return json.load(urllib.request.urlopen(req))
p=api('/api/projects',(args.fixture_dir/'scene.glb').read_bytes(),{'x-filename':'detail-test.glb','x-title':'Detail interaction test'})
pid=p['id'];base='/api/projects/'+pid
ref=api(base+'/references',(args.fixture_dir/'scene.png').read_bytes(),{'x-filename':'detail.png'})
ref2=api(base+'/references',(args.fixture_dir/'scene.png').read_bytes(),{'x-filename':'second.png'})
with sync_playwright() as pw:
 browser=pw.chromium.launch(headless=True,args=['--no-sandbox','--use-angle=swiftshader','--enable-unsafe-swiftshader'])
 page=browser.new_page(viewport={'width':1440,'height':1000});errors=[]
 page.on('pageerror',lambda e:errors.append(str(e)))
 page.goto(B);page.evaluate('(id)=>localStorage.setItem("spatial-last-project",id)',pid);page.reload()
 page.wait_for_function('(id)=>state.project?.id===id&&window.workbenchReady',arg=pid)
 page.wait_for_function('document.querySelector("#source-comparison-image").naturalWidth>0')
 page.locator('#source-comparison-select').select_option(ref2['id'])
 page.locator('#source-comparison-select').select_option(ref['id'])
 def hit_position():
  return page.evaluate('''()=>{draw();const v=renderer.getViewport(new THREE.Vector4()),s=renderer.getSize(new THREE.Vector2()),r=renderer.domElement.getBoundingClientRect();for(let y=.1;y<.95;y+=.05)for(let x=.1;x<.95;x+=.05){const h=hitAt(x,y);if(h&&h.object.name.includes('Cube'))return {x:r.left+(v.x+x*v.z)/s.x*r.width,y:r.top+(s.y-v.y-v.w+y*v.w)/s.y*r.height,name:h.object.name};}throw Error('No fixture hit');}''')
 def native_drop():
  target=hit_position();bounds=page.locator('.source-detail-card canvas').bounding_box();
  if not bounds:
   print(page.evaluate('JSON.stringify({toast:document.getElementById("toast").textContent,crop:currentReferenceCrop(),preview:!!state.preview,busy:state.busy,layer:state.layer,html:document.querySelector(".source-detail-dock").outerHTML})'),flush=True);page.screenshot(path='/tmp/pooh-detail-failure.png')
  assert bounds
  page.mouse.move(bounds['x']+bounds['width']/2,bounds['y']+bounds['height']/2);page.mouse.down()
  page.mouse.move(bounds['x']+bounds['width']/2+12,bounds['y']+bounds['height']/2,steps=3)
  page.mouse.move(target['x'],target['y'],steps=20);page.mouse.up()
  page.wait_for_function('window.spatialEvidencePicks.regions().length===1')
  page.wait_for_function('document.querySelectorAll(".source-detail-pin:not([hidden])").length===1')
  return target
 page.locator('.source-detail-video-button').click()
 c=page.locator('.source-detail-overlay').bounding_box();page.mouse.move(c['x']+c['width']*.15,c['y']+c['height']*.2);page.mouse.down();page.mouse.move(c['x']+c['width']*.55,c['y']+c['height']*.75,steps=8);page.mouse.up()
 page.locator('.source-detail-card canvas').wait_for(state='visible');target=native_drop()
 assert page.locator('#reference-panel').is_hidden()

 page.locator('#instruction').fill('Use this source detail to refine the selected cube.');page.locator('#submit-feedback').click()
 page.wait_for_function('state.feedback.length===1')
 result=api(base)['feedback'][0];reg=result['mark']['reference_regions'][0]
 assert reg['reference_id']==ref['id'];assert reg['placement']['object']['name']==target['name'];assert reg['placement']['method']=='surface_hit'
 assert api(base)['project']['version']==p['version'];assert api(base)['jobs']==[]
 print('PASS real browser: photo ROI -> native drag/drop on actual mesh -> feedback saved in same project, no model run',flush=True)
 video=api(base+'/videos',args.video.read_bytes(),{'x-filename':'test.webm'})
 page.reload();page.wait_for_function('(id)=>state.project?.id===id&&window.workbenchReady',arg=pid)
 page.wait_for_function('document.querySelector("#source-video-comparison video").readyState>=2')
 page.locator('.scene-animation input[type=range]').evaluate('(el)=>{el.value="0.7";el.dispatchEvent(new Event("input"));}')
 page.wait_for_function('!document.querySelector("#source-video-comparison video").seeking')
 page.locator('.source-detail-video-button').click()
 c=page.locator('.source-detail-overlay').bounding_box();page.mouse.move(c['x']+c['width']*.2,c['y']+c['height']*.2);page.mouse.down();page.mouse.move(c['x']+c['width']*.6,c['y']+c['height']*.7,steps=8);page.mouse.up()
 page.locator('.source-detail-card canvas').wait_for(state='visible');native_drop()
 page.locator('#instruction').fill('Use the selected video detail at this time.');page.locator('#submit-feedback').click();page.wait_for_function('state.feedback.length===2')
 details=api(base);last=sorted(details['feedback'],key=lambda r:r['created_at'])[-1];reg=last['mark']['reference_regions'][0]
 assert reg['source_video']['id']==video['id'];assert abs(reg['source_video']['time_seconds']-.7)<.11
 assert reg['source_video']['timestamp_basis'] in ('presented_frame_pts','browser_current_time')
 assert reg['placement']['scene_version']==p['version'];assert reg['placement']['intent']=='refine'
 page.screenshot(path=args.screenshot)
 assert not errors,errors
 print('PASS real browser: left video freeze -> ROI capture -> native drag/drop -> source timestamp and target placement saved; no JS errors',flush=True)
 print(json.dumps({'source_time':reg['source_video']['time_seconds'],'source_basis':reg['source_video']['timestamp_basis'],'target_time':reg['placement']['scene_time_seconds'],'target':reg['placement']['object']['name']}),flush=True)
 page.locator('.source-detail-video-button').click()
 c=page.locator('.source-detail-overlay').bounding_box();page.mouse.move(c['x']+c['width']*.15,c['y']+c['height']*.2);page.mouse.down();page.mouse.move(c['x']+c['width']*.55,c['y']+c['height']*.75,steps=8);page.mouse.up()
 page.locator('.source-detail-card canvas').wait_for(state='visible')
 page.locator('#instruction').fill('Rebuild the background detail inside this image selection.')
 page.locator('#submit-feedback').click();page.wait_for_function('state.feedback.length===3')
 result=max(api(base)['feedback'],key=lambda f:f['created_at']);reg=result['mark']['reference_regions'][0]
 assert len(result['mark']['reference_regions'])==1
 assert 'placement' not in reg and reg['source_video']['id']==video['id']
 assert reg['reference_id'] in result['reference_ids'] and reg['bbox'][0]<reg['bbox'][2]
 assert page.locator('.source-detail-card').is_hidden()
 assert not api(base)['jobs'] and not errors
 print('PASS undropped video crop: bbox + original frame + timestamp saved without 3D placement; card clears only after save',flush=True)
 browser.close()
