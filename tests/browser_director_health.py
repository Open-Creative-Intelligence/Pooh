"""Opt-in Chromium regression against a locally served split-person rooftop fixture. Uses a virtual stage document."""
import argparse
import json
from playwright.sync_api import sync_playwright


def check(page, base, project):
    stage_url = '**/api/projects/' + project + '/previs-stage'
    def draft(route):
        if route.request.method != 'GET':
            return route.abort()
        data = route.fetch().json()
        doc = data['document']
        part = {'id': 'set:p0-o0_torso', 'name': 'torso', 'nodes': ['p0-o0_torso']}
        for mode in ('pov', 'follow'):
            doc['cameras'].append({'id': 'test'+mode, 'name': mode, 'keys': [],
                'follow': {'mode': mode, 'actor': None, 'thing': part, 'angle': 0, 'over': None,
                           'look': None, 'lift': 0, 'size': 'full', 'zoom': 1, 'focal': 35}})
        route.fulfill(json=data)
    page.route(stage_url,draft)
    # Simulate the selection measuring a static path before the animation metadata is ready.
    page.add_init_script("""Object.defineProperty(window,'poohStageHealth',{configurable:true,set(health){
        Object.defineProperty(window,'poohStageHealth',{value:health});const begin=health.begin;
        health.begin=async model=>{
          await poohStage.load();
          const player=spatialSceneAnimation,info=player.info;
          player.info=()=>({...info(),clips:0,duration:0});
          try{poohStage.pov(poohStage.doc.cameras.find(c=>c.id==='testpov').follow,0);}finally{player.info=info;}
          return begin(model);
        };
      }});""")
    page.goto(base,wait_until='domcontentloaded')
    page.wait_for_function('window.poohStageHealth && window.poohHome')
    page.evaluate("document.querySelector('.entry-continue')?.click();renderer.setPixelRatio(.25)")
    page.evaluate('(id)=>openProject(id)',project)
    page.wait_for_function('poohStageHealth.report()?.late')
    actual=page.evaluate("""()=>{
      const r=poohStageHealth.report(),who=meshList.find(o=>/p0-o0.*torso/.test(o.name)),owner=poohMotion.root(who);
      const metrics=r.late.samples.map(row=>row.cameras.testpov);
      const bugs=r.issues.filter(i=>i.system||['pov','follow'].includes(i.name));
      const before=poohStage.without;
      poohStage.without=(who,draw)=>draw();
      let visible;try{visible=poohStageHealth.review().find(i=>i.code==='第一视角未隐藏自身部件');}finally{poohStage.without=before;}
      const poseOf=poohShotMode.poseOf;let frozen;
      try{poohShotMode.poseOf=(id,t)=>poseOf(id,id==='testpov'?0:t);frozen=poohStageHealth.review().find(i=>i.code==='人物移动但机位停住');}finally{poohShotMode.poseOf=poseOf;}
      return {frozen,equal:JSON.stringify(r.early)===JSON.stringify(r.late),samples:metrics.length,
       owner:owner.name,issues:bugs,maxEye:Math.max(...metrics.map(x=>x[8])),exposed:Math.max(...metrics.map(x=>x[9])),
       displacement:Math.hypot(...metrics.at(-1).slice(0,3).map((v,j)=>v-metrics[0][j])),injected:visible};}""")
    assert actual['equal'] and not actual['issues'], actual
    assert actual['displacement'] > .1 and actual['maxEye'] <= .1 and actual['exposed']==0,actual
    assert actual['frozen']['system'] and actual['frozen']['time'] > 0,actual
    assert actual['injected']['value'] >= 3 and actual['injected']['system'],actual
    page.evaluate("poohShotMode.enter()")
    hashes=page.evaluate("""async()=>{
      const at=.25,pose=poohShotMode.poseOf('testfollow',at);poohViewImages.fromShot(pose,16/9,at);
      const original=renderer.getPixelRatio(),out=[];
      try{for(const ratio of [.25,1,2]){renderer.setPixelRatio(ratio);const g=poohViewImages.capture();
       const digest=await crypto.subtle.digest('SHA-256',new TextEncoder().encode(g.guides.render));
       out.push(Array.from(new Uint8Array(digest)).join('-'));}}
      finally{renderer.setPixelRatio(original);}
      return out;
    }""")
    assert len(set(hashes))==1, 'Selected-shot guides changed with screen pixel ratio'
    actual['identical_guide_at_pixel_ratios']=[.25,1,2]
    return actual


if __name__ == '__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('base');parser.add_argument('project');parser.add_argument('--chromium')
    args=parser.parse_args()
    with sync_playwright() as p:
        browser=p.chromium.launch(executable_path=args.chromium,args=['--use-angle=swiftshader','--enable-unsafe-swiftshader','--no-sandbox'])
        page=browser.new_page();page.set_default_timeout(120000)
        print(json.dumps(check(page,args.base,args.project),ensure_ascii=False))
        browser.close()
