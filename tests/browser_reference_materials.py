"""Build two disposable photo projects and verify their saved Blender and GLB colors."""

import asyncio
import base64
import json
import os
from pathlib import Path
import struct
import subprocess
import sys
import time

import httpx
import numpy as np
from PIL import Image, ImageDraw

from browser_director_timing import BrowserBridge, local_site
from spatial_harness.blender import blender_session
from spatial_harness.blender.reference_materials import linear


SIZE = (640, 400)
PIECES = {
    'Ground': ((0, 218, 640, 399), 11.8, .2),
    'Farmhouse': ((67, 90, 294, 261), 11.2, .85),
    'Gate': ((212, 188, 256, 260), 10.9, .1),
    'Hedge': ((338, 143, 599, 269), 11.05, .48),
    'WorkerCoat': ((476, 282, 488, 298), 10.1, .08),
    'WorkerTrousers': ((477, 298, 487, 310), 10.12, .07),
    'WorkerHead': ((479, 275, 486, 282), 10.09, .06),
}
PALETTES = (
    ('Harvest', ['#c6a745', '#bc7151', '#3e6e5a', '#536534', '#277e91', '#483a69', '#c19977']),
    ('Twilight', ['#8c8691', '#677a9e', '#99304d', '#314f68', '#e76649', '#385670', '#a67859']),
)


class FixtureBridge(BrowserBridge):
    def require_idle(self):
        return None


def reference(path, colors):
    photo = Image.new('RGB', SIZE, '#9ab8c9')
    draw = ImageDraw.Draw(photo)
    for (box, _, _), color in zip(PIECES.values(), colors):
        x0, y0, x1, y1 = box
        draw.rectangle((x0, y0, x1 - 1, y1 - 1), fill=color)
    x0, y0, x1, y1 = PIECES['WorkerCoat'][0]
    draw.rectangle((x0, y0, x1 - 1, y0 + 1), fill='#e7edf1')
    draw.rectangle((x0, y1 - 2, x1 - 1, y1 - 1), fill='#23242a')
    photo.save(path)


def scene_script(primary):
    return f'''
import bpy
from math import pi

scene = bpy.context.scene
scene.render.resolution_x, scene.render.resolution_y = {SIZE!r}
scene.render.fps = 24
scene.frame_end = 25
bpy.ops.object.camera_add(location=(0, -10, 0), rotation=(pi / 2, 0, 0))
camera = bpy.context.object
camera.name = 'Reference Camera'
camera.data.lens = camera.data.sensor_width = 36
camera['pooh_source'] = 'image'
camera['pooh_source_image'] = {primary!r}
camera['pooh_source_width'], camera['pooh_source_height'] = {SIZE!r}
scene.camera = camera

actor = bpy.data.objects.new('FieldWorker', None)
actor['pooh_actor'] = True
actor['asset_id'] = 'field-worker'
actor['asset_label'] = 'Field Worker'
scene.collection.objects.link(actor)
for name, ((left, top, right, bottom), depth, thickness) in {PIECES!r}.items():
    width, height = {SIZE!r}
    units = depth / width
    location = (((left + right - width) / 2) * units, depth - 10 + thickness / 2,
                ((height - top - bottom) / 2) * units)
    bpy.ops.mesh.primitive_cube_add(size=1, location=location)
    part = bpy.context.object
    part.name = name
    part.dimensions = ((right-left)*units, thickness, (bottom-top)*units)
    if name == 'WorkerHead':
        part['pooh_reference_regions'] = {{'0': [(left+1)/width, (top+1)/height, (right-1)/width, (bottom-1)/height]}}
    if name.startswith('Worker'):
        part.parent = actor
actor.keyframe_insert('location', frame=1)
actor.location.x = .4
actor.keyframe_insert('location', frame=25)
scene.frame_set(1)
'''


def build(ws, recorder):
    brief = json.loads(ws.path('evidence/brief.json').read_text())
    feedback = json.loads(ws.path('evidence/feedback.json').read_text())
    source = brief.get('reference_materials')
    primary = source['photo'] if source else feedback['references'][0]['path']
    if source:
        assert brief['output_profile'] == 'renderable_3d'
        assert feedback['references'][0]['path'] == primary
    recorder.append({'primary': primary, 'reference_colors': bool(source)})
    ws.path('work/photo_fixture.py').write_text(scene_script(primary))
    run = lambda script: blender_session.request(ws, os.environ['BLENDER_BIN'], 'execute', script=script)
    first = run('work/photo_fixture.py')
    assert first['ok'], first
    if source:
        ws.path('work/copy_fixture.py').write_text('''
import bpy

original = bpy.data.objects['WorkerCoat']
double = original.copy()
double.name = 'CopiedCoat'
double.parent = None
double.location.x += 6
bpy.context.scene.collection.objects.link(double)
''')
        second = run('work/copy_fixture.py')
        assert second['ok'], second
    return 'Fixture geometry saved by Blender.'


def import_photos(page, client, files, *, primary=None):
    earlier = page.evaluate('state.project?.id??null')
    page.evaluate('window.poohImportDialog.open()')
    page.locator('#import-files').set_input_files(files)
    select = page.locator('#import-primary-photo')
    assert select.input_value() == '0'
    if primary is not None:
        select.select_option(str(primary))
    page.locator('#import-dialog [data-act=import]').click()
    page.wait_for_function('before=>state.project?.id&&state.project.id!==before', arg=earlier)
    page.wait_for_function('count=>state.project?.references?.length===count', arg=len(files))
    pid = page.evaluate('state.project.id')
    project = client.get(f'/api/projects/{pid}').raise_for_status().json()['project']
    chosen = next(ref for ref in project['references'] if ref['id'] == project['reference_materials']['primary_id'])
    assert chosen['name'] == files[primary or 0].name
    assert project['reference_materials']['enabled'] is True
    return project


def generate(client, project, photo):
    base = f"/api/projects/{project['id']}"
    feedback = client.post(base + '/feedback', json={
        'instruction': 'Build the fixture scene from the reference photo.', 'version': project['version'],
        'layer': 'model', 'mark': {'mode': 'none'}, 'camera': {'output_profile': 'white_model'},
        'reference_ids': [project['references'][0]['id']],
        'screenshot': 'data:image/png;base64,' + base64.b64encode(photo.read_bytes()).decode(),
    }).raise_for_status().json()
    job = client.post(base + '/jobs', json={'feedback_id': feedback['id'], 'engine': 'codex', 'backend': 'codex'}).raise_for_status().json()
    start = time.monotonic()
    while time.monotonic() - start < 165:
        detail = client.get(base).raise_for_status().json()
        item = next(row for row in detail['jobs'] if row['id'] == job['id'])
        if item['status'] not in ('queued', 'running'):
            assert item['status'] == 'review', item
            client.post(base + '/jobs/' + job['id'], json={'action': 'accept'}).raise_for_status()
            return client.get(base).raise_for_status().json()['project']
        time.sleep(.3)
    raise TimeoutError('The Blender fixture did not reach review.')


def glb_colors(data):
    length, chunk = struct.unpack_from('<I4s', data, 12)
    assert chunk == b'JSON'
    doc = json.loads(data[20:20+length])
    meshes, materials = doc['meshes'], doc['materials']
    return {node['name']: materials[meshes[node['mesh']]['primitives'][0]['material']]
            ['pbrMetallicRoughness']['baseColorFactor'][:3] for node in doc['nodes']
            if 'mesh' in node and 'material' in meshes[node['mesh']]['primitives'][0]}


def sample_view(page):
    return page.evaluate('''() => {
        const coat = model.getObjectByName('WorkerCoat');
        const render = renderer.render;
        let visible = false;
        renderer.render = function (...args) {
            if (args[0] === scene) visible ||= coat.visible && coat.material.visible;
            return render.apply(this, args);
        };
        try { draw(); } finally { renderer.render = render; }
        return {color:coat.material.color.toArray(), camera:camera.position.toArray(),
                position:coat.getWorldPosition(new THREE.Vector3()).toArray(), visible};
    }''')


def show(page, url, project):
    page.goto(url + '/?project=' + project['id'], wait_until='domcontentloaded')
    page.wait_for_function('window.workbenchReady&&model?.getObjectByName("WorkerCoat")')
    textured = page.locator('#viewport-views [data-view=textured]')
    assert textured.get_attribute('aria-pressed') == 'true'


def verify_legacy(client, page, photo):
    seed = bytes(page.evaluate('Array.from(new Uint8Array(emptySceneGLB()))'))
    project = client.post('/api/projects', content=seed, headers={'x-title': 'Legacy fixture'}).raise_for_status().json()
    base = f'/api/projects/{project["id"]}'
    client.post(base + '/references', content=photo.read_bytes(), headers={'x-filename': photo.name}).raise_for_status()
    project = client.get(base).raise_for_status().json()['project']
    assert 'reference_materials' not in project
    project = generate(client, project, photo)
    before = glb_colors(client.get(base + '/files/work/scene.glb').raise_for_status().content)
    show(page, str(client.base_url).rstrip('/'), project)
    page.evaluate('''() => { $('reference-panel').hidden=false; renderReferences(); }''')
    page.evaluate('poohI18n.set("en")')
    assert page.locator('#reference-material-enable').inner_text() == 'Match reference colors'
    page.evaluate('poohI18n.set("zh")')
    assert page.locator('#reference-material-enable').inner_text() != 'Match reference colors'
    page.locator('#reference-material-enable').click()
    page.wait_for_function('state.project.reference_materials?.enabled')
    assert client.get(base).json()['project']['version'] == project['version']
    page.locator('#reference-material-apply').click()
    page.wait_for_function('v=>state.project.version!==v', arg=project['version'], timeout=90000)
    after = glb_colors(client.get(base + '/files/work/scene.glb').raise_for_status().content)
    np.testing.assert_allclose(after['WorkerCoat'], [linear(x / 255) for x in (39, 126, 145)], atol=.012)
    assert before['WorkerCoat'] != after['WorkerCoat']
    return {'id': project['id'], 'opted_in': True, 'before': before['WorkerCoat'], 'after': after['WorkerCoat']}


def verify(out, root, client, page, report, photos):
    url = str(client.base_url).rstrip('/')
    page.goto(url, wait_until='domcontentloaded')
    page.wait_for_function('state.boot&&window.poohImportDialog')
    report['projects'] = []
    projects = []
    for i, (name, colors) in enumerate(PALETTES):
        selected = [photos[0]] if i == 0 else [photos[0], photos[1]]
        project = import_photos(page, client, selected, primary=None if i == 0 else 1)
        project = generate(client, project, photos[i])
        pid = project['id']
        projects.append(project)
        show(page, url, project)
        page.locator('#viewport canvas').first.screenshot(path=out / f'{name}-materials.png')
        original = glb_colors(client.get(f'/api/projects/{pid}/files/{project["model"]}').raise_for_status().content)
        for part, value in zip(PIECES, colors):
            want = [linear(int(value[n:n+2], 16) / 255) for n in (1, 3, 5)]
            np.testing.assert_allclose(original[part], want, atol=.012, err_msg=part)
        np.testing.assert_allclose(original['WorkerCoat'], original['CopiedCoat'], atol=1e-7)
        report['projects'].append({'id': pid, 'photo': photos[i].name, 'model_colors': original})
    first = projects[0]
    show(page, url, first)
    initial = sample_view(page)
    page.evaluate('''() => {releaseViewCamera(); yaw += .48; draw(); window.spatialSceneAnimation.seek(.6);}''')
    moved = sample_view(page)
    assert initial['camera'] != moved['camera'] and initial['position'] != moved['position'], (initial, moved)
    assert initial['visible'] and moved['visible'], (initial, moved)
    page.locator('#viewport canvas').first.screenshot(path=out / 'Harvest-new-camera.png')
    np.testing.assert_allclose(initial['color'], moved['color'], atol=1e-7)
    page.locator('#viewport-views [data-view=white]').click()
    assert page.locator('#viewport-views [data-view=white]').get_attribute('aria-pressed') == 'true'
    show(page, url, first)
    reopened = sample_view(page)
    assert reopened['visible'], reopened
    np.testing.assert_allclose(initial['color'], reopened['color'], atol=1e-7)
    with page.expect_download() as exported:
        page.locator('#export').dispatch_event('click')
    glb_path = out / 'Harvest-exported.glb'
    exported.value.save_as(glb_path)
    exported_colors = glb_colors(glb_path.read_bytes())
    np.testing.assert_allclose(initial['color'], exported_colors['WorkerCoat'], atol=1e-7)
    blend_check = subprocess.run([os.environ['BLENDER_BIN'], '--background',
        str(root / first['id'] / 'work' / 'scene.blend'), '--python-expr',
        'import bpy,json; m=bpy.data.objects["WorkerCoat"].material_slots[0].material; '
        'n=next(n for n in m.node_tree.nodes if n.type=="BSDF_PRINCIPLED"); '
        'print("COAT="+json.dumps(list(n.inputs["Base Color"].default_value)[:3]))'],
        check=True, capture_output=True, text=True, timeout=40)
    saved_color = json.loads(next(line[5:] for line in blend_check.stdout.splitlines() if line.startswith('COAT=')))
    np.testing.assert_allclose(initial['color'], saved_color, atol=1e-7)
    report['coat_checks'] = {'original_view': initial, 'new_view_and_time': moved, 'reopened': reopened,
                             'exported_glb': exported_colors['WorkerCoat'], 'saved_blender': saved_color}

    endpoint = f'/api/projects/{first["id"]}/reference-materials'
    locked = client.get(endpoint).raise_for_status().json()['materials']
    coat = next(row for row in locked if row['object'] == 'WorkerCoat')
    copy = next(row for row in locked if row['object'] == 'CopiedCoat')
    assert copy['object_id'] != coat['object_id']
    reply = client.post(endpoint, json={'action': 'override', 'version': first['version'], 'color': '#51ae64',
                                       'object_id': coat['object_id'], 'slot': coat['slot']}).raise_for_status().json()
    assert reply['version'] != first['version']
    later = glb_colors(client.get(f'/api/projects/{first["id"]}/files/work/scene.glb').raise_for_status().content)
    assert later['WorkerCoat'] != exported_colors['WorkerCoat']
    assert all(later[name] == exported_colors[name] for name in later if name != 'WorkerCoat')
    report['single_part_override'] = {'changed': 'WorkerCoat', 'untouched': sorted(set(later) - {'WorkerCoat'})}
    second = projects[1]
    second_base = f'/api/projects/{second["id"]}'
    source = second['references'][0]['id']
    settings = {'version': second['version'], 'reference_id': source}
    client.post(second_base + '/reference-materials', json={**settings, 'action': 'primary'}).raise_for_status()
    applied = client.post(second_base + '/reference-materials', json={**settings, 'action': 'apply'}).raise_for_status().json()
    assert applied['version'] == second['version']
    after = glb_colors(client.get(second_base + '/files/work/scene.glb').raise_for_status().content)
    assert after == report['projects'][1]['model_colors']
    report['palette_locked_after_primary_change'] = True
    report['legacy_opt_in'] = verify_legacy(client, page, photos[0])


def main(out):
    out.mkdir(parents=True, exist_ok=False)
    root = out / 'workbench'
    os.environ['SPATIAL_NEW_PROJECT_STORAGE'] = str(root)
    report = {'status': 'running', 'fixture': 'two synthetic reference photos, Blender fixture geometry',
              'paid_model_calls': 0, 'runner': [], 'browser_errors': []}
    record = out / 'run-record.json'

    async def runner(ws, context, backend, orchestrator, event):
        return await asyncio.to_thread(build, ws, report['runner'])

    def save():
        record.write_text(json.dumps(report, indent=2) + '\n')

    save()
    try:
        from playwright.sync_api import sync_playwright

        photos = [out / f'{name}-reference.png' for name, _ in PALETTES]
        for photo, (_, colors) in zip(photos, PALETTES):
            reference(photo, colors)
        with local_site(root, FixtureBridge(), runner=runner) as url, httpx.Client(base_url=url, timeout=90) as client, sync_playwright() as pw:
            client.headers['x-workbench-token'] = client.get('/api/bootstrap').raise_for_status().json()['token']
            browser = pw.chromium.launch(executable_path=os.getenv('CHROMIUM_BIN'), args=[
                '--no-sandbox', '--disable-dev-shm-usage', '--use-angle=swiftshader', '--enable-unsafe-swiftshader'])
            page = browser.new_page(viewport={'width': 1500, 'height': 1000}, accept_downloads=True)
            page.on('pageerror', lambda error: report['browser_errors'].append(str(error)))
            page.set_default_timeout(30000)
            try:
                verify(out, root, client, page, report, photos)
                assert not report['browser_errors'], report['browser_errors']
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
    main(Path(sys.argv[1]).resolve())
