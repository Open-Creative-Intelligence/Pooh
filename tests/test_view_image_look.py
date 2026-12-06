import json,tempfile,unittest
from pathlib import Path
import numpy as np
from PIL import Image
from spatial_harness.app import view_image_look as look
from spatial_harness.agent import view_image_plan as plan,view_image_runtime as runtime

class Appearance(unittest.TestCase):
    def camera(self,x=0):
        p=np.array([[1,0,0,0],[0,1,0,0],[0,0,-1.02,-.202],[0,0,-1,0]])
        return dict(position=[x,0,0],quaternion=[0,0,0,1],projection_matrix=p.T.flatten().tolist(),width=32,height=32,time_seconds=0)
    def test_new_view_depth_occlusion_and_unknown_surfaces(self):
        depth=np.full((32,32),2.);ids=np.ones((32,32),int);mask=np.ones((32,32),bool)
        row=dict(camera=self.camera(),resolution=1024,depth=depth,rgb=np.full((32,32,3),[0,180,170],dtype=np.uint8),cards=[dict(label='gate',bits=mask)])
        projected=look.reproject(self.camera(.5),depth,ids,[dict(id=1,asset_label='gate')],[row])
        self.assertGreater((projected[...,3]>0).sum(),500)
        self.assertGreater((projected[...,3]==0).sum(),0)
        self.assertTrue(np.all(projected[projected[...,3]>0,:3]==[0,180,170]))
        row['depth']=np.ones((32,32));self.assertFalse(look.reproject(self.camera(),depth,ids,[dict(id=1,asset_label='gate')],[row])[...,3].any())
    def test_masks_cards_colour_warning_and_prompt(self):
        with tempfile.TemporaryDirectory() as tmp:
            f=Path(tmp);a=np.zeros((32,32,3),np.uint8);a[4:28,8:24,2]=1;Image.fromarray(a).save(f/'ids.png')
            # ID encoding is big-endian RGB.
            Image.new('RGB',(64,64),(0,180,170)).save(f/'result.png');Image.new('L',(32,32),255).save(f/'depth.png')
            task=dict(scene={'sha256':'scene'},camera=self.camera(),depth_encoding={'z_min':2,'z_max':2},objects=[dict(id=1,asset_label='gate')],results=[dict(path='result.png',sha256='result')])
            cs=look.establish(f,task,0);self.assertEqual(len(cs),1);self.assertEqual(cs[0]['box'],[8,4,24,28])
            task['references']=[dict(path=cs[0]['path'],purpose='design-card',person='gate',look_key=cs[0]['key'])]
            self.assertFalse(look.check(f,task,f/'result.png')[0]['warning'])
            Image.new('RGB',(32,32),(220,220,0)).save(f/'changed.png');self.assertTrue(look.check(f,task,f/'changed.png')[0]['warning'])
            text=plan.instruction(dict(mode='new_view',images=[dict(role='design-card',purpose='design',person='gate')]))
            self.assertIn('gate 必须与外观卡 1 一致',text);self.assertIn('established-look images',runtime.RULES)

    def test_visible_cards_opt_out_and_version_scope(self):
        from spatial_harness.core import Workspace
        with tempfile.TemporaryDirectory() as tmp:
            ws=Workspace(tmp);folder=ws.path('evidence/view-images/'+'a'*32);folder.mkdir(parents=True)
            a=np.zeros((32,32,3),np.uint8);a[4:28,8:24,2]=1;Image.fromarray(a).save(folder/'ids.png')
            Image.new('L',(32,32),255).save(folder/'depth.png');Image.new('RGB',(32,32),(0,180,170)).save(folder/'result.png')
            obj=dict(id=1,asset_label='gate');t=dict(id='a'*32,scene={'sha256':'scene'},camera=self.camera(),depth_encoding={'z_min':2,'z_max':2},objects=[obj],results=[dict(path='result.png',sha256='result',accepted=True)])
            cs=look.establish(folder,t,0);(folder/'task.json').write_text(json.dumps(t))
            out=ws.path('evidence/view-images/'+'b'*32);out.mkdir();Image.new('L',(32,32),255).save(out/'depth.png')
            args=(ws,out,self.camera(.2),{'visible':[obj]},(a[:,:,2]>0).astype(int),t['depth_encoding'])
            refs=look.prepare(*args,'scene',excluded=[]);self.assertEqual([r['purpose'] for r in refs],['established-look','design-card'])
            self.assertEqual(look.prepare(*args,'scene',excluded=[cs[0]['key']]),[])
            self.assertEqual(look.prepare(*args,'different',excluded=[]),[])
            self.assertEqual(look.prepare(*args,'scene',enabled=False),[])

    def test_gate_colour_threshold_for_relative_parts(self):
        height, width = 80, 40
        bars = np.tile([True, False, False, True], width // 4)
        mask = np.repeat(bars[None, :], height, axis=0)
        teal, yellow = (0, 180, 170), (220, 220, 0)

        # A closer view and the appearance card have different pixel dimensions.
        card = np.zeros((height, width, 4), dtype=np.uint8)
        card[..., :3] = teal
        card[..., 3] = mask * 255
        card = card.repeat(2, axis=0).repeat(2, axis=1)

        baseline = np.full((height, width, 3), (90, 90, 90), dtype=np.uint8)
        baseline[mask] = teal
        established = baseline.copy()
        y, x = np.nonzero(mask[:height // 2])
        # Recolour 52.5% and about 34.4% of the visible upper bars.
        baseline[y[:420], x[:420]] = yellow
        established[y[:275], x[:275]] = yellow

        changed = look.part_colours(baseline, mask, card)
        preserved = look.part_colours(established, mask, card)
        self.assertEqual([p['part'] for p in changed if p['warning']], ['upper'])
        self.assertFalse(any(p['warning'] for p in preserved))
        self.assertAlmostEqual(changed[0]['colour_distance'], .525, places=3)
        self.assertAlmostEqual(preserved[0]['colour_distance'], .344, places=3)
        self.assertEqual(changed[0]['box'], [0, 0, 1, .5])
