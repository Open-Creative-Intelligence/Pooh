"""Workbench browser acceptance on a fresh copy of the kitchen test scene."""
# Standalone browser validation. See docs/browser-validation.md. Environment: CHROMIUM_BIN.
import json
import os
from pathlib import Path
import sys
import shutil

from playwright.sync_api import sync_playwright


def copy_project(source, target):
    """The caller creates a fresh project. Copy its media and accepted scene, never its job queue."""
    old=json.loads((source/'project.json').read_text())
    new=json.loads((target/'project.json').read_text())
    if new['id']==old['id'] or any((target/'jobs').iterdir()):
        raise ValueError('view-image validation needs a fresh copy')
    for name in ('work','evidence'):
        shutil.copytree(source/name,target/name,dirs_exist_ok=True,
                        ignore=shutil.ignore_patterns('view-images','previs-exports','*.blend1','feedback-pairs'))
    for k in ('model','cloud','references','reconstruction','videos','synced_source_video','camera_timeline','cloud_sequence','source_kind'):
        if k in old:
            new[k]=old[k]
    new['history']=[]
    (target/'project.json').write_text(json.dumps(new,ensure_ascii=False))


EDIT_SCENE="""async()=>{
 const t=0;spatialSceneAnimation.pause();spatialSceneAnimation.seek?.(t);
 const side=await (await fetch(assetURL('work/source-cameras.json'))).json(),f=side.video.frames[0];
 const pose=new THREE.Matrix4().set(...f.camera_to_world.flat());
 const pos=new THREE.Vector3().setFromMatrixPosition(pose),q=new THREE.Quaternion().setFromRotationMatrix(pose);
 const person=model.getObjectByProperty('name','Woman__carrier')||model.children.find(n=>n.userData.pooh_actor);
 let actor=person,table;
 model.traverse(n=>{if(!actor&&n.userData.pooh_actor)actor=n;if(n.userData.asset_label?.includes('前景台面与水槽'))table=n;});
 if(!actor||!table)throw Error('Test scene requires an actor and foreground counter');
 // A parent transform leaves the source animation intact and makes this a browser-local layout edit.
 const wrapper=new THREE.Group();actor.parent.add(wrapper);wrapper.add(actor);
 wrapper.position.add(new THREE.Vector3(-.075,0,0).applyQuaternion(q));wrapper.updateMatrixWorld(true);
 const eye=new THREE.PerspectiveCamera();eye.position.copy(pos);eye.quaternion.copy(q);eye.near=.001;eye.far=10000;
 eye.projectionMatrix.copy(SpatialAnimation.projectionMatrix(THREE,f,eye.near,eye.far));eye.projectionMatrixInverse.copy(eye.projectionMatrix).invert();eye.updateMatrixWorld(true);
 // Intersect the visible tabletop rather than using the centre of an entire cabinet assembly.
 const surfaces=[];table.traverse(n=>{if(n.isMesh)surfaces.push(n);});
 const ray=new THREE.Raycaster();let hit=null;
 for(const y of [-.45,-.55,-.65,-.75,-.85]){for(const x of [-.32,.32,-.5,.5,0]){
  ray.setFromCamera({x,y},eye);const h=ray.intersectObjects(surfaces)[0];
  if(h&&h.face.normal.clone().transformDirection(h.object.matrixWorld).y>.65){hit=h;break;}
 }if(hit)break;}
 if(!hit)throw Error('No visible horizontal countertop in source frame');
 const lamp=new THREE.Group();lamp.name='Desk lamp';lamp.userData={asset_id:'acceptance-lamp',asset_label:'桌上台灯'};
 const part=(geometry,y)=>{const m=new THREE.Mesh(geometry,new THREE.MeshStandardMaterial({color:0xeecc88}));m.position.y=y;lamp.add(m);};
 part(new THREE.CylinderGeometry(.105,.12,.025,24),.0125);part(new THREE.CylinderGeometry(.016,.018,.23,12),.14);part(new THREE.ConeGeometry(.105,.13,24),.29);
 lamp.scale.setScalar(.26);lamp.position.copy(hit.point);model.add(lamp);model.updateMatrixWorld(true);
 const aspect=f.width/f.height;
 const fov=THREE.MathUtils.radToDeg(2*Math.atan(f.height/(2*f.fy)));
 window.validationShot=angle=>{const turn=new THREE.Quaternion().setFromAxisAngle(new THREE.Vector3(0,1,0),angle*Math.PI/180),next=turn.clone().multiply(q);
  const focus=new THREE.Box3().setFromObject(actor).getCenter(new THREE.Vector3()),eye=pos.clone().sub(focus).applyQuaternion(turn).add(focus);
  poohViewImages.fromShot({position:eye.toArray(),quaternion:next.toArray(),fov},aspect,t);};
 return {actor:actor.userData.asset_label,table:table.userData.asset_label,lamp:lamp.position.toArray()};
}"""


def exercise(url,pid,root,out,record,checkpoint,*,generate=False,chromium=None):
    with sync_playwright() as pw:
        browser=pw.chromium.launch(executable_path=chromium or os.getenv('CHROMIUM_BIN'),args=['--use-angle=swiftshader','--enable-unsafe-swiftshader','--no-sandbox'])
        page=browser.new_page(viewport={'width':1440,'height':960})
        page.set_default_timeout(120000)
        page.goto(url+ '/?view_image_control=1&project='+pid,wait_until='domcontentloaded')
        page.wait_for_function("window.workbenchReady && window.poohViewImages && state.project?.id===new URLSearchParams(location.search).get('project')")
        page.evaluate("window.poohHome?.hide();document.querySelector('.entry-continue')?.click()")
        record['edits']=page.evaluate(EDIT_SCENE)
        checkpoint()
        for angle,mode in [(0,'edit_original'),(30,'new_view')]:
            with page.expect_response(lambda r:r.url.endswith('/view-images') and r.request.method=='POST',timeout=180000) as snapshot:
                page.evaluate('(a)=>validationShot(a)',angle)
            if snapshot.value.status!=201:
                raise ValueError(snapshot.value.text()[:500])
            task=snapshot.value.json()
            folder=root/'evidence/view-images'/task['id']
            if task['mode']!=mode:
                raise AssertionError(task['comparison'])
            changed={c['asset_label']:c for c in task['changes']}
            if changed.get('桌上台灯',{}).get('kind')!='added' or changed.get(record['edits']['actor'],{}).get('kind')!='moved':
                raise AssertionError(task['changes'])
            if mode=='edit_original' and not all(changed[k]['visible'] for k in ('桌上台灯',record['edits']['actor'])):
                raise AssertionError('Both edits must appear in the mask')
            row={'task':str(folder/'task.json'),'mode':mode,'angle':angle}
            record.setdefault('cases',[]).append(row);checkpoint()
            page.locator('#vi-annotation').wait_for(state='visible')
            page.locator('#scene-tools').screenshot(path=str(out/(mode+'-preview.png')))
            if generate:
                page.locator('#vi-review').click()
                page.locator('#vi-confirm:enabled').wait_for(timeout=300000)
                page.locator('#scene-tools').screenshot(path=str(out/(mode+'-plan.png')))
                run_confirmed(page,folder,out,mode,row,checkpoint)
                if mode=='new_view':
                    # Review the exact same frozen plan with the separate 3D description omitted.
                    with page.expect_response(lambda r:r.url.endswith('/comparison') and r.request.method=='POST') as cloned:
                        page.locator('#vi-comparison').click()
                    control=cloned.value.json()
                    other=root/'evidence/view-images'/control['id']
                    row={'task':str(other/'task.json'),'mode':'new_view_without_scene_info','angle':angle}
                    record['cases'].append(row);checkpoint()
                    if control['status']=='ready_for_review':
                        page.locator('#vi-review').click();page.locator('#vi-confirm:enabled').wait_for(timeout=300000)
                    run_confirmed(page,other,out,'new_view_without_scene_info',row,checkpoint)
            shutil.copytree(folder,out/mode,dirs_exist_ok=True)
        browser.close()


def run_confirmed(page,folder,out,name,row,checkpoint):
    with page.expect_response(lambda r:r.url.endswith('/'+folder.name+'/generate') and r.request.method=='POST') as submitted:
        page.locator('#vi-confirm').click()
    if submitted.value.status not in (200,202):
        raise RuntimeError(submitted.value.text()[:500])
    card=page.locator('[data-job-id="'+folder.name+'"]')
    import time
    deadline=time.monotonic()+720
    while time.monotonic()<deadline:
        task=json.loads((folder/'task.json').read_text())
        if task['status'] not in ('queued','running'):
            break
        page.wait_for_timeout(1500)
    if task['status']!='candidate_available' or len(task['results'])!=1:
        row.update(status=task['status'],message=task.get('message'));checkpoint()
        raise RuntimeError(task.get('message') or task['status'])
    card.locator('img').first.wait_for(timeout=30000)
    row.update(checks=task['results'][0]['checks'],confirmed_plan_sha256=task['confirmed_plan_sha256'],
               tool='imageGeneration',turn=task['results'][0].get('turn_id'),usage=task.get('usage'))
    card.screenshot(path=str(out/(name+'-result.png')))
    shutil.copytree(folder,out/name,dirs_exist_ok=True);checkpoint()



if __name__=='__main__':
    url,source,target,out=sys.argv[1:]
    out=Path(out)
    path=out/'run-record.json'
    record=json.loads(path.read_text())
    def checkpoint():
        tmp=out/'browser-record.tmp'
        tmp.write_text(json.dumps(record,ensure_ascii=False,indent=2))
        tmp.replace(path)
    try:
        copy_project(Path(source),Path(target))
        exercise(url,Path(target).name,Path(target),out,record,checkpoint,generate=True)
    except BaseException as exc:
        record.update(error=str(exc))
        checkpoint()
        raise
