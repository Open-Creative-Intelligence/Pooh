"""Real UI, same frozen shot and one close detail shot, no automatic image retries."""
# Standalone browser validation. See docs/browser-validation.md. Environment: CHROMIUM_BIN.
import hashlib,json,math,os,shutil,sys
from pathlib import Path
from playwright.sync_api import sync_playwright
from browser_view_images import run_confirmed


def run(url,root,source,out,record,checkpoint):
    old=json.loads(source.read_text());camera=old['camera'];pid=root.name
    hashes={str(p):hashlib.sha256(p.read_bytes()).hexdigest() for p in [root/'project.json',root/old['scene']['path'],source]}
    record['protected_hashes_before']=hashes;checkpoint()
    with sync_playwright() as pw:
        browser=pw.chromium.launch(executable_path=os.environ['CHROMIUM_BIN'],args=['--no-sandbox','--disable-dev-shm-usage','--use-angle=swiftshader','--enable-unsafe-swiftshader'])
        page=browser.new_page(viewport={'width':1500,'height':1100});page.set_default_timeout(180000)
        if record['offline']:
            page.route('**/view-images/*/plan',lambda r:r.abort());page.route('**/view-images/*/generate',lambda r:r.abort())
        page.goto(url+'/?view_image_control=1&project='+pid,wait_until='domcontentloaded')
        page.wait_for_function("window.workbenchReady&&window.poohViewImages&&state.project?.id===new URLSearchParams(location.search).get('project')")
        page.evaluate("window.poohHome?.hide();document.querySelector('.entry-continue')?.click()")
        subjects=[o for o in old['objects'] if o.get('person') or o.get('animal')]
        subject=next((o for o in reversed(subjects) if o.get('animal')),min(subjects,key=lambda o:o.get('bbox_percent',[0,100])[1]))
        render_hashes={}
        for shot in record['shots']:
            with page.expect_response(lambda r:r.url.endswith('/view-images') and r.request.method=='POST',timeout=300000):
                page.evaluate("""({c,shot,label})=>{
                    spatialSceneAnimation.pause();spatialSceneAnimation.seek?.(c.time_seconds);model.updateMatrixWorld(true);
                    const p=new THREE.Vector3().fromArray(c.position),q=new THREE.Quaternion().fromArray(c.quaternion);
                    let fov=THREE.MathUtils.radToDeg(2*Math.atan(1/c.projection_matrix[5]));
                    if(shot==='detail'){
                        spatialSceneAnimation.pause();spatialSceneAnimation.seek?.(c.time_seconds);model.updateMatrixWorld(true);
                        let target;model.traverse(n=>{if(n.userData.asset_label===label)target=n;});
                        if(!target)throw Error('Detail-shot subject missing');
                        const head=new THREE.Box3();target.traverse(n=>{if(n.isMesh&&/(?:^|[_.])(head|face|ear|eye|brow|mouth|muzzle|chin|nose)(?:[_.]|$)/i.test(n.userData.name||n.name))head.union(new THREE.Box3().setFromObject(n));});
                        const box=head.isEmpty()?new THREE.Box3().setFromObject(target):head,focus=box.getCenter(new THREE.Vector3());
                        const cam=new THREE.PerspectiveCamera();cam.position.copy(p);cam.lookAt(focus);q.copy(cam.quaternion);fov*=.7;
                    }
                    poohViewImages.fromShot({position:p.toArray(),quaternion:q.toArray(),fov,...(shot==='original'?{projection_matrix:c.projection_matrix}:{})},c.width/c.height,c.time_seconds);
                }""",dict(c=camera,shot=shot,label=subject['asset_label']))
            for strength in record['strengths']:
                page.locator('#vi-mode').select_option('new_view') if page.locator('#vi-mode').input_value()!='new_view' else None
                # Mode selection may launch a preparation; wait until its busy lock clears.
                page.locator('#vi-strength:enabled').wait_for()
                page.locator('#vi-strength').select_option(strength)
                with page.expect_response(lambda r:r.url.endswith('/view-images') and r.request.method=='POST',timeout=300000) as response:
                    page.locator('#prepare-view-image').click()
                if response.value.status!=201:raise RuntimeError(response.value.text()[:1000])
                task=response.value.json();folder=root/'evidence/view-images'/task['id'];case_name=shot+'-'+strength
                row=dict(task=str(folder/'task.json'),mode=strength,shot=shot,folder=case_name,camera=task['camera'],status='prepared',input_images=task['plan']['images'])
                raw_hash=hashlib.sha256((folder/'render.png').read_bytes()).hexdigest()
                row['raw_render_sha256']=raw_hash
                if shot in render_hashes:assert render_hashes[shot]==raw_hash,'White model changed between strength cases'
                render_hashes[shot]=raw_hash
                if shot=='original':row['source_render_equal']=raw_hash==hashlib.sha256((source.parent/'render.png').read_bytes()).hexdigest()
                record['cases'].append(row);checkpoint()
                assert task['layout_strength']==strength
                assert len(task['plan']['logical_images'])<=10 and len(task['plan']['images'])<=5
                roles=[i['role'] for i in task['plan']['logical_images']]
                if strength=='loose':assert 'render' not in roles
                if shot=='original':
                    for key in ['position','quaternion','projection_matrix']:
                        assert max(abs(a-b) for a,b in zip(task['camera'][key],camera[key]))<.001,(key,task['camera'][key],camera[key])
                if not record['offline']:
                    page.locator('#view-image-prompt').fill('Keep the target camera and subject count. Follow the selected layout strength. Match source-film faces, mouths, expressions, hands, fur and clothing details.')
                    page.locator('#vi-review').click();page.locator('#vi-confirm:enabled').wait_for(timeout=600000)
                    try:run_confirmed(page,folder,out,case_name,row,checkpoint)
                    except RuntimeError as exc:
                        current=json.loads((folder/'task.json').read_text());row.update(status=current['status'],message=str(exc));checkpoint()
                        if current['status']!='failed':raise
                        # Failure is retained, never retried. Other requested modes are independent cases.
                    else:row['status']='candidate_available'
                shutil.copytree(folder,out/case_name,dirs_exist_ok=True)
                page.locator('#scene-tools').screenshot(path=str(out/(case_name+'-panel.png')));checkpoint()
        browser.close()
    record['protected_hashes_after']={p:hashlib.sha256(Path(p).read_bytes()).hexdigest() for p in hashes}
    record['protected_unchanged']=hashes==record['protected_hashes_after'];checkpoint();assert record['protected_unchanged']


if __name__=='__main__':
    url,root,source,dest=sys.argv[1:];out=Path(dest);path=out/'run-record.json';record=json.loads(path.read_text())
    def checkpoint():path.write_text(json.dumps(record,ensure_ascii=False,indent=2))
    try:run(url,Path(root),Path(source),out,record,checkpoint)
    except BaseException as exc:record['error']=str(exc);checkpoint();raise
