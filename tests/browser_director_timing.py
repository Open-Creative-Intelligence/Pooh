"""Exercise model loading, director requests, and rendered source playback on a disposable site."""
import base64
from contextlib import contextmanager
import hashlib
import json
import os
from pathlib import Path
import re
import socket
import struct
import sys
from threading import Thread
import time
from uuid import uuid4

import httpx
from PIL import Image, ImageDraw
import uvicorn

from spatial_harness.app.previs_stage import empty
from spatial_harness.app.workbench import create_app
from test_director import FakeBridge
from test_previs_stage import DOC, KEY


CLIP_NAME = 'Reference take 15秒'
POSES = {17: [-1, .5, 0], 17.75: [0, 1.125, 0], 18.5: [1.25, .5, 0]}


class BrowserBridge(FakeBridge):
    async def status(self):
        return {**await super().status(), 'execution_ready': True}

    async def models(self):
        return {'models': []}


def fixture(duration):
    vertices = [(x, y, z) for z in (-.5, .5) for y in (-.5, .5) for x in (-.5, .5)]
    faces = [0, 2, 1, 1, 2, 3, 4, 5, 6, 5, 7, 6, 0, 4, 2, 2, 4, 6,
             1, 3, 5, 3, 7, 5, 2, 6, 3, 3, 6, 7, 0, 1, 4, 1, 5, 4]
    data, views, accessors = bytearray(), [], []

    def add(rows, kind, component, shape, limits=None):
        data.extend(bytes(-len(data) % 4))
        values = [v for row in rows for v in row]
        chunk = struct.pack('<' + kind * len(values), *values)
        views.append({'buffer': 0, 'byteOffset': len(data), 'byteLength': len(chunk)})
        data.extend(chunk)
        accessors.append({'bufferView': len(views) - 1, 'componentType': component, 'count': len(rows),
                          'type': shape, **(limits or {})})
        return len(accessors) - 1

    normals = [(0, 0, -1), (0, 0, 1), (-1, 0, 0), (1, 0, 0), (0, 1, 0), (0, -1, 0)]
    geo = add([vertices[i] for i in faces], 'f', 5126, 'VEC3', {'min': [-.5] * 3, 'max': [.5] * 3})
    normal = add([normals[i // 6] for i in range(36)], 'f', 5126, 'VEC3')

    def clip(name, node, keys):
        times = add([(t,) for t in keys], 'f', 5126, 'SCALAR', {'min': [min(keys)], 'max': [max(keys)]})
        moves = add(keys.values(), 'f', 5126, 'VEC3')
        return {'name': name, 'samplers': [{'input': times, 'output': moves, 'interpolation': 'LINEAR'}],
                'channels': [{'sampler': 0, 'target': {'node': node, 'path': 'translation'}}]}

    neutral = [0, .5, 0]
    primary = {0: neutral, 15: neutral}
    if duration > 15:
        primary.update(POSES)
        primary[duration] = POSES[18.5]
    secondary = {0: [-2.5, .3, -.5], 7.25: [-2.5, .65, -.5]}
    animations = [clip(CLIP_NAME, 1, primary), clip('Second clip', 2, secondary)]
    data.extend(bytes(-len(data) % 4))
    doc = {'asset': {'version': '2.0'}, 'scene': 0, 'scenes': [{'nodes': [0, 1, 2]}],
           'nodes': [{'name': 'Ground', 'mesh': 0, 'scale': [16, .1, 12], 'translation': [0, -.06, 0]},
                     {'name': 'Pickup', 'mesh': 0, 'translation': neutral},
                     {'name': 'Second part', 'mesh': 0, 'scale': [.4] * 3, 'translation': secondary[0]}],
           'meshes': [{'primitives': [{'attributes': {'POSITION': geo, 'NORMAL': normal}}]}],
           'animations': animations, 'accessors': accessors, 'bufferViews': views,
           'buffers': [{'byteLength': len(data)}]}
    header = json.dumps(doc, ensure_ascii=False).encode()
    header += b' ' * (-len(header) % 4)
    return (struct.pack('<4sII', b'glTF', 2, 28 + len(header) + len(data))
            + struct.pack('<I4s', len(header), b'JSON') + header
            + struct.pack('<I4s', len(data), b'BIN\0') + data)


@contextmanager
def local_site(root, bridge, *, runner=None, agent_connections=None):
    app = create_app(root, allow_execution=True, codex_connection=bridge, runner=runner,
                     agent_connections=agent_connections)
    with socket.socket() as listener:
        listener.bind(('127.0.0.1', 0))
        listener.listen()
        origin = f'http://127.0.0.1:{listener.getsockname()[1]}'
        server = uvicorn.Server(uvicorn.Config(app, log_level='warning'))
        thread = Thread(target=server.run, kwargs={'sockets': [listener]}, daemon=True)
        thread.start()
        try:
            for _ in range(100):
                if server.started:
                    break
                if not thread.is_alive():
                    raise RuntimeError('Disposable workbench stopped during startup')
                time.sleep(.05)
            else:
                raise TimeoutError('Disposable workbench did not start')
            yield origin
        finally:
            server.should_exit = True
            thread.join(timeout=10)


def install_stage(client, project):
    doc = empty()
    doc['length'] = 15
    actor = DOC['actors'][0]
    key = {**KEY, 'position': [-3, 0, 1]}
    doc['actors'] = [{**actor, 'keys': [key, {**key, 't': 10, 'act': 'wave'}]}]
    doc['cameras'] = [
        {'id': name, 'name': name, 'follow': None,
         'keys': [{'id': name + '-key', 'name': '', 't': 0, 'position': position,
                   'target': [0, .55, 0], 'focal': 45, 'ease': 'linear', 'roll': 0}]}
        for name, position in [('wide', [1.3, 3, 6]), ('second', [2.5, 1.8, 5])]
    ]
    doc['cuts'] = [{'t': 0, 'camera': 'wide'}, {'t': 7, 'camera': 'second'}]
    url = project + '/previs-stage'
    client.put(url, json={'revision': 0, 'document': doc}).raise_for_status()
    return client.get(url).raise_for_status().json()


def recent_context(bridge):
    start = next(params for method, params in reversed(bridge.calls) if method == 'turn/start')
    turn_text = start['input'][0]['text']
    encoded_context = turn_text.split('\n', 1)[1].split('\n\n', 1)[0]
    return json.loads(encoded_context)


def open_director(page):
    page.wait_for_function("window.workbenchReady && loadedModelAnimation().status === 'ready' && window.poohShotMode")
    page.evaluate("window.poohHome?.hide(); document.querySelector('.entry-continue')?.click()")
    page.locator('#director-tabs [data-tab=director]').click()
    page.wait_for_function('poohShotMode.active() && poohStage.ready()')


def ask(page, bridge, instruction, reply):
    bridge.reply = json.dumps(reply, ensure_ascii=False)
    page.locator('#director-text').fill(instruction)
    with page.expect_response(lambda response: response.url.endswith('/director') and response.request.method == 'POST') as response:
        page.locator('#director-send').click()
    assert response.value.status == 202, response.value.text()
    page.wait_for_function('message => [...document.querySelectorAll(".director-agent>p")].some(p=>p.textContent===message) && !document.querySelector("#director-send").disabled', arg=reply['message'])
    return recent_context(bridge)


def check_metadata(packet, version, duration, status='ready'):
    animation = packet['source_animation']
    assert packet['play']['length'] == packet['play']['film_end'] == 15, packet['play']
    assert (animation['project_version'], animation['status']) == (version, status), animation
    assert animation['model_version'] == (version if status == 'ready' else None), animation
    assert animation['duration_seconds'] == duration, animation
    expected = [{'name': CLIP_NAME, 'duration_seconds': duration}, {'name': 'Second clip', 'duration_seconds': 7.25}]
    assert animation['clips'] == (expected if status == 'ready' else None), animation
    return animation


def capture_frames(page, out):
    times = list(POSES)
    result = page.evaluate("""async times=>{
      const shot=poohShotMode, anim=spatialSceneAnimation, position=()=>model.getObjectByName('Pickup').position.toArray();
      const frames=times.map(time=>{
        shot.seek(time);
        return {time, runtime_time:anim.info().time, position:position()};
      });
      const pictures=await poohFilmExport.pictures(times.map(time=>({time,pose:shot.poseOf('wide',time)})),480,270,'clay');
      return frames.map((frame,i)=>({...frame,picture:pictures[i].toDataURL('image/png')}));
    }""", times)
    sheet = Image.new('RGB', (480 * len(times), 295), '#16161a')
    captions = ImageDraw.Draw(sheet)
    for i, frame in enumerate(result):
        t = frame['time']
        assert frame['runtime_time'] == t, frame['runtime_time']
        assert frame['position'] == POSES[t], frame['position']
        data = base64.b64decode(frame.pop('picture').split(',', 1)[1])
        path = out / f'frame-{t:.2f}s.png'
        path.write_bytes(data)
        with Image.open(path) as image:
            sheet.paste(image, (480 * i, 0))
        captions.text((480 * i + 12, 276), f'{t:.2f} s', fill='white')
        frame.update(image=path.name, sha256=hashlib.sha256(data).hexdigest())
    assert len({frame['sha256'] for frame in result}) == len(times)
    sheet.save(out / 'pickup-frames.png')
    return result


def verify(out, root, client, page, bridge, report):
    old = client.post('/api/projects', content=fixture(15),
                      headers={'x-filename': 'timing.glb', 'x-title': 'Isolated animation timing'}).raise_for_status().json()
    pid, old_version = old['id'], old['version']
    project = '/api/projects/' + pid
    stage_before = install_stage(client, project)
    address = '/?project=' + pid
    page.goto(str(client.base_url.join(address)), wait_until='domcontentloaded')
    open_director(page)
    question = '当前载入的模型动画时长是多少？'
    info = {'kind': 'ok', 'message': '已读取模型动画与剪辑时长。'}
    packets = report['director_requests'] = {}
    before = ask(page, bridge, question, info)
    check_metadata(before, old_version, 15)
    packets['before_accept'] = before

    feedback_id, job_id = uuid4().hex, uuid4().hex
    evidence = root / pid / 'feedback' / feedback_id
    evidence.mkdir()
    Image.new('RGB', (32, 32), '#888888').save(evidence / 'marked.png')
    (evidence / 'feedback.json').write_text(json.dumps({
        'id': feedback_id, 'version': old_version, 'instruction': 'Synthetic review',
        'screenshot': f'feedback/{feedback_id}/marked.png', 'created_at': time.time(),
        'mark': {'mode': 'none', 'objects': []}, 'status': 'saved',
    }), encoding='utf-8')
    candidate = f'jobs/{job_id}/branch/work/scene.glb'
    candidate_model = root / pid / candidate
    candidate_model.parent.mkdir(parents=True)
    candidate_model.write_bytes(fixture(19))
    (root / pid / 'jobs' / job_id / 'job.json').write_text(json.dumps({
        'id': job_id, 'status': 'review', 'candidate': candidate, 'base_version': old_version, 'created_at': time.time(),
        'feedback_id': feedback_id, 'engine': 'codex', 'backend': 'codex', 'message': 'Synthetic preview', 'events': [],
    }), encoding='utf-8')
    page.wait_for_function("""id=>{
      const loaded=loadedModelAnimation();
      return loaded.status==='ready' && loaded.candidate_id===id;
    }""", arg=job_id)
    candidate_state = page.evaluate('loadedModelAnimation()')
    assert candidate_state['asset_kind'] == 'candidate' and candidate_state['model_version'] is None
    assert candidate_state['duration_seconds'] == 19
    report['candidate'] = candidate_state

    page.evaluate("""oldVersion=>{
      const originalFetch=window.fetch;
      let release;
      const paused=new Promise(resolve=>{release=resolve;});
      window.resumeAcceptedAsset=()=>{window.fetch=originalFetch;release();};
      window.fetch=async (url,options)=>{
        if(typeof url==='string' && url.includes('/files/work/scene.glb?v=') && !url.endsWith('='+oldVersion)){
          await paused;
        }
        return originalFetch(url,options);
      };
    }""", old_version)
    page.locator('#flow-review').click()
    page.locator('.turn-card-bar').get_by_role('button', name='采用', exact=True).click()
    page.wait_for_function("v=>state.project.version!==v && loadedModelAnimation().status==='loading'", arg=old_version)
    page.locator('#director-tabs [data-tab=director]').click()
    page.wait_for_function('poohShotMode.active() && poohStage.ready()')
    after_version = page.evaluate('state.project.version')
    unknown = ask(page, bridge, question, {'kind': 'ok', 'message': '模型正在加载，源动画时长未知。'})
    check_metadata(unknown, after_version, None, 'loading')
    packets['while_loading'] = unknown
    page.evaluate('resumeAcceptedAsset()')
    page.wait_for_function("v=>loadedModelAnimation().model_version===v && loadedModelAnimation().duration_seconds===19", arg=after_version)
    after = ask(page, bridge, question, {'kind': 'ok', 'message': '本次模型动画时长已刷新。'})
    check_metadata(after, after_version, 19)
    packets['after_accept'] = after

    preview_reply = {'kind': 'preview', 'message': '已定位源动画的补拍时间。', 'preview': {'start': 17, 'end': 18.5}}
    requested = ask(page, bridge, '预览源动画第 17–18.5 秒的补拍，不要插入成片。', preview_reply)
    check_metadata(requested, after_version, 19)
    assert requested['source_animation_intent'] == 'preview'
    packets['source_preview'] = requested
    page.wait_for_function('poohShotMode.info().sourcePreview && poohShotMode.info().t===17')
    assert page.evaluate('poohCuts.info().view[1]') >= 18.5
    assert page.evaluate('poohShotMode.film().duration') == 15
    page.locator('.shot-play').click()
    page.wait_for_function('!poohShotMode.info().playing && poohShotMode.info().t===18.5')
    assert page.evaluate('spatialSceneAnimation.info().time') == 18.5
    report['samples'] = capture_frames(page, out)

    page.locator('#director-watch').click()
    page.evaluate('poohShotMode.seek(14.9)')
    page.wait_for_function('!poohShotMode.info().playing && poohShotMode.info().t===15')
    assert not page.evaluate('poohShotMode.info().sourcePreview')
    assert client.get(project + '/previs-stage').raise_for_status().json() == stage_before

    page.reload(wait_until='domcontentloaded')
    open_director(page)
    reloaded = ask(page, bridge, question, {'kind': 'ok', 'message': '刷新网页后仍是已采用的模型。'})
    check_metadata(reloaded, after_version, 19)
    packets['after_reload'] = reloaded
    page.locator('#director-source-preview').click()
    page.wait_for_function('poohShotMode.info().sourcePreview && poohShotMode.info().t===15')
    page.get_by_role('button', name='恢复这个版本', include_hidden=True).evaluate('button=>button.click()')
    page.wait_for_function("v=>loadedModelAnimation().model_version!==v && loadedModelAnimation().duration_seconds===15", arg=after_version)
    restored_version = page.evaluate('state.project.version')
    restored = ask(page, bridge, question, {'kind': 'ok', 'message': '已读取恢复后模型的真实时长。'})
    check_metadata(restored, restored_version, 15)
    packets['after_restore'] = restored
    assert not page.evaluate('poohShotMode.info().sourcePreview')
    assert client.get(project + '/previs-stage').raise_for_status().json() == stage_before
    report.update(stage_unchanged=True, film_end=15, project=pid)


def verify_accept_recovery(root, client, page, report):
    old = client.post('/api/projects', content=fixture(15), headers={
        'x-filename': 'retry.glb', 'x-title': 'Isolated model loading recovery',
    }).raise_for_status().json()
    pid, old_version = old['id'], old['version']
    project = '/api/projects/' + pid
    install_stage(client, project)
    page.goto(str(client.base_url.join('/?project=' + pid)), wait_until='domcontentloaded')
    open_director(page)
    page.evaluate('clearInterval(pollTimer)')
    old_model = page.evaluate('model.uuid')

    job_id = uuid4().hex
    candidate = f'jobs/{job_id}/branch/work/scene.glb'
    file = root / pid / candidate
    file.parent.mkdir(parents=True)
    file.write_bytes(fixture(19))
    (root / pid / 'jobs' / job_id / 'job.json').write_text(json.dumps({
        'id': job_id, 'status': 'review', 'candidate': candidate, 'base_version': old_version,
        'created_at': time.time(), 'feedback_id': None, 'engine': 'codex', 'backend': 'codex', 'events': [],
    }), encoding='utf-8')
    client.post(project + '/jobs/' + job_id, json={'action': 'accept'}).raise_for_status()
    accepted_version = client.get(project).raise_for_status().json()['project']['version']
    assert accepted_version != old_version
    exact_asset = str(client.base_url.join(project + '/files/work/scene.glb?v=' + accepted_version))
    attempts = []
    page.on('request', lambda request: attempts.append(request.url) if request.url == exact_asset else None)
    page.route(re.compile(re.escape(exact_asset) + r'$'),
               lambda route: route.fulfill(status=503, body='Synthetic temporary interruption'), times=1)
    page.evaluate('poll()')
    page.wait_for_function("v=>loadedModelAnimation().model_version===v && loadedModelAnimation().duration_seconds===19",
                           arg=accepted_version)
    assert page.evaluate('model.uuid') != old_model
    assert len(attempts) == 2, attempts
    report['accepted_model_recovery'] = {'first_status': 503, 'requests': len(attempts), 'reloaded_page': False}


def verify_block_name_export(out, client, page, report):
    editor = page.evaluate("""async()=>{
      const stage=poohStage, shot=poohShotMode;
      stage.edit(()=>{
        const doc=stage.doc, actor=doc.actors[0], key=actor.keys[0];
        doc.length=.25;
        actor.keys=[key,{...key,t:.25}];
        const wide=doc.cameras.find(camera=>camera.id==='wide');
        wide.keys=[{...wide.keys[0],position:[-3,1.6,5],target:[-3,1.2,1],focal:45}];
        doc.cuts=[{t:0,camera:wide.id}];
      });
      shot.showPicture('wide',0,true);
      poohBlocks.sync();
      if(!await poohBlocks.set(true))throw Error('Synthetic blocks did not load');
      const blocks=scene.children.find(group=>group.userData.blocksProxy);
      const original=renderer.render;
      const probe=window.blockNameProbe={phase:'editor',editor:[],guide:[],after:[]};
      probe.restore=()=>{renderer.render=original;};
      renderer.render=function(world,view){
        if(world!==scene||!blocks.visible||(probe.phase==='guide')!==shot.info().exporting){
          return original.call(this,world,view);
        }
        const counts={bodies:0,names:0}, callbacks=[];
        blocks.traverseVisible(object=>{
          if(!object.isSprite&&!object.isMesh)return;
          const previous=object.onBeforeRender;
          callbacks.push([object,previous]);
          object.onBeforeRender=function(...args){
            if(object.isSprite)counts.names++;else counts.bodies++;
            return previous.apply(this,args);
          };
        });
        try{return original.call(this,world,view);}
        finally{
          for(const [object,previous] of callbacks)object.onBeforeRender=previous;
          probe[probe.phase].push(counts);
        }
      };
      draw();
      return probe.editor;
    }""")
    try:
        assert any(frame['names'] for frame in editor), editor
        page.evaluate("""()=>{blockNameProbe.phase='guide';window.blockGuide=poohFilmExport.white();}""")
        page.locator('#film-links button').click()
        receipt = page.evaluate("""async()=>{
          const result=await blockGuide;
          if(!result)throw Error(poohFilmExport.info().text||'Guide export failed');
          return {film:result.film,frames:result.frames,blocks:result.blocks};
        }""")
        guide = page.evaluate('blockNameProbe.guide')
        assert receipt['blocks'] and len(guide) == receipt['frames'] == 6, (receipt, guide)
        assert all(frame['bodies'] and not frame['names'] for frame in guide), guide
        after = page.evaluate("()=>{blockNameProbe.phase='after';draw();return blockNameProbe.after;}")
        assert any(frame['names'] for frame in after), after
        pid = page.evaluate('state.project.id')
        film = client.get(f"/api/projects/{pid}/files/{receipt['film']}").raise_for_status().content
        assert film[4:8] == b'ftyp'
        (out / 'block-guide.mp4').write_bytes(film)
        report['block_export'] = {'editor_names': True, 'guide_frames': len(guide),
                                  'guide_names': False, 'blocks_rendered': True, 'editor_names_restored': True}
    finally:
        page.evaluate('blockNameProbe.restore()')


def run(out):
    out.mkdir(parents=True, exist_ok=False)
    record = out / 'run-record.json'
    report = {'status': 'running', 'fixture': 'synthetic GLB, two clips, two cameras', 'paid_model_calls': 0}

    def save():
        record.write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')

    save()
    root = out / 'disposable-workbench'
    os.environ['SPATIAL_NEW_PROJECT_STORAGE'] = str(root)
    for name in ('OPENAI_API_KEY', 'OPENROUTER_API_KEY'):
        os.environ.pop(name, None)
    bridge = BrowserBridge()
    try:
        from playwright.sync_api import sync_playwright

        with local_site(root, bridge) as origin, httpx.Client(base_url=origin, timeout=20) as client, sync_playwright() as pw:
            client.headers['x-workbench-token'] = client.get('/api/bootstrap').raise_for_status().json()['token']
            browser = pw.chromium.launch(executable_path=os.getenv('CHROMIUM_BIN'), args=[
                '--no-sandbox', '--disable-dev-shm-usage', '--use-angle=swiftshader', '--enable-unsafe-swiftshader'])
            page = browser.new_page(viewport={'width': 1500, 'height': 1050}, locale='zh-CN')
            errors = report['browser_errors'] = []
            page.on('pageerror', lambda error: errors.append(str(error)))
            page.set_default_timeout(25000)
            try:
                verify(out, root, client, page, bridge, report)
                verify_accept_recovery(root, client, page, report)
                verify_block_name_export(out, client, page, report)
            except Exception:
                page.screenshot(path=out / 'failure.png', timeout=5000)
                raise
            finally:
                browser.close()
        report['status'] = 'done'
    except BaseException as exc:
        report.update(status='failed', error=str(exc))
        raise
    finally:
        save()
        print(record, flush=True)


if __name__ == '__main__':
    run(Path(sys.argv[1]).resolve())
