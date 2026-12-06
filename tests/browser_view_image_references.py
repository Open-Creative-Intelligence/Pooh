"""Paired native image acceptance through the deployed UI on fresh project copies."""
# Standalone browser validation. See docs/browser-validation.md. Environment: CHROMIUM_BIN.
import json
import os
from pathlib import Path
import shutil
import sys

from playwright.sync_api import sync_playwright
from browser_view_images import copy_project, run_confirmed

SHOT = """async()=>{
 spatialSceneAnimation.pause();
 const side=await (await fetch(assetURL(state.project.model.replace(/scene\\.glb$/,'source-cameras.json')))).json();
 const frames=side.video?.frames||[];if(!frames.length)throw Error('Registered video cameras required');
 const f=frames[Math.min(frames.length-1,Math.floor(frames.length*.2))];
 const mat=new THREE.Matrix4().set(...f.camera_to_world.flat()),p=new THREE.Vector3().setFromMatrixPosition(mat),q=new THREE.Quaternion().setFromRotationMatrix(mat);
 spatialSceneAnimation.seek?.(f.time);model.updateMatrixWorld(true);
 const people=[];model.traverse(n=>{if(n.userData.pooh_actor||n.userData.pooh_pose_track||n.userData.source_track||n.userData.source_track_id)people.push(n);});
 const focus=new THREE.Box3();for(const n of people)focus.union(new THREE.Box3().setFromObject(n));
 const center=focus.isEmpty()?p.clone().add(new THREE.Vector3(0,0,-1).applyQuaternion(q)):focus.getCenter(new THREE.Vector3());
 const turn=new THREE.Quaternion().setFromAxisAngle(new THREE.Vector3(0,1,0),35*Math.PI/180);
 const eye=p.clone().sub(center).applyQuaternion(turn).add(center),next=turn.clone().multiply(q);
 poohViewImages.fromShot({position:eye.toArray(),quaternion:next.toArray(),fov:THREE.MathUtils.radToDeg(2*Math.atan(f.height/(2*f.fy)))},f.width/f.height,f.time);
 return {source_time:f.time,rotation_degrees:35,position:eye.toArray(),source_position:p.toArray()};
}"""


def exercise(url,pid,root,out,record,checkpoint,generate=True):
    with sync_playwright() as pw:
        browser=pw.chromium.launch(executable_path=os.getenv('CHROMIUM_BIN'),args=['--no-sandbox','--disable-dev-shm-usage','--use-angle=swiftshader','--enable-unsafe-swiftshader'])
        page=browser.new_page(viewport={'width':1500,'height':1100});page.set_default_timeout(180000)
        if not generate:
            page.route('**/view-images/*/plan',lambda route:route.abort())
            page.route('**/view-images/*/generate',lambda route:route.abort())
        errors=[];page.on('pageerror',lambda error:errors.append(str(error)))
        page.goto(url+'/?view_image_control=1&project='+pid,wait_until='domcontentloaded')
        page.wait_for_function("window.workbenchReady&&window.poohViewImages&&state.project?.id===new URLSearchParams(location.search).get('project')")
        page.evaluate("window.poohHome?.hide();document.querySelector('.entry-continue')?.click()")
        with page.expect_response(lambda r:r.url.endswith('/view-images') and r.request.method=='POST',timeout=300000) as response:
            record['camera']=page.evaluate(SHOT)
        if response.value.status!=201:raise RuntimeError(response.value.text()[:1000])
        task=response.value.json();record['automatic_task']=task['id'];checkpoint()
        subjects=[o for o in task['objects'] if o.get('person') or o.get('animal')]
        if not subjects:raise AssertionError('No visible person or animal in the selected test camera')
        identities={r.get('person') for r in task['references'] if r['purpose']=='identity'}
        record['automatic_identities']={'visible':[o['asset_label'] for o in subjects],'referenced':sorted(identities),'missing':[o['asset_label'] for o in subjects if o['asset_label'] not in identities]};checkpoint()
        if record['automatic_identities']['missing']:raise AssertionError('Visible subjects lack identity references')
        if len(task['plan']['images'])>5:raise AssertionError('Input budget exceeded')
        # Exercise all four source tabs and use an actual video frame as a named identity.
        page.locator('#vi-add').click();page.locator('#vi-picker').wait_for()
        for tab in ['项目图片','之前的生成图','从电脑上传','视频帧']:
            page.locator('[data-source-tab="'+tab+'"]').click()
        page.locator('#vi-picker video').evaluate('(v)=>{v.currentTime=.5;}')
        page.wait_for_function("document.querySelector('#vi-picker video')?.readyState>=2&&!document.querySelector('#vi-picker video').seeking")
        page.locator('#vi-use-frame').click()
        page.locator('#vi-picker-role').select_option('identity');page.locator('#vi-picker-who').select_option(str(subjects[0]['id']))
        page.locator('#vi-picker-note').fill('Face, fur or clothing only; keep the target layout.')
        image=page.locator('#vi-picker > div > img').last
        project=json.loads((root/'project.json').read_text());manifest=json.loads((root/project['reconstruction']).read_text())
        target=next((o for o in manifest['objects'] if o['id']==subjects[0].get('track')),None)
        if target:
            frame=min(target['frames'],key=lambda f:abs(f['time_seconds']-.5))
            if frame.get('mask'):
                from PIL import Image
                with Image.open(root/Path(project['reconstruction']).parent/frame['mask']) as mask:
                    crop=mask.getbbox();norm=[v/(mask.width if i%2==0 else mask.height) for i,v in enumerate(crop)]
                image.scroll_into_view_if_needed();rect=image.bounding_box()
                page.mouse.move(rect['x']+norm[0]*rect['width'],rect['y']+norm[1]*rect['height']);page.mouse.down()
                page.mouse.move(rect['x']+norm[2]*rect['width'],rect['y']+norm[3]*rect['height'],steps=8);page.mouse.up()
                record['manual_video_crop']=norm;checkpoint()
        page.locator('#vi-picker-use').click()
        # Upload an original source frame as an explicit palette/style reference.
        project=json.loads((root/'project.json').read_text());manifest=json.loads((root/project['reconstruction']).read_text())
        style=root/Path(project['reconstruction']).parent/manifest['frames'][0]['image']
        page.locator('#vi-add').click();page.locator('[data-source-tab="从电脑上传"]').click()
        page.locator('#vi-picker-upload').set_input_files(str(style));page.locator('#vi-picker-use:enabled').wait_for()
        page.locator('#vi-picker-role').select_option('style');page.locator('#vi-picker-note').fill('Use the palette and rendering style of this source-film frame.')
        page.locator('#vi-picker-use').click()
        # Add and remove an extra project image before freezing the chosen list.
        before=page.locator('#vi-refs > div').count()
        page.locator('#vi-add').click();page.locator('[data-source-tab="项目图片"]').click()
        page.locator('#vi-picker button').filter(has=page.locator('img')).first.click()
        page.locator('#vi-picker-role').select_option('setting');page.locator('#vi-picker-use').click()
        page.locator('#vi-refs > div').last.get_by_text('移除',exact=True).click()
        assert page.locator('#vi-refs > div').count()==before
        # Reorder references and check both optional control toggles.
        rows=page.locator('#vi-refs > div');count=rows.count()
        rows.last.get_by_text('上移',exact=True).click();rows.nth(count-2).get_by_text('下移',exact=True).click()
        for name in ['depth','skeleton']:
            check=page.locator('#vi-controls input[data-control="'+name+'"]');check.check();check.uncheck()
        page.locator('#view-image-prompt').fill('Keep this new camera exactly. Match the source-film characters, clothing, set and lighting. Do not return to the original camera.')
        with page.expect_response(lambda r:r.url.endswith('/view-images') and r.request.method=='POST',timeout=300000) as prepared:
            page.locator('#vi-review' if generate else '#prepare-view-image').click()
        if prepared.value.status!=201:raise RuntimeError(prepared.value.text()[:1000])
        task=prepared.value.json();folder=root/'evidence/view-images'/task['id']
        record['cases']=[dict(task=str(folder/'task.json'),mode='upgraded',input_images=task['plan']['images'],dropped=task.get('dropped'))];checkpoint()
        if generate:
            page.locator('#vi-confirm:enabled').wait_for(timeout=300000)
        page.locator('#scene-tools').screenshot(path=str(out/'upgraded-plan.png'))
        if generate:
            run_confirmed(page,folder,out,'upgraded',record['cases'][0],checkpoint)
            with page.expect_response(lambda r:r.url.endswith('/comparison') and r.request.method=='POST',timeout=300000) as compared:
                page.locator('#vi-comparison').click()
            if compared.value.status!=201:raise RuntimeError(compared.value.text()[:1000])
            legacy=compared.value.json();other=root/'evidence/view-images'/legacy['id']
            row=dict(task=str(other/'task.json'),mode='legacy-v2',input_images=legacy['plan']['images']);record['cases'].append(row);checkpoint()
            if legacy['status']=='ready_for_review':
                page.locator('#vi-review').click();page.locator('#vi-confirm:enabled').wait_for(timeout=300000)
            run_confirmed(page,other,out,'legacy',row,checkpoint)
        shutil.copytree(folder,out/'upgraded',dirs_exist_ok=True)
        record['browser_errors']=errors;record['ui_checks']=['four sources','video identity','uploaded style','ordering','removal','control toggles'];checkpoint()
        browser.close()


def baseline(url,pid,root,out,record,checkpoint,source_task):
    with sync_playwright() as pw:
        browser=pw.chromium.launch(executable_path=os.getenv('CHROMIUM_BIN'),args=['--no-sandbox','--disable-dev-shm-usage','--use-angle=swiftshader','--enable-unsafe-swiftshader'])
        page=browser.new_page(viewport={'width':1500,'height':1100});page.set_default_timeout(180000)
        page.goto(url+'/?view_image_control=1&project='+pid,wait_until='domcontentloaded')
        page.wait_for_function("window.workbenchReady&&window.poohViewImages&&state.project?.id===new URLSearchParams(location.search).get('project')")
        page.evaluate("window.poohHome?.hide();document.querySelector('.entry-continue')?.click();poohSceneTools.page('images');poohViewImages.refresh();")
        button=page.locator('[data-job-id="'+source_task+'"] #vi-comparison')
        with page.expect_response(lambda r:r.url.endswith('/comparison') and r.request.method=='POST',timeout=300000) as response:button.click()
        if response.value.status!=201:raise RuntimeError(response.value.text()[:1000])
        task=response.value.json();folder=root/'evidence/view-images'/task['id']
        row=dict(task=str(folder/'task.json'),mode='legacy-v2',input_images=task['plan']['images'])
        record['cases']=[row];checkpoint()
        if task['status']=='ready_for_review':
            page.locator('#vi-review').click();page.locator('#vi-confirm:enabled').wait_for(timeout=300000)
        run_confirmed(page,folder,out,'legacy',row,checkpoint)
        browser.close()


if __name__=='__main__':
    url,source,target,dest=sys.argv[1:5];out=Path(dest);path=out/'run-record.json';record=json.loads(path.read_text())
    def checkpoint():
        tmp=out/'browser-record.tmp';tmp.write_text(json.dumps(record,ensure_ascii=False,indent=2));tmp.replace(path)
    try:
        import hashlib
        original=Path(source)
        project=json.loads((original/'project.json').read_text())
        tracked=[original/'project.json',original/project['model'],original/project['reconstruction']]
        hashes={str(p):hashlib.sha256(p.read_bytes()).hexdigest() for p in tracked}
        record['original_hashes_before']=hashes;checkpoint()
        if '--baseline-task' in sys.argv:
            baseline(url,Path(target).name,Path(target),out,record,checkpoint,sys.argv[sys.argv.index('--baseline-task')+1])
        else:
            copy_project(Path(source),Path(target))
            exercise(url,Path(target).name,Path(target),out,record,checkpoint,generate='--offline' not in sys.argv[5:])
        record['original_hashes_after']={str(p):hashlib.sha256(p.read_bytes()).hexdigest() for p in tracked}
        record['original_unchanged']=record['original_hashes_after']==hashes;checkpoint()
        assert record['original_unchanged'],'Original project changed during validation'
    except BaseException as exc:
        record.update(error=str(exc));checkpoint();raise
