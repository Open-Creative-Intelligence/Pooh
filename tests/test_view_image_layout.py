"""Coarse guide geometry, source-time expression evidence and mode contracts."""
import json,tempfile,unittest
from pathlib import Path
import numpy as np
from PIL import Image
from spatial_harness.core import Workspace
from spatial_harness.app import view_image_layout as layout,view_image_expression as expression
from spatial_harness.agent import view_image_plan as plan,view_image_runtime as runtime
from test_view_images import ViewImages


class LayoutGuides(unittest.TestCase):
    def test_head_and_hand_simplified_at_same_grid_with_occluder_protected(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);w=h=100
            camera=dict(width=w,height=h,position=[0,0,0],quaternion=[0,0,0,1],projection_matrix=np.eye(4).flatten().tolist())
            raw=np.full((h,w,3),65,np.uint8);ids=np.zeros((h,w),int);ids[10:50,30:70]=1;ids[60:80,60:80]=1;ids[10:50,63:70]=2
            raw[ids==1]=np.indices((h,w)).sum(0)[ids==1,None]%2*255;raw[ids==2]=[10,20,30]
            Image.fromarray(raw).save(root/'render.png');Image.new('L',(w,h),150).save(root/'depth.png')
            original=(root/'render.png').read_bytes()
            row=dict(detail_regions=[dict(kind='head',min=[-.4,0,-2],max=[.4,.8,-1]),dict(kind='hand',min=[.2,-.6,-2],max=[.6,-.2,-1])])
            scene=dict(visible=[dict(id=1,person=True,asset_label='A',colour_rgb=[230,45,45])])
            report=layout.simplify(root,camera,scene,{1:row},ids,'moderate')
            out=np.array(Image.open(root/'render-layout.png'))
            self.assertEqual(out.shape,raw.shape);self.assertEqual((root/'render.png').read_bytes(),original)
            self.assertTrue(np.all(out[30,50]==190));self.assertTrue(np.all(out[70,70]==190))
            # No replacement on the occluding object's interior (only the overall mild blur applies).
            self.assertTrue(np.allclose(out[30,67],[10,20,30],atol=4))
            self.assertEqual([r['kind'] for r in report['regions']],['head','hand'])
            with Image.open(root/'colour-ids-layout.png') as im:self.assertEqual(im.size,(w,h))
            layout.simplify(root,camera,scene,{1:row},ids,'strict')
            self.assertEqual((root/'render.png').read_bytes(),original)

    def test_priority_is_across_controls_and_references(self):
        refs=[dict(purpose=k,name=k+str(i)) for i,k in enumerate(['identity']*4+['expression']*4+['setting','style','consistency'])]
        refs[-2]['manual']=True
        kept,controls,dropped=layout.allocate(refs,['render','colour-ids','source-colour','depth','skeleton'],'new_view')
        self.assertEqual(controls,['render','colour-ids','source-colour'])
        self.assertEqual([r['purpose'] for r in kept],['identity']*4+['expression']*3)
        self.assertEqual(len(kept)+len(controls),10)
        self.assertTrue(all('priority' in r['reason'] for r in dropped))

    def test_nearest_visible_expression_frame_not_sharpest_or_invisible(self):
        with tempfile.TemporaryDirectory() as tmp:
            ws=Workspace(tmp);bundle=ws.path('evidence/reconstruction');bundle.mkdir(parents=True)
            frames=[];observations=[]
            for i,t in enumerate([0,.9,1.1,2]):
                Image.new('RGB',(100,100),(i*50,0,0)).save(bundle/f'f{i}.png')
                mask=Image.new('L',(100,100));
                if i!=1:mask.paste(255,(20,10,80,90))
                mask.save(bundle/f'm{i}.png');frames.append(dict(index=i,image=f'f{i}.png',time_seconds=t));observations.append(dict(frame_index=i,mask=f'm{i}.png'))
            scene=dict(visible=[dict(id=1,track='cat',animal=True,asset_label='cat'),dict(id=2,track='missing',person=True,asset_label='missing')])
            refs,missing=expression.choose(ws,bundle,dict(frames=frames,objects=[dict(id='cat',frames=observations)]),scene,.91)
            self.assertEqual(refs[0]['sample_index'],2);self.assertEqual(refs[0]['time_seconds'],1.1)
            self.assertEqual(refs[0]['crop_fraction'],[.2,.1,.8,.58]);self.assertEqual(missing[0]['person'],'missing')

    def test_prompt_mode_and_role_contract(self):
        for strength in layout.STRENGTHS:
            controls=['colour-ids','depth','skeleton'] if strength=='loose' else ['render','colour-ids']
            p=dict(mode='new_view',layout_strength=strength,layout_meaning=layout.MEANINGS[strength],images=plan.ordered('new_view',[],controls),cast=[])
            text=plan.instruction(p)
            if strength=='strict':self.assertIn('precise silhouettes',text)
            else:
                self.assertNotIn('strict',text.lower());self.assertNotIn('precise silhouettes',text.lower());self.assertIn('crude placeholders',text)
            self.assertIn('crude placeholders',runtime.RULES)
            self.assertIn('identity and expression details from references',runtime.RULES)


class LayoutRoutes(ViewImages):
    def test_default_strength_strict_edit_and_loose_without_render(self):
        r=self.client.post(self.url,headers=self.headers,json=self.data);self.assertEqual(r.status_code,201,r.text)
        self.assertEqual(r.json()['layout_strength'],'strict')
        self.assertEqual(r.json()['plan']['images'][0]['path'],'render.png')
        r=self.client.post(self.url,headers=self.headers,json={**self.data,'layout_strength':'strict'})
        self.assertEqual(r.json()['plan']['images'][0]['path'],'render.png')
        r=self.client.post(self.url,headers=self.headers,json={**self.data,'layout_strength':'loose'})
        self.assertEqual(r.status_code,201,r.text)
        self.assertFalse(any(i['role']=='render' for i in r.json()['plan']['logical_images']))
        import base64,io
        raw=io.BytesIO();Image.new('RGB',(32,24),'black').save(raw,format='PNG');black='data:image/png;base64,'+base64.b64encode(raw.getvalue()).decode()
        guides={**self.data['guides'],**dict.fromkeys(['ids','before-ids','before'],black)}
        r=self.client.post(self.url,headers=self.headers,json={**self.data,'layout_strength':'loose','mode':'new_view','guides':guides,'objects':[],'before_objects':[],'target_edit_base':'render'})
        self.assertEqual(r.status_code,201,r.text);self.assertEqual(r.json()['layout_strength'],'strict')
        r=self.client.post(self.url,headers=self.headers,json={**self.data,'layout_strength':'invalid'})
        self.assertEqual(r.status_code,400)
