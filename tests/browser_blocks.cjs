/* scripts/platform_run.py owns creation/provenance of these test copies. */
const fs=require('node:fs'),path=require('node:path'),assert=require('node:assert/strict');
const {chromium}=require(process.env.POOH_PLAYWRIGHT||'playwright');
const profile=!!process.env.POOH_BLOCKS_PROFILE;
const [base,pid,out]=process.argv.slice(2),pause=ms=>new Promise(r=>setTimeout(r,ms));
(async()=>{
 const browser=await chromium.launch({headless:true,executablePath:process.env.POOH_CHROMIUM,args:['--no-sandbox','--disable-dev-shm-usage','--use-gl=angle','--use-angle=swiftshader','--enable-unsafe-swiftshader']});
 const page=await browser.newPage({viewport:{width:1440,height:1000}}),errors=[];page.on('pageerror',e=>errors.push(e.message));page.on('dialog',d=>d.type()==='beforeunload'?d.accept():d.dismiss());page.setDefaultTimeout(45000);
 try{
  await page.addInitScript(()=>localStorage.setItem('pooh-lang','en'));await page.goto(base);await page.waitForFunction(()=>window.poohBlocks&&window.poohStage);
  await page.evaluate(async id=>{document.querySelector('.entry-continue')?.click();await openProject(id);renderer.setPixelRatio(.6);},pid);
  await page.waitForFunction(()=>window.workbenchReady&&poohStage.ready());await page.evaluate(()=>{spatialSceneAnimation.pause();spatialSceneAnimation.seek(1,false);poohBlocks.sync();});
  fs.writeFileSync(path.join(out,'progress.txt'),'loaded');await page.locator('#blocks-toggle').click();await page.waitForFunction(()=>poohBlocks.active());
  fs.writeFileSync(path.join(out,'progress.txt'),'blocks ready');const objects=await page.evaluate(()=>poohBlocks.report());assert.ok(objects.length,'dynamic objects found');fs.writeFileSync(path.join(out,'dynamic-objects.json'),JSON.stringify(objects,null,2));
  await page.evaluate(()=>{const rows=poohBlocks.report().filter(x=>x.kind==='actor'||x.kind==='animal'),bounds=new THREE.Box3();for(const row of rows)for(const name of row.nodes||[]){const node=model.getObjectByName(name)||meshList.find(n=>n.userData.name===name);if(node&&node.getWorldScale(new THREE.Vector3()).lengthSq()>1e-12)bounds.union(new THREE.Box3().setFromObject(node));}if(!bounds.isEmpty()){bounds.getCenter(target);distance=Math.max(.1,bounds.getSize(new THREE.Vector3()).length()*1.25);yaw=Math.PI;pitch=.1;spatialSceneAnimation.releaseCamera();draw();}});
  if(objects.some(x=>x.kind==='animal')&&!objects.some(x=>x.kind==='actor'))await page.evaluate(()=>{poohBlocks.frame(()=>{const g=scene.children.find(n=>n.userData.blocksProxy)?.children[0];if(g){const dir=g.children[2].getWorldPosition(new THREE.Vector3()).sub(g.children[0].getWorldPosition(new THREE.Vector3()));yaw=Math.atan2(dir.x,dir.z)+.5;pitch=.12;}});draw();});
  await page.screenshot({path:path.join(out,'blocks-main.png')});
  await page.evaluate(()=>{poohShotMode.enter();});
  // Inspect actual draw submissions. Comparing materials after draw would miss a
  // clay/depth/ink pass that temporarily made the original character visible.
  await page.evaluate(()=>poohShotMode.seek(1.2));
  for(const mode of ['white','wire','textured']){
   const counts=await page.evaluate(mode=>{
    document.querySelector('[data-view="'+mode+'"]').click();
    const originals=new Set(), proxies=new Set();
    poohBlocks.frame(()=>{for(const mesh of meshList)if(mesh.material.visible===false)originals.add(mesh);});
    scene.children.find(o=>o.userData.blocksProxy).traverse(o=>{if(o.isMesh)proxies.add(o);});
    const counts={original:0,block:0}, saved=new Map();
    try{
     for(const mesh of [...originals,...proxies]){
      const previous=mesh.onBeforeRender;saved.set(mesh,previous);
      mesh.onBeforeRender=function(...args){counts[originals.has(mesh)?'original':'block']++;return previous.apply(this,args);};
     }
     draw();
    }finally{for(const [mesh,previous] of saved)mesh.onBeforeRender=previous;}
    return counts;
   },mode);
   assert.equal(counts.original,0,mode+' drew hidden source geometry');assert.ok(counts.block>0,mode+' drew no blocks');
   if(mode==='white'){
    await page.screenshot({path:path.join(out,'director-blocks-1.2s.png')});
    await page.evaluate(()=>poohBlocks.set(false));await page.screenshot({path:path.join(out,'director-normal-1.2s.png')});
    await page.evaluate(()=>poohBlocks.set(true));
   }
  }
  await page.locator('#shot-cam-add').evaluate(e=>e.click());
  await page.evaluate(()=>{const id=poohShotMode.activeCamera();poohStage.edit(()=>{poohStage.doc.length=3;poohStage.doc.cuts=[{t:0,camera:id}];});poohShotMode.showPicture(id,1,false);});
  await page.screenshot({path:path.join(out,'blocks-finder.png')});
  const invariants=await page.evaluate(()=>{
   const rows=[];model.traverse(n=>{if(n.isMesh)rows.push([n,n.material,n.visible]);});const selection=JSON.stringify(window.poohSelect?.list?.().map(x=>x.id)||[]),doc=JSON.stringify(poohStage.doc);
   let inside;poohBlocks.frame(()=>{inside=rows.filter(([n,m])=>n.material!==m).map(([n])=>n.name);});
   let normal;poohBlocks.frame(()=>poohBlocks.without(()=>{normal=rows.every(([n,m,v])=>n.material===m&&n.visible===v);}));
   return {changed:inside.length,restored:rows.every(([n,m,v])=>n.material===m&&n.visible===v),originalComparison:normal,selection:selection===JSON.stringify(window.poohSelect?.list?.().map(x=>x.id)||[]),doc:doc===JSON.stringify(poohStage.doc)};
  });assert.ok(invariants.changed>0&&invariants.restored&&invariants.originalComparison&&invariants.selection&&invariants.doc);
  await page.evaluate(()=>poohBlocks.set(false));await page.screenshot({path:path.join(out,'normal-finder.png')});
  // Full frame export in both modes via the real UI and encoder. No model generation.
  fs.writeFileSync(path.join(out,'progress.txt'),'exporting');const exports=[];
  for(const enabled of (profile?[]:[true,false])){
   await page.evaluate(async enabled=>{await poohBlocks.set(true);document.querySelector('[data-film-res="720"]').click();document.getElementById('film-fps').value='24';document.getElementById('film-record').click();},enabled);
   await page.waitForFunction(()=>document.getElementById('film-export-dialog').open&&!poohFilmExport.info().busy);
   await page.locator('#film-blocks').setChecked(enabled);assert.equal(await page.evaluate(()=>poohBlocks.active()),enabled);if(enabled)await page.screenshot({path:path.join(out,'export-dialog.png')});
   await page.locator('#film-links button').evaluate(e=>e.click());await page.waitForFunction(()=>!poohFilmExport.info().busy&&!!document.querySelector('#film-links a'),null,{timeout:600000});
   const href=await page.locator('#film-links a').first().getAttribute('href');
   const data=await page.evaluate(async href=>Array.from(new Uint8Array(await (await workbenchFetch(href)).arrayBuffer())),href);const file=path.join(out,enabled?'blocks.mp4':'normal.mp4');fs.writeFileSync(file,Buffer.from(data));exports.push({enabled,file,href});
   await page.locator('#film-dialog-close').click();
  }
  // A pixel read waits for GPU completion; WebGL finish alone can leave queued work
  // charged to the next mode in Chromium. Flush/warm each mode before timing 600 frames.
  fs.writeFileSync(path.join(out,'progress.txt'),'benchmark');const performance=objects.filter(x=>x.kind==='actor').length>1?await page.evaluate(async profile=>{
   poohStage.edit(()=>{poohStage.doc.length=20;for(const [i,id] of ['bench-a','bench-b'].entries())poohStage.doc.actors.push({id,name:'Benchmark '+(i+1),body:'man',height:1.7,color:i?'#d38c52':'#5899c7',keys:[{t:0,position:[i*2,0,0],act:'walk',hands:null,look:null,yaw:null},{t:20,position:[i*2+3,0,0],act:'stand',hands:null,look:null,yaw:null}]});});
   renderer.setPixelRatio(.35);resize();const gl=renderer.getContext(),pixel=new Uint8Array(4),complete=()=>gl.readPixels(0,0,1,1,gl.RGBA,gl.UNSIGNED_BYTE,pixel);const results=[];for(const enabled of [false,true]){await poohBlocks.set(enabled);poohShotMode.seek(0);draw();complete();const frames=profile?30:600,timing={seek:0,draw:0,finish:0};const start=performance.now();for(let i=0;i<frames;i++){let t=performance.now();poohShotMode.seek(i/30);timing.seek+=performance.now()-t;t=performance.now();draw();timing.draw+=performance.now()-t;t=performance.now();complete();timing.finish+=performance.now()-t;}results.push({enabled,frames,ms:performance.now()-start,timing,render:{...renderer.info.render},units:poohStage.doc.scale.units});await new Promise(r=>setTimeout(r,0));}return results;
  },profile):[];
  fs.writeFileSync(path.join(out,'performance.json'),JSON.stringify(performance,null,2));
  if(performance.length&&!profile)assert.ok(performance[1].ms<=performance[0].ms,'Blocks must not reduce throughput across 600 playback frames');
  await page.evaluate(()=>poohBlocks.set(true));const persist=await page.evaluate(()=>({key:localStorage.getItem('pooh-blocks:'+state.project.id),version:state.project.version}));assert.equal(persist.key,'true');
  fs.writeFileSync(path.join(out,'measurements.json'),JSON.stringify({objects,invariants,exports,performance,persist,errors},null,2));
  await page.reload();await page.waitForFunction(()=>window.poohBlocks&&window.poohStage);await page.evaluate(async id=>{document.querySelector('.entry-continue')?.click();await openProject(id);poohBlocks.sync();},pid);await page.waitForFunction(()=>poohBlocks.active());persist.reload=true;
  const result={objects,invariants,exports,performance,persist,errors};fs.writeFileSync(path.join(out,'browser-result.json'),JSON.stringify(result,null,2));assert.deepEqual(errors,[]);
 }catch(e){await page.screenshot({path:path.join(out,'failure.png')}).catch(()=>{});fs.writeFileSync(path.join(out,'failure.txt'),e.stack+'\n'+JSON.stringify(errors));throw e;}finally{await browser.close();}
})().catch(e=>{console.error(e);process.exitCode=1;});
