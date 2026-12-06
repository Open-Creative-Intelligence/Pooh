"""Opt-in Chromium test. Run against a disposable project with an imported previs person and FFmpeg."""
import argparse
from playwright.sync_api import sync_playwright


def check(page, base, project):
    page.goto(base, wait_until="domcontentloaded")
    page.wait_for_function("window.poohFilmExport && window.poohHome")
    page.evaluate("document.querySelector('.entry-continue')?.click(); renderer.setPixelRatio(.25)")
    page.evaluate("(id)=>openProject(id)", project)
    page.wait_for_function("typeof model!=='undefined' && model && meshList.length")
    page.evaluate("async()=>{await poohStage.load();poohShotMode.enter();}")
    result = page.evaluate("""async()=>{
      const S=PoohPrevisStage,stage=poohStage,doc=S.empty(),at=[0,0,0],color='#e88b73';
      const actor=(id,x,act)=>({id,name:id,body:'man',color,height:1.7,keys:[
        {t:0,position:[x,0,0],act,hands:null,yaw:90,look:null}]});
      doc.actors=[actor('support',0,'stand'),actor('lead',1,'wave')];
      doc.crowds=[{id:'extras',name:'extras',position:[-1,0,0],yaw:90,rows:1,cols:2,spacing:.5,
        jitter:0,seed:2,act:'stand',body:'man',color}];
      doc.length=.125;
      doc.cameras=[{id:'shot',name:'shot',follow:null,keys:[{id:'k',name:'k',t:0,
        position:[0,1,4],target:[0,1,0],ease:'linear',roll:0,focal:30}]}];
      doc.cuts=[{t:0,camera:'shot'}];
      stage.beginDraft(doc);
      const pose=z=>({position:[0,1,z],quaternion:[0,0,0,1],fov:45});
      const source=stage.thing(stage.objects().find(o=>o.person).id),carrier=model.getObjectByName(source.nodes[0]);
      const read=(z,t=0)=>stage.frame(t,()=>{
        const {figures,crowds}=stage.healthScene(),entry=crowds.get('extras'),g=figures.get('support');
        const meshes=[];g.traverse(o=>{if(o.isMesh&&o.material.visible)meshes.push(o)});
        return {support:g.userData.tier,lead:figures.get('lead').userData.tier,
          crowd:entry.groups.map(b=>b.rig.userData.tier),names:meshes.map(m=>m.name),
          paint:g.userData.color,heading:g.rotation.y,source:poohMotion.displayFor(carrier)?.userData.tier,
          crowdPaint:entry.groups.every(b=>b.meshes.some(m=>m.instanceColor))};
      },pose(z));
      const near=read(3),far=read(40),again=read(3);
      const ctx={marks:[],group:stage.thing,lang:'zh'};
      function edit(ops){
        const next=PoohDirector.apply(S,stage.doc,ops,ctx);if(next.errors.length)throw Error(next.errors.join());
        stage.beginDraft(next.doc);
      }
      const change=level=>edit([{op:'actor_set',actor:'support',representation:level},
        {op:'crowd_set',crowd:'extras',representation:level},
        {op:'person_representation',person:source.id,representation:level}]);
      const views={},image=async()=>{
        const [c]=await poohFilmExport.pictures([{time:0,pose:pose(3)}],320,180);
        const bytes=c.getContext('2d').getImageData(0,0,320,180).data;
        return Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256',bytes))).join('.');
      };
      for(const level of ['one','two','full']){
        change(level);views[level]={...read(3),hash:await image()};
      }
      change('one');stage.acceptDraft();await stage.save();
      const saved=await api('/api/projects/'+state.project.id+'/previs-stage');
      const download=poohSceneTools.download;
      let glb;
      try{
        poohSceneTools.download=blob=>{glb=blob;};
        await document.getElementById('export').onclick();
      }finally{poohSceneTools.download=download;}
      if(!glb)throw Error('人物档位 GLB 未生成');
      const bytes=await glb.arrayBuffer();
      const gltf=await new Promise((ok,bad)=>new THREE.GLTFLoader().parse(bytes,'',ok,bad));
      const exported={};
      for(const obj of gltf.scene.children){
        if(!obj.userData.asset_id)continue;
        const parts=[];obj.traverse(m=>{if(m.isMesh)parts.push(m.userData.pooh_previs_part);});
        exported[obj.userData.asset_id]=parts;
      }
      const sourceParts=[];gltf.scene.getObjectByName(carrier.name).traverse(m=>{if(m.isMesh)sourceParts.push(m.userData.pooh_previs_part);});
      const frames=[],render=renderer.render;
      renderer.render=function(scene,camera){
        if(renderer.domElement.width===1280&&renderer.domElement.height===720){
          const source=poohMotion.displayFor(carrier);
          frames.push([poohShotMode.info().t,stage.healthScene().figures.get('support').userData.tier,
            !!source?.visible && source.parent===scene]);
        }
        return render.apply(this,arguments);
      };
      let movie;
      try{movie=await poohFilmExport.white();}finally{renderer.render=render;}
      if(!movie?.film)throw Error(poohFilmExport.info().text||'white film export failed');
      const response=await fetch('/api/projects/'+state.project.id+'/files/'+movie.film);
      const header=new Uint8Array(await response.arrayBuffer());
      document.getElementById('shot-close').click();
      const ordinary=stage.modelFrame(()=>poohMotion.displayFor(carrier)?.userData.tier);
      return {near,far,again,views,frames,exported,sourceParts,ordinary,encodedFrames:movie.frames,animated:gltf.animations.some(a=>a.name==='Director people'),film:movie.film,mp4:String.fromCharCode(...header.slice(4,8)),
        saved:[saved.document.actors[0],saved.document.crowds[0],saved.document.set[0]].map(x=>x.representation)};
    }""")
    assert result["near"] == result["again"], result
    for k, support, crowd in [("near", "full", "full"), ("far", "two", "one")]:
        row = result[k]
        assert (row["support"], row["lead"], set(row["crowd"])) == (support, "full", {crowd}), row
    for level, count in [("one", 2), ("two", 4), ("full", 17)]:
        row = result["views"][level]
        assert row["support"] == level and set(row["crowd"]) == {level}, row
        if level in ("one", "two"):
            assert row["source"] == level, row
        assert len(row["names"]) == count and "chest_bar" in row["names"], row
        assert ("head_bar" in row["names"]) == (level != "one"), row
        assert row["paint"] == "#e88b73" and row["crowdPaint"], row
        assert abs(row["heading"]-1.5708) < .01, row
    assert len({v["hash"] for v in result["views"].values()}) == 3, result["views"]
    assert result["saved"] == ["one"]*3 and result["mp4"] == "ftyp", result
    assert result["encodedFrames"] == 3 and result["ordinary"] == "one", result
    # The director can also repaint the paused first frame when opening the export dialog.
    assert {round(t*24) for t, _, _ in result["frames"]} == {0, 1, 2}, result["frames"]
    assert all(level == "one" and visible for _, level, visible in result["frames"]), result["frames"]
    for actor in ("support", "extras-1", "extras-2"):
        assert sorted(result["exported"][actor]) == ["chest", "chest_bar"], result["exported"]
    assert "upper_arm_L" in result["exported"]["lead"] and result["animated"], result["exported"]
    assert "chest_bar" in result["sourceParts"] and "upper_arm_L" not in result["sourceParts"], result["sourceParts"]
    return result["film"]


if __name__ == "__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("base")
    parser.add_argument("disposable_project")
    args=parser.parse_args()
    with sync_playwright() as p:
        browser=p.chromium.launch(args=["--use-angle=swiftshader","--enable-unsafe-swiftshader","--no-sandbox"])
        page=browser.new_page()
        page.set_default_timeout(90000)
        print(check(page,args.base,args.disposable_project))
        browser.close()
