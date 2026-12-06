"""Choose and prepare one project-owned photograph for Blender material sampling."""

import asyncio
import json
import os
from pathlib import Path
import re
import shutil
from tempfile import TemporaryDirectory

from starlette.responses import JSONResponse
from starlette.routing import Route

from spatial_harness.agent import edit_context
from spatial_harness.core import Workspace

from spatial_harness.scene.white_model import set_output_profile


IMAGE_PATH = 'evidence/reference-material-source.npz'
PROFILE = 'renderable_3d'
GUIDANCE = '''
Reference colors are enabled. Read the primary photograph specified in
evidence/brief.json under reference_materials. Use other photos for geometry;
the primary photo decides the color of each visible object and part. Give a
small person's clothing, and any small but relevant prop, its own editable mesh
or material slot. Use a source camera tagged pooh_source="image" and
pooh_source_image set to the primary photo or its registered evidence alias.
Fit it against the photo, even on projects without GPU evidence. When exact
registration is unavailable or a small part projects poorly, set the mesh's
pooh_reference_regions property to {"0": [left, top, right, bottom]} using an
interior crop of the corresponding surface in the primary photo (normalized
top-left coordinates, keys are material slot indices). Record unseen surfaces
as inferred. Preserve already assigned materials when moving, animating, or
duplicating the same character. For a duplicate, copy the source parts with
their materials; for a requested local color edit, make that part's material
single-user before editing it. Keep the geometry and all other colors intact.
'''


def primary_candidates(project):
    stills = [ref for ref in project.get('references', []) if not ref.get('source_video')]
    uploaded = [ref for ref in stills if 'reconstruction_frame' not in ref]
    if uploaded or project.get('videos'):
        return uploaded
    return stills


def set_primary(project, reference_id, *, enable=False):
    primary = next((ref for ref in primary_candidates(project) if ref['id'] == reference_id), None)
    if primary is None:
        raise ValueError('Select an uploaded reference photo from this project.')
    settings = project.setdefault('reference_materials', {})
    settings['primary_id'] = primary['id']
    if enable:
        settings['enabled'] = True
    return primary


def branch_source(project, branch):
    settings = project.get('reference_materials') or {}
    if not settings.get('enabled'):
        return None
    primary = next((ref for ref in primary_candidates(project) if ref['id'] == settings.get('primary_id')), None)
    if primary is None:
        raise ValueError('Select a primary reference photo before generating reference materials.')
    aliases = [path for ref in project.get('references', []) if ref.get('source_reference_id') == primary['id']
               for path in (ref['path'], ref.get('registered_image')) if path]
    if primary.get('registered_image'):
        aliases.append(primary['registered_image'])
    prepare_pixels(branch.path(primary['path']), branch.path(IMAGE_PATH))
    set_output_profile(branch.root, PROFILE)
    brief_path = branch.path('evidence/brief.json')
    brief = json.loads(brief_path.read_text())
    settings = {'primary_id': primary['id'], 'photo': primary['path'], 'registered_images': aliases,
                'pixels': IMAGE_PATH}
    brief['reference_materials'] = settings
    brief_path.write_text(json.dumps(brief, ensure_ascii=False, indent=2))
    return settings


def prepare_pixels(path: Path, destination: Path):
    """Give Blender oriented sRGB pixels without requiring Pillow in Blender's Python."""
    from io import BytesIO
    import numpy as np
    from PIL import Image, ImageCms, ImageOps

    try:
        with Image.open(path) as original:
            photo = ImageOps.exif_transpose(original)
            photo.thumbnail((1920, 1920), Image.Resampling.LANCZOS)
            alpha = photo.convert('RGBA').getchannel('A')
            profile = photo.info.get('icc_profile')
            if profile:
                try:
                    photo = ImageCms.profileToProfile(photo, BytesIO(profile), ImageCms.createProfile('sRGB'),
                                                      outputMode='RGB')
                except (ImageCms.PyCMSError, OSError, ValueError):
                    photo = photo.convert('RGB')
            photo = photo.convert('RGBA')
            photo.putalpha(alpha)
            np.savez_compressed(destination, pixels=np.asarray(photo))
    except (OSError, Image.DecompressionBombError) as exc:
        raise ValueError('The primary reference photo could not be read.') from exc


def material_routes(store, guard, body, allow_execution):
    from spatial_harness.blender import blender_session
    from spatial_harness.blender.reference_materials import REPORT

    def palette(ws):
        path = ws.path('work/' + REPORT)
        return json.loads(path.read_text()) if path.is_file() else {'materials': [], 'unmatched': []}

    async def handle(request):
        pid = request.path_params['pid']
        if request.method == 'GET':
            return JSONResponse(palette(store.ws(pid)))
        await guard(request)
        data = await body(request, 4096)
        project = store.project(pid)
        if store.busy(pid) or project['version'] != data.get('version'):
            raise ValueError('Wait for the current edit or reload the latest scene version.')
        action = data.get('action')
        if action in ('primary', 'enable'):
            set_primary(project, data.get('reference_id'), enable=action == 'enable')
            if action == 'enable':
                set_output_profile(store.ws(pid).root, PROFILE)
            store.save(project)
            return JSONResponse(project)
        if action not in ('apply', 'override') or not allow_execution or not project.get('model'):
            raise ValueError('Open an editable scene before changing its materials.')
        if not (project.get('reference_materials') or {}).get('enabled'):
            raise ValueError('Enable reference colors before changing reference materials.')

        ws = store.ws(pid)
        override = None
        if action == 'override':
            object_id, slot, color = data.get('object_id'), data.get('slot'), data.get('color')
            if (type(slot) is not int or not re.fullmatch(r'#[0-9a-fA-F]{6}', str(color)) or
                    not any(row['object_id'] == object_id and row['slot'] == slot for row in palette(ws)['materials'])):
                raise ValueError('Select a valid object material and color.')
            override = {'object_id': object_id, 'slot': slot,
                        'color': [int(color[i:i+2], 16) / 255 for i in (1, 3, 5)]}

        key = (pid, 'reference_materials')
        store.tasks[key] = asyncio.current_task()
        try:
            digest = edit_context.scene_digest(ws)
            with TemporaryDirectory(prefix='reference-materials-', dir=ws.path('logs')) as directory:
                branch = Workspace(directory)
                shutil.copytree(ws.root / 'work', branch.root / 'work', dirs_exist_ok=True)
                shutil.copy2(ws.path('evidence/brief.json'), branch.path('evidence/brief.json'))
                if action == 'apply':
                    primary = next(ref for ref in primary_candidates(project)
                                   if ref['id'] == project['reference_materials']['primary_id'])
                    photo = branch.path(primary['path'])
                    photo.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(ws.path(primary['path']), photo)
                    branch_source(project, branch)
                else:
                    set_output_profile(branch.root, PROFILE)
                def save_materials():
                    try:
                        return blender_session.request(branch, os.getenv('BLENDER_BIN', 'blender'),
                                                       'reference_materials', override=override)
                    finally:
                        blender_session.stop(branch)

                write = asyncio.create_task(asyncio.to_thread(save_materials))
                try:
                    result = await asyncio.shield(write)
                except asyncio.CancelledError:
                    await asyncio.gather(write, return_exceptions=True)
                    raise
                except (OSError, RuntimeError) as exc:
                    ws.log('reference_material_edit_failed', error=str(exc))
                    raise ValueError('Blender could not save the reference materials.') from exc
                if not result.get('ok'):
                    ws.log('reference_material_edit_failed', error=result.get('error', 'Blender did not return a result.'))
                    raise ValueError('Blender could not save the reference materials.')
                if result.get('no_scene_change'):
                    if action == 'apply' and not palette(branch)['materials']:
                        raise ValueError('No visible photo regions matched this scene. Generate a version with the primary photo registered.')
                    return JSONResponse(project)
                current = store.project(pid)
                if current['version'] != project['version'] or edit_context.scene_digest(ws) != digest:
                    raise ValueError('The scene changed while the materials were being prepared. Reload and try again.')
                label = 'Reference colors applied' if action == 'apply' else 'Object color edited'
                return JSONResponse(store.adopt_work(current, branch.root / 'work', label))
        finally:
            store.tasks.pop(key, None)

    return [Route('/api/projects/{pid}/reference-materials', handle, methods=['GET', 'POST'])]
