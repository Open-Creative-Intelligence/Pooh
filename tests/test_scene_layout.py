import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import numpy as np
from PIL import Image

from spatial_harness.core import Workspace
from spatial_harness.scene.layout_review import current_review
from spatial_harness.reconstruction.geometry import write_ply
from spatial_harness.reconstruction.segment_targets import parse, supplement
from spatial_harness.scene.scene_layout import fit_footprint, ground_frame, measure_layout, transform
from spatial_harness.scene.scene_overlay import (masks, measurements, observation, section_polygons,
                                          silhouette_issues, top_view)


class LayoutTests(unittest.TestCase):
    def test_noisy_partial_ring_on_tilted_floor_through_workspace(self):
        rng = np.random.default_rng(9)
        floor = np.c_[rng.uniform(-4,4,(3400,2)),rng.normal(0,.004,3400)]
        angles = rng.uniform(.3,3.7,2800)
        r = rng.normal(1.85,.034,len(angles))
        table = np.c_[1+r*np.cos(angles),-.6+r*np.sin(angles),rng.normal(.8,.008,len(r))]
        rotation = np.array([[1,0,0],[0,.5,-np.sqrt(.75)],[0,np.sqrt(.75),.5]])
        offset = np.array([.3,-1.2,.6])
        def world(p):
            return np.asarray(p) @ rotation.T + offset
        camera = np.eye(4)
        camera[:3,3] = -world([0,-2,1.7])
        with tempfile.TemporaryDirectory() as tmp:
            ws = Workspace(tmp)
            root = ws.path('evidence/reconstruction')
            for name,points in [('residual',np.r_[floor,table]),('desk',table)]:
                write_ply(root/(name+'.ply'),world(points),np.zeros_like(points))
            manifest = dict(frames=[dict(index=0,source_frame_index=100,residual='residual.ply',
                                         calibration=dict(world_to_camera=camera.tolist()))],
                            objects=[dict(id='desk',label='table',frames=[dict(frame_index=0,path='desk.ply')])])
            (root/'manifest.json').write_text(json.dumps(manifest))
            for ids in (None,['desk']):
                result = measure_layout(ws,ids,[.76,.84],[100],rotation[:,2].tolist())
                shape = result['fits'][0]
                self.assertEqual(shape['kind'],'arc')
                self.assertAlmostEqual(shape['radius'],1.85,delta=.025)
                self.assertLess(shape['median_residual'],.045)
                np.testing.assert_allclose(shape['center_scene'],world([1,-.6,.8]),atol=.035)
                self.assertAlmostEqual(np.ptp(shape['angle_range_deg']),np.degrees(3.4),delta=4)
                self.assertGreater(np.dot(result['floor']['normal'],rotation[:,2]),.999)
                self.assertTrue(ws.path(result['plan']).is_file())
                edges=json.loads(ws.path(result['contour']).read_text())
                aligned=transform(edges['scene_edges'],result['scene_to_ground'])
                np.testing.assert_allclose(aligned[:,:,:2],edges['aligned_edges'],atol=1e-8)
                self.assertEqual(json.loads(ws.path(result['report']).read_text())['source_indices'],[100])

    def test_missing_or_invalid_manifest_blocks_before_measurement_or_blender(self):
        import asyncio
        from spatial_harness.tools import local_tools
        from spatial_harness.scene.scene_overlay import overlay

        for content in (None, '{broken', '{}', '{"frames": [], "objects": []}'):
            with self.subTest(content=content), tempfile.TemporaryDirectory() as tmp:
                ws = Workspace(tmp)
                ws.path('work/scene.blend').write_bytes(b'accepted-scene')
                path = ws.path('evidence/reconstruction/manifest.json')
                if content is not None:
                    path.parent.mkdir()
                    path.write_text(content)
                with patch('spatial_harness.scene.scene_layout._sections') as measured, \
                     patch('spatial_harness.scene.scene_overlay.subprocess.run') as blender:
                    with self.assertRaisesRegex(ValueError, 'Reconstruction manifest'):
                        measure_layout(ws, height_range=[.5, 1])
                    with self.assertRaisesRegex(ValueError, 'Reconstruction manifest'):
                        overlay(ws, [0], height_range=[.5, 1])
                    tools = {tool.__name__: tool for tool in local_tools(ws)}
                    replies = [tools['measure_scene_layout'](height_range=[.5, 1]),
                               asyncio.run(tools['overlay_scene_cloud']([0], height_range=[.5, 1]))]
                    for reply in replies:
                        self.assertFalse(reply['ok'])
                        self.assertEqual(reply['error_code'], 'ValueError')
                        self.assertIn('do not silently downgrade', reply['error'])
                        self.assertNotIn('fits', reply)
                        self.assertNotIn('cloud_explained', reply)
                    measured.assert_not_called()
                    blender.assert_not_called()
                self.assertEqual(ws.path('work/scene.blend').read_bytes(), b'accepted-scene')
                self.assertEqual(path.read_text() if path.exists() else None, content)
                self.assertEqual([p.name for p in ws.path('work').iterdir()], ['scene.blend'])

    def test_manifest_validation_accepts_existing_layout_contract_without_schema_migration(self):
        from spatial_harness.scene.scene_layout import reconstruction_manifest
        with tempfile.TemporaryDirectory() as tmp:
            ws = Workspace(tmp)
            path = ws.path('evidence/reconstruction/manifest.json')
            with self.assertRaises(ValueError):
                reconstruction_manifest(ws)
            path.parent.mkdir()
            manifest = {'frames': [{'index': 0}], 'objects': []}
            path.write_text(json.dumps(manifest))
            self.assertEqual(reconstruction_manifest(ws), manifest)
            path.unlink()
            with self.assertRaises(ValueError):
                reconstruction_manifest(ws)

    def test_ring_line_rectangle_and_occlusion_gap(self):
        t = np.linspace(0,2*np.pi,540,endpoint=False)
        xy = 2*np.c_[np.cos(t),np.sin(t)]
        self.assertEqual(fit_footprint(xy)[0]['kind'],'ring')
        gap = ((t>.2)&(t<1.8)) | ((t>3.2)&(t<5.2))
        arcs = fit_footprint(xy[gap])
        self.assertEqual([f['kind'] for f in arcs],['arc','arc'])
        self.assertTrue(all(np.ptp(f['angle_range_deg'])<120 for f in arcs))
        x = np.linspace(-2,2,200)
        line = np.c_[x,.3*x+.005*np.sin(63*x)]
        self.assertEqual(fit_footprint(line)[0]['kind'],'line')
        rectangle = np.r_[np.c_[x,0*x+1],np.c_[x,0*x-1],np.c_[0*x+2,x/2],np.c_[0*x-2,x/2]]
        self.assertEqual(fit_footprint(rectangle)[0]['kind'],'rectangle')

    def test_sparse_floor_beneath_clutter(self):
        rng=np.random.default_rng(42)
        floor=np.c_[rng.uniform(-2,2,(200,2)),rng.normal(0,.002,200)]
        clutter=np.c_[rng.uniform(-2,2,(7500,2)),rng.uniform(.12,3,7500)]
        points=np.vstack([floor,clutter])
        _,plane=ground_frame(points,[0,0,1],np.array([[0,0,1.65]]))
        self.assertGreater(plane['normal'][2],.99)
        self.assertLess(abs(plane['center_scene'][2]),.025)

    def test_missing_floor_or_evidence(self):
        with self.assertRaisesRegex(ValueError,'Insufficient'):
            ground_frame(np.zeros((12,3)),[0,1,0])
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(current_review(Workspace(tmp)),([],None))

    def test_common_sense_uses_current_candidate_only(self):
        from spatial_harness.reconstruction.frame_timeline import sha256
        from spatial_harness.scene.scene_sanity import check_candidate
        with tempfile.TemporaryDirectory() as tmp:
            ws = Workspace(tmp)
            scene = ws.path('work/scene.blend')
            scene.write_bytes(b'candidate')
            source = ws.path('evidence/reconstruction/manifest.json')
            source.parent.mkdir()
            source.write_text(json.dumps(dict(frames=[dict(index=0)],objects=[])))
            path = ws.path('work/overlay-test/overlay.json')
            path.parent.mkdir()
            issue = dict(type='layout_mismatch',objects=['table'])
            path.write_text(json.dumps(dict(report='work/overlay-test/overlay.json',issues=[issue],
                layout_report='work/measured.json',scene_sha256=sha256(scene),source_manifest_sha256=sha256(source))))
            with patch('spatial_harness.scene.scene_sanity.check',return_value=dict(ok=True,issues=[],count=0)):
                result = check_candidate(ws)
            self.assertFalse(result['ok'])
            self.assertEqual(result['issues'],[issue])
            scene.write_bytes(b'new candidate')
            self.assertEqual(current_review(ws),([],None))

    def test_prompt_budget_and_visible_inventory(self):
        data={'targets':[{'prompt':p} for p in ['person','door','pen','cup','folder','phone','lamp','clock']],
              'visible_layout':['table','chair','screen']}
        prompts,_ = parse(json.dumps(data))
        self.assertEqual(len(prompts),8)
        self.assertEqual(prompts, [row['prompt'] for row in data['targets']])
        self.assertEqual(supplement(['person','door']), ['person','door'])
        self.assertEqual(supplement(['door'], ['screen', 'round table']), ['door', 'screen', 'round table'])
        self.assertEqual(supplement(['person','door'],[]),['person','door'])

    def test_masked_depth_and_visibility_accounting(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            cal=dict(width=5,height=4,fx=3,fy=3,cx=2,cy=2,world_to_camera=np.eye(4).tolist())
            f=dict(index=2,source_frame_index=100,calibration=cal,evidence_maps='maps.json')
            person=np.zeros((4,5),np.uint8)
            person[:,2]=255
            Image.fromarray(person).save(root/'person.png')
            Image.fromarray(np.full((4,5),100,np.uint16)).save(root/'depth.png')
            Image.new('L',(5,4),255).save(root/'valid.png')
            (root/'maps.json').write_text(json.dumps(dict(depth='depth.png',valid='valid.png',depth_metres_per_code=.02)))
            m=dict(objects=[dict(label='person',id='p',frames=[dict(frame_index=2,mask='person.png')])])
            excluded,_=masks(root,m,f)
            obs=observation(root,m,f,excluded)
            self.assertEqual(len(obs['xyz']),16)
            self.assertFalse((obs['xy'][:,0]==2).any())
            self.assertFalse(obs['high'].any())
            counts=measurements(dict(visible_area=4,unsupported_area=1,explained=0,ranked=0,occluded=90))
            self.assertEqual(counts['model_unsupported'],.25)
            self.assertIsNone(counts['cloud_explained'])

    def test_mask_iou_and_shape_mismatch(self):
        source=np.ones((10,10),bool)
        source[4:]=False
        labels=[dict(label='conference table',name='desk',asset_id='t',tagged=True,person=False,index=1)]
        ids=source.astype(int)
        masked=np.zeros_like(source)
        tracks={'t':('table',source)}
        self.assertEqual(silhouette_issues(tracks,masked,ids,1,labels,{}),[])
        issue=silhouette_issues(tracks,masked,ids[::-1],1,labels,{})[0]
        self.assertEqual((issue['type'],issue['iou']),('layout_mismatch',0.))
        self.assertEqual(silhouette_issues(tracks,source,ids[::-1],1,labels,{}),[])
        triangles=np.array([[[2.,2,0],[3.,2,1],[3.,3,2]]])
        polygon=list(section_polygons(triangles,[.75,1.25]))[0]
        self.assertTrue((polygon[:,0]>=2.375).all())
        xy=np.c_[np.cos(np.linspace(.2,2.4,120)),np.sin(np.linspace(.2,2.4,120))]
        layout=dict(scene_to_ground=np.eye(4),fits=fit_footprint(xy))
        with tempfile.TemporaryDirectory() as tmp:
            issues=top_view(Path(tmp),layout,np.c_[xy,xy[:,0]*0+1],triangles,np.array([1]),labels,['desk'],[.75,1.25])
            self.assertEqual(issues[0]['type'],'layout_mismatch')
            self.assertTrue((Path(tmp)/'top.png').is_file())
            straight = np.array([[[-1.1,-1.1,1],[1.1,-1.1,1],[1.1,1.1,1]],
                                 [[-1.1,-1.1,1],[1.1,1.1,1],[-1.1,1.1,1]]])
            issues=top_view(Path(tmp),layout,np.c_[xy,np.ones(len(xy))],straight,np.array([1,1]),labels,['desk'],[.9,1.1])
            self.assertTrue(issues[0]['curvature_mismatch'])
            self.assertEqual(issues[0]['unsupported_outline_fraction'],0.)


if __name__=='__main__':
    unittest.main()
