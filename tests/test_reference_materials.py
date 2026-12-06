import colorsys
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import numpy as np
from PIL import Image
from starlette.testclient import TestClient

from spatial_harness.app.workbench import create_app
from spatial_harness.blender.reference_materials import distinguish, representative


def png(color):
    output = BytesIO()
    Image.new('RGB', (32, 24), color).save(output, 'PNG')
    return output.getvalue()


class ReferenceColorsTests(unittest.TestCase):
    def test_representative_ignores_shadow_specular_and_competing_hue(self):
        garment = (44, 121, 133)
        samples = [garment] * 16 + [(17, 37, 48)] * 5 + [(247, 251, 255)] * 5 + [(207, 162, 64)] * 3
        self.assertTrue(np.allclose(representative(samples), np.array(garment) / 255))

    def test_contrast_keeps_hue_and_saturation(self):
        foreground = (.31, .45, .41)
        covered = distinguish(foreground, (.32, .46, .40))
        before, after = [colorsys.rgb_to_hsv(*rgb) for rgb in (foreground, covered)]
        self.assertTrue(np.allclose(before[:2], after[:2]))
        self.assertAlmostEqual(abs(before[2] - after[2]), .08)
        self.assertEqual(distinguish(foreground, (.86, .65, .25)), foreground)

    def test_only_image_import_defaults_on_and_primary_choice_is_project_scoped(self):
        with TemporaryDirectory() as tmp, TestClient(create_app(Path(tmp))) as client:
            token = client.get('/api/bootstrap').json()['token']
            client.headers['x-workbench-token'] = token
            fresh = client.post('/api/projects', content=b'glTF-seed', headers={'x-source-kind': 'image'}).json()
            legacy = client.post('/api/projects', content=b'glTF-seed').json()
            assert fresh['reference_materials'] == {'enabled': True, 'primary_id': None}
            assert 'reference_materials' not in legacy
            base = f"/api/projects/{fresh['id']}"
            old = f"/api/projects/{legacy['id']}"
            first = client.post(base + '/references', content=png('teal')).json()
            second = client.post(base + '/references', content=png('orange')).json()
            own = client.post(old + '/references', content=png('purple')).json()
            assert client.get(base).json()['project']['reference_materials']['primary_id'] == first['id']
            settings = base + '/reference-materials'
            selection = {'version': fresh['version'], 'action': 'primary'}
            assert client.post(settings, json={**selection, 'reference_id': own['id']}).status_code == 400
            chosen = client.post(settings, json={**selection, 'reference_id': second['id']}).json()
            assert chosen['reference_materials'] == {'enabled': True, 'primary_id': second['id']}
            untouched = client.get(old).json()['project']
            assert 'reference_materials' not in untouched
            assert client.post(old + '/reference-materials', json={
                'version': untouched['version'], 'action': 'enable', 'reference_id': own['id']
            }).json()['reference_materials'] == {'enabled': True, 'primary_id': own['id']}
