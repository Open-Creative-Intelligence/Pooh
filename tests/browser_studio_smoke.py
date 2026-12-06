"""Real Chromium smoke against a temporary annotation-only workbench; no paid calls."""
import json,urllib.request
from pathlib import Path
from playwright.sync_api import sync_playwright
import argparse
parser=argparse.ArgumentParser()
parser.add_argument('--url',default='http://127.0.0.1:8766')
parser.add_argument('--model',required=True)
parser.add_argument('--image',required=True)
args=parser.parse_args()
B=args.url.rstrip('/')
b=json.load(urllib.request.urlopen(B+'/api/bootstrap'));assert not b['execution_enabled']
def api(path,data=None,headers=None):
 return json.load(urllib.request.urlopen(urllib.request.Request(B+path,data=data,headers={'x-workbench-token':b['token'],**(headers or {})})))
project=api('/api/projects',Path(args.model).read_bytes(),{'x-filename':'hallway.glb','x-title':'Hallway · Studio preview'})
pid=project['id']
api('/api/projects/'+pid+'/references',Path(args.image).read_bytes(),{'x-filename':'hallway-reference.jpg'})
with sync_playwright() as pw:
 browser=pw.chromium.launch(headless=True,args=['--no-sandbox','--use-angle=swiftshader','--enable-unsafe-swiftshader'])
 page=browser.new_page(viewport={'width':1440,'height':960});errors=[];page.on('pageerror',lambda e:errors.append(str(e)))
 page.goto(B);page.evaluate('(id)=>localStorage.setItem("spatial-last-project",id)',pid);page.reload();page.wait_for_function('(id)=>state.project?.id===id&&window.workbenchReady',arg=pid,timeout=60000)
 page.wait_for_timeout(1000)
 page.screenshot(path='/tmp/pooh-studio-home.png')
 print('ready',page.evaluate('({width:viewport.clientWidth,mode:state.mode,source:document.body.classList.contains("source-open"),camera:camera.position.toArray()})'))
 assert not page.locator('.right-panel').is_visible()
 assert not page.locator('#source-video-comparison').is_visible()
 page.locator('[data-mode=fly]').click()
 canvas=page.locator('#viewport > canvas').first;box=canvas.bounding_box();x=box['width']*.5;y=box['y']+box['height']*.5
 before=page.evaluate('camera.position.toArray()');page.mouse.move(x,y);page.mouse.down();page.mouse.move(x+80,y+20,steps=8);page.mouse.up();page.wait_for_timeout(200)
 after=page.evaluate('camera.position.toArray()');assert max(abs(a-b) for a,b in zip(before,after))<.001,(before,after)
 canvas.focus();page.keyboard.down('w');page.wait_for_timeout(250);page.keyboard.up('w');assert before!=page.evaluate('camera.position.toArray()')
 page.locator('#studio-source').click();assert page.locator('#source-video-comparison').is_visible()
 page.locator('#studio-edit').click();assert page.locator('.right-panel').is_visible()
 page.locator('#instruction').fill('test typing does not move camera');before=page.evaluate('camera.position.toArray()');page.keyboard.type('wasd');page.wait_for_timeout(100);assert before==page.evaluate('camera.position.toArray()')
 page.screenshot(path='/tmp/pooh-studio-edit.png')
 page.keyboard.press('Escape');page.locator('#studio-layers').click();assert page.locator('.left-panel').is_visible();page.keyboard.press('Escape')
 page.locator('#studio-file summary').click();assert page.locator('#export').is_visible()
 page.screenshot(path='/tmp/pooh-studio-files.png')
 # In a paired view a model's projected position must hit its original surface.
 page.keyboard.press('Escape');page.evaluate('fit();draw()')
 checks=page.evaluate('''()=>{const samples=[];for(const obj of meshList){const center=new THREE.Box3().setFromObject(obj).getCenter(new THREE.Vector3());const p=pointToScreen(center);const hit=screenHit(...p);if(hit)samples.push(hit.object.name);}return samples.length;}''')
 assert checks>0,'Paired-view object selection failed'
 assert not api('/api/projects/'+pid)['jobs'],'Navigation must not invoke models'
 page.set_viewport_size({'width':820,'height':720});page.wait_for_timeout(100)
 assert page.locator('#studio-edit').is_visible()
 print('errors',errors);assert not errors,errors
 print('PASS immersive default, fly turn/translation, source toggle, editor typing, layers, file menu; no model execution')
 browser.close()
