"""Real snapshot/picker UI, mocked review/generation/adoption, on an independent project copy."""
# Standalone browser validation. See docs/browser-validation.md. Environment: CHROMIUM_BIN, POOH_TEST_CJK_FONT.
import hashlib,json,os,sys,shutil,copy
from pathlib import Path
from playwright.sync_api import sync_playwright
from browser_view_images import copy_project

def exercise(url,source,root,out,record,save):
    protected={str(p):hashlib.sha256(p.read_bytes()).hexdigest() for p in [source/'project.json',source/json.loads((source/'project.json').read_text())['model']]}
    copy_project(source,root)
    # A pre-existing candidate is a display fixture only, not a newly generated or adopted output.
    candidate=next(source.glob('evidence/view-images/*/result-*.png'))
    fixture='evidence/view-images/'+'f'*32+'/result-'+'e'*32+'.png';(root/fixture).parent.mkdir(parents=True,exist_ok=True);shutil.copy2(candidate,root/fixture)
    record['fixture']=dict(source=str(candidate),path=fixture,kind='existing image displayed by browser-only result mock');save()
    with sync_playwright() as pw:
        browser=pw.chromium.launch(executable_path=os.environ['CHROMIUM_BIN'],args=['--no-sandbox','--disable-dev-shm-usage','--use-angle=swiftshader','--enable-unsafe-swiftshader'])
        page=browser.new_page(viewport={'width':1540,'height':1080});page.set_default_timeout(45000)
        errors=[];page.on('pageerror',lambda e:errors.append(str(e)));tasks={};calls=[];snapshots=[]
        def routing(route):
            req=route.request;path=req.url.split('?')[0];parts=path.split('/');method=req.method
            if method=='POST' and parts[-1]=='plan':
                jid=parts[-2];task=json.loads((root/'evidence/view-images'/jid/'task.json').read_text());task.update(status='reviewed',plan_sha256=hashlib.sha256(jid.encode()).hexdigest());task['plan']['review']={'zh':'浏览器测试替身：保留机位、站位与当前时刻表情。此核对不会调用模型。','en':'Browser test double: retain the frozen camera, layout and current-time expression. No model call.'};tasks[jid]=task;calls.append(['review',jid]);route.fulfill(json=task);return
            if method=='POST' and parts[-1]=='generate':
                jid=parts[-2];task=tasks[jid];assert req.post_data_json['plan_sha256']==task['plan_sha256'];calls.append(['generate',jid]);task.update(status='candidate_available',results=[dict(path=fixture,accepted=False,checks={})]);route.fulfill(json=task);return
            if method=='POST' and parts[-1]=='adopt':
                jid=parts[-2];tasks[jid]['results'][0]['accepted']=True;calls.append(['adopt',jid]);route.fulfill(json=tasks[jid]);return
            if method=='GET' and parts[-1]=='view-images':
                response=route.fetch();data=response.json();data['jobs']=[j for j in data['jobs'] if j['id'] not in tasks]+list(tasks.values());route.fulfill(response=response,json=data);return
            if method=='POST' and parts[-1]=='view-images':snapshots.append(req.post_data_json)
            route.continue_()
        font=Path(os.environ.get('POOH_TEST_CJK_FONT',''))
        page.route('**/canvas-test-font.otf',lambda r:r.fulfill(path=str(font),content_type='font/otf') if font.is_file() else r.fulfill(status=404))
        page.route('**/view-images**',routing);page.route('**/view-images/**',routing)
        try:
            page.goto(url+'/?project='+root.name,wait_until='domcontentloaded');page.wait_for_function("window.workbenchReady&&window.poohImageCanvas&&window.poohImagePins&&state.project?.id===new URLSearchParams(location.search).get('project')",timeout=180000)
            page.add_style_tag(content="@font-face{font-family:CanvasTestHan;src:url('/canvas-test-font.otf')}body{--p-font:CanvasTestHan,sans-serif}button,input,select,textarea{font-family:CanvasTestHan,sans-serif!important}")
            page.evaluate("document.fonts.load('14px CanvasTestHan')")
            page.evaluate("window.poohHome?.hide();document.querySelector('.entry-continue')?.click()")
            page.evaluate("()=>{const e=document.createElement('div');e.textContent='浏览器验收 · 结果为测试替身';e.style.cssText='position:fixed;right:16px;bottom:105px;z-index:1100;background:#182332;color:#b8d8ff;border:1px solid #456;padding:6px 10px;border-radius:6px;font:11px CanvasTestHan,sans-serif';document.body.append(e);}")
            record['stage']='open canvas';save()
            page.evaluate("()=>{document.getElementById('toolbar-image').addEventListener('click',()=>{const picture=poohShotMode.picture(),view=picture?.three||camera;window.canvasBefore={position:view.position.toArray(),quaternion:view.quaternion.toArray(),time:picture?.t??spatialSceneAnimation.state()?.clip_time_seconds??0};},{capture:true,once:true});}")
            page.locator('#toolbar-image').click();page.locator('.ic-composer button:enabled').wait_for(timeout=300000)
            before=page.evaluate('window.canvasBefore')
            assert page.locator('#image-canvas').is_visible()
            actual=page.evaluate('poohImageCanvas.frames()[0]');assert all(abs(a-b)<1e-6 for a,b in zip(actual['pose']['position'],before['position'])),(actual['pose']['position'],before['position']);assert abs(actual['time']-before['time'])<.002
            record['stage']='video picker';save()
            # Video picker, exact frozen source frame, then ordinary reference edit route.
            page.locator('.ic-add').click();page.locator('#vi-use-frame').wait_for();page.wait_for_function("document.querySelector('#vi-picker video')?.readyState>=2")
            page.locator('#vi-use-frame').click();page.locator('#vi-picker-role').select_option('style');page.locator('#vi-picker-use').click()
            assert page.evaluate("poohImageCanvas.references().some(r=>r.manual&&r.source.video_id)")
            record['stage']='reference wiring';save()
            # Disconnect a wire and reorder a reference; submitted list must match both operations.
            page.locator('.ic-wires path[role=button]').first.focus();page.locator('.ic-wires path[role=button]').first.press('Enter')
            disconnected=page.evaluate("poohImageCanvas.references().find(r=>r.connected===false).id")
            cards=page.locator('.ic-reference');count=cards.count()
            if count>1:cards.last.drag_to(cards.nth(1),force=True)
            page.locator('.ic-shutter').click();frozen=page.evaluate('JSON.parse(JSON.stringify(poohImageCanvas.frames()[0].pose))')
            finder=page.locator('.ic-finder canvas');box=finder.bounding_box();page.mouse.move(box['x']+40,box['y']+30);page.mouse.down();page.mouse.move(box['x']+90,box['y']+55);page.mouse.up();assert page.evaluate('poohImageCanvas.frames()[0].pose')==frozen
            expected=page.evaluate("PoohImageCanvasCore.forFrame(poohImageCanvas.references(),poohImageCanvas.frames()[0].id).map(r=>r.source)")
            record['stage']='prepare plan';save()
            page.locator('.ic-composer textarea').fill('傍晚的光，保留此刻表情');page.locator('.ic-composer button').click();page.locator('.ic-plan').wait_for(timeout=300000)
            assert not any(c[0]=='generate' for c in calls)
            sent=snapshots[-1];assert len(sent['references'])==len(expected)
            assert [dict((k,v) for k,v in r.items() if k in ('task_id','index','video_id','time_seconds','upload','name','reference_id','sample_index','result_index')) for r in sent['references']]==expected
            assert sent['camera']['position']==frozen['position'];assert abs(sent['camera']['time_seconds']-actual['time'])<.002
            page.screenshot(path=str(out/'plan-bubble.png'))
            page.get_by_role('button',name='确认出图',exact=True).click();page.locator('.ic-result').first.wait_for();page.screenshot(path=str(out/'desktop.png'))
            page.locator('.ic-result').last.hover();page.get_by_role('button',name='放大对比',exact=True).last.click();page.screenshot(path=str(out/'comparison.png'));page.locator('.ic-dialog header button').click()
            page.locator('.ic-result').last.hover();page.get_by_role('button',name='采用',exact=True).last.click();page.wait_for_function("document.querySelector('.ic-result.is-adopted')")
            oldcount=page.evaluate('poohImageCanvas.references().length');page.locator('.ic-result').last.hover();page.get_by_role('button',name='作为参考图',exact=True).last.click();assert page.evaluate('poohImageCanvas.references().length')==oldcount+1
            page.set_viewport_size({'width':390,'height':844});page.screenshot(path=str(out/'narrow.png'),full_page=True);page.set_viewport_size({'width':1540,'height':1080})
            # A browser-only mock result has no server-side result record. Remove that test reference before real batch snapshots.
            page.locator('.ic-reference').last.hover();page.locator('.ic-reference').last.get_by_role('button',name='删除参考图',exact=True).click()
            assert page.evaluate('poohImageCanvas.references().length')==oldcount
            record['cases'].append(dict(single_frame='passed',references=len(expected),disconnected=disconnected,snapshot_camera=sent['camera'],calls=calls.copy()));save()
            record['stage']='batch pins';save()
            # Three director cameras, including one not present in the film, with undoable pins.
            page.evaluate("""()=>{poohImageCanvas.close();poohShotMode.enter();const p=camera.position.clone(),q=camera.quaternion.clone(),target=p.clone().add(new THREE.Vector3(0,0,-2).applyQuaternion(q));poohStage.edit(()=>{poohStage.doc.cameras=Array.from({length:3},(_,i)=>({id:'canvas-shot-'+i,name:'验收镜头 '+(i+1),follow:null,keys:[{id:'key-'+i,name:'',t:0,position:p.clone().add(new THREE.Vector3(i*.15,0,0)).toArray(),target:target.toArray(),focal:35,ease:'smooth',roll:0}]}));poohStage.doc.cuts=[{t:0,camera:'canvas-shot-0'},{t:2,camera:'canvas-shot-1'}];poohStage.doc.image_frames=[];poohStage.doc.image_covers={};});for(let i=0;i<3;i++)poohImagePins.add('canvas-shot-'+i,.2+i*.2);} """)
            assert page.evaluate('poohImagePins.selected().length')==3
            page.evaluate('poohStage.undo()');assert page.evaluate('poohImagePins.selected().length')==2
            page.evaluate("poohImagePins.add('canvas-shot-2',.6)")
            # Save is real and uses the unchanged director-document endpoint.
            page.evaluate('poohStage.save()');page.locator('.ic-pins-summary button').click();page.locator('.ic-composer button:enabled').wait_for(timeout=300000)
            assert page.locator('.ic-frame-list').is_visible()
            page.get_by_role('button',name='画布',exact=True).click()
            assert page.locator('.ic-camera').count()==3
            batch=page.evaluate('poohImageCanvas.frames().map(f=>({position:f.pose.position,time:f.time,camera:f.cameraId,frozen:f.frozen}))');assert [f['time'] for f in batch]==[.2,.4,.6];assert all(f['frozen'] for f in batch)
            page.locator('.ic-composer textarea').fill('三个机位共享光线与风格');page.locator('.ic-composer button').click();page.wait_for_function("poohImageCanvas.frames().every(f=>['reviewed','failed'].includes(f.status))",timeout=600000);states=page.evaluate("poohImageCanvas.frames().map(f=>({status:f.status,error:f.error}))");assert all(f['status']=='reviewed' for f in states),states;count_before=sum(c[0]=='generate' for c in calls)
            page.get_by_role('button',name='确认出图',exact=True).click();page.wait_for_function("poohImageCanvas.frames().every(f=>f.status==='candidate_available')",timeout=300000)
            assert sum(c[0]=='generate' for c in calls)==count_before+3
            page.get_by_role('button',name='分镜表',exact=True).click();page.screenshot(path=str(out/'storyboard.png'))
            with page.expect_download() as download:page.get_by_role('button',name='导出分镜表 PNG',exact=True).click()
            download.value.save_as(str(out/'storyboard-export.png'))
            page.get_by_role('button',name='设为镜头封面',exact=True).first.click()
            record['cases'].append(dict(batch='passed',frames=batch,calls=calls[count_before:]));record['screenshots']=[str(out/f) for f in ['desktop.png','narrow.png','plan-bubble.png','comparison.png','storyboard.png','storyboard-export.png']]
            record['browser_errors']=errors
            assert not errors,errors
            record['protected_unchanged']=all(hashlib.sha256(Path(p).read_bytes()).hexdigest()==h for p,h in protected.items());assert record['protected_unchanged']
            save()
        except BaseException:
            page.screenshot(path=str(out/'failure.png'));record['browser_errors']=errors;save();raise
        finally:browser.close()

if __name__=='__main__':
    url,source,root,out=sys.argv[1:];source,root,out=map(Path,[source,root,out]);path=out/'run-record.json';record=json.loads(path.read_text())
    def save():path.write_text(json.dumps(record,ensure_ascii=False,indent=2))
    try:exercise(url,source,root,out,record,save)
    except BaseException as e:record.update(status='failed',error=str(e) or type(e).__name__);save();raise
