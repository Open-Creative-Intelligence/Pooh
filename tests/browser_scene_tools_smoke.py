"""Isolated browser + Blender authoring smoke; no paid provider requests."""
import os,sys,tempfile,subprocess,time,json,urllib.request
from pathlib import Path
from playwright.sync_api import sync_playwright
root=Path(__file__).resolve().parents[1]
with tempfile.TemporaryDirectory(prefix='pooh-studio-test-') as d:
 env={**os.environ,'PYTHONPATH':str(root/'src'),'FFMPEG_BIN':os.getenv('FFMPEG_BIN','ffmpeg'),'BLENDER_BIN':os.getenv('BLENDER_BIN','blender')}
 process=subprocess.Popen([sys.executable,'-c','import sys;from pathlib import Path;import uvicorn;from spatial_harness.app.workbench import create_app;uvicorn.run(create_app(Path(sys.argv[1]),allow_execution=True),host="127.0.0.1",port=8766,log_level="error")',d],env=env,stdout=subprocess.DEVNULL,stderr=subprocess.PIPE)
 try:
  for _ in range(100):
   try:urllib.request.urlopen('http://127.0.0.1:8766/api/bootstrap');break
   except Exception:time.sleep(.1)
  with sync_playwright() as pw:
   browser=pw.chromium.launch(headless=True,args=['--no-sandbox','--use-angle=swiftshader','--enable-unsafe-swiftshader']);page=browser.new_page(viewport={'width':1480,'height':960});errors=[];page.on('pageerror',lambda e:(errors.append(str(e)),print('JS ERROR',e,flush=True)));page.on('console',lambda m:print('BROWSER',m.type,m.text,flush=True) if m.type in ('warning','error') else None);page.goto('http://127.0.0.1:8766');page.wait_for_function('window.poohSceneTools&&window.poohSplatTools')
   page.locator('#studio-tools').click();page.locator('[data-tab=build]').click();page.locator('#blank-scene').click();page.wait_for_function('state.project&&window.workbenchReady');page.locator('#add-primitive').click();page.locator('#primitive-type').select_option('floor');page.locator('#add-primitive').click()
   assert page.evaluate('window.poohSceneTools.snapshot().primitives.length')==2
   page.locator('#undo-scene').click();assert page.evaluate('window.poohSceneTools.snapshot().primitives.length')==1
   page.locator('#redo-scene').click();assert page.evaluate('window.poohSceneTools.snapshot().primitives.length')==2
   page.locator('#save-studio').click();page.wait_for_function('document.getElementById("studio-save-state").textContent.includes("已保存")')
   page.locator('[data-tab=cameras]').click();page.locator('#capture-camera').click();page.evaluate('target.x+=2;draw()');page.locator('#capture-camera').click();assert page.evaluate('window.poohSceneTools.cameras.length')==2
   page.locator('#show-cameras').check();page.locator('#path-play').click();page.wait_for_timeout(500);page.locator('#path-stop').click()
   with page.expect_download(timeout=60000) as download_event:page.locator('#path-record').click()
   exported=download_event.value;exported.save_as('/tmp/pooh-path-smoke.mp4');assert Path('/tmp/pooh-path-smoke.mp4').read_bytes()[4:8]==b'ftyp'
   page.wait_for_function('!document.getElementById("path-record").disabled')
   page.locator('[data-tab=light]').click();page.locator('#light-preset').select_option('warm');assert page.evaluate('sun.intensity')==2
   page.locator('#save-studio').click();page.wait_for_timeout(400);page.reload();page.wait_for_function('state.project&&window.workbenchReady&&window.poohSceneTools?.snapshot().primitives.length===2');assert page.evaluate('window.poohSceneTools.snapshot().primitives.length')==2;assert page.evaluate('window.poohSceneTools.cameras.length')==2
   # Independent shot rendering must not adopt/mutate the navigation camera or scene draft.
   page.wait_for_function('window.poohFilm')
   page.locator('[data-stage=shot]').click()
   first_camera=page.evaluate('poohSceneTools.cameras[0].id')
   page.locator('#film-shot-select').select_option(first_camera)
   page.evaluate('poohFilm.render(true)')
   before=page.evaluate('({shot:poohFilm.camera.matrixWorld.toArray(),draft:JSON.stringify(poohSceneTools.snapshot()),image:document.querySelector("#film-frame canvas").toDataURL(),nav:camera.matrixWorld.toArray()})')
   page.evaluate('yaw+=.8;target.x+=2;draw();poohFilm.render(true)')
   after=page.evaluate('({shot:poohFilm.camera.matrixWorld.toArray(),draft:JSON.stringify(poohSceneTools.snapshot()),image:document.querySelector("#film-frame canvas").toDataURL(),nav:camera.matrixWorld.toArray()})')
   assert before['shot']==after['shot'] and before['draft']==after['draft']
   assert before['image']==after['image'] and before['nav']!=after['nav']
   with page.expect_download() as shot_download:page.locator('#film-png').click()
   shot_download.value.save_as('/tmp/pooh-film-shot-smoke.png')
   assert Path('/tmp/pooh-film-shot-smoke.png').read_bytes()[:8]==b'\x89PNG\r\n\x1a\n'
   page.locator('#film-capture').click()
   assert page.evaluate('poohSceneTools.cameras.length')==3
   page.locator('#film-save').click()
   page.wait_for_function('document.getElementById("studio-save-state").textContent.includes("已保存")')
   page.reload();page.wait_for_function('window.poohFilm&&poohSceneTools.cameras.length===3')
   page.locator('[data-stage=output]').click()
   assert page.locator('#film-output').is_visible()
   assert page.locator('#film-downloads .screen-recording-controls').count()==1
   page.locator('[data-stage=block]').click()
   assert page.locator('#feedback-form').count()==1
   assert page.locator('#film-compose #feedback-form').is_visible()
   page.locator('[data-stage=scene]').click()
   print('PASS film phases, isolated shot camera, identical shot pixels during navigation, PNG and shot persistence')
   page.evaluate('target.set(0,1,0);yaw=.4;pitch=.3;distance=6;draw()');depth=page.evaluate('(()=>{const c=poohSceneTools.captureDepth();return {min:c.zMin,max:c.zMax,png:c.image.length}})()');assert depth['max']>=depth['min']>0,depth;print('depth',depth)
   page.evaluate('''()=>{model=new THREE.Group();const actor=new THREE.Mesh(new THREE.BoxGeometry(.3,.3,.3),new THREE.MeshStandardMaterial());actor.name='motion_fixture';model.add(actor);scene.add(model);model.animations=[new THREE.AnimationClip('walk',1,[new THREE.VectorKeyframeTrack('motion_fixture.position',[0,1],[0,2,0,1,2,0])])];assignIDs(model);state.layer='model';draw();}''')
   page.evaluate('poohSceneTools.bake()');page.wait_for_function('state.jobs.some(j=>j.status==="review"||j.status==="failed")',timeout=180000);status=page.evaluate('state.jobs.map(j=>({status:j.status,message:j.message}))');print('bake',status);assert status[0]['status']=='review',status
   page.wait_for_function('!!state.preview');print('candidate objects',page.evaluate('meshList.length'));assert page.evaluate('meshList.length')>=3;assert page.evaluate('model.animations.length')==1
   page.locator('#tools-close').click();page.screenshot(path='/tmp/pooh-studio-tools.png');# Candidate confirmation bar must not cover the entire scene.
   assert page.locator('#review-bar').bounding_box()['height']<150
   print('errors',errors);assert not errors,errors
   job=page.evaluate('state.jobs[0]');blend=Path(d)/page.evaluate('state.project.id')/'jobs'/job['id']/'branch/work/scene.blend';assert blend.is_file()
   print('PASS blank scene, primitives, undo/redo, persistence, camera path, lights, real depth, GLB export and Blender candidate')
   browser.close()
 finally:
  process.terminate();process.wait(timeout=15)
