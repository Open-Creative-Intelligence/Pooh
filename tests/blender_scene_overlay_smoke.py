"""Offline Blender regression for exact surface distance, actor exclusion and visibility denominators."""
import json
import os
from pathlib import Path
import subprocess
import tempfile

import numpy as np
from PIL import Image

from spatial_harness.core import Workspace
from spatial_harness.reconstruction.evidence_maps import add_vggt_confidence, encode_maps
from spatial_harness.reconstruction.geometry import unproject
from spatial_harness.scene.scene_overlay import overlay

BUILD = """
import bpy,sys
bpy.ops.wm.read_factory_settings(use_empty=True)
def slab(name,x,z,w,h):
    bpy.ops.mesh.primitive_cube_add(size=1,location=(x,0,z+.01))
    o=bpy.context.object
    o.name=name
    o.dimensions=(w,h,.02)
    o['asset_label']=name
    o['asset_id']=name
slab('table',0,2,2,1.5)
slab('behind',0,3,.4,.4)
slab('offscreen',20,3,.4,.4)
slab('no cloud support',1.65,2,.4,1.5)
bpy.ops.wm.save_as_mainfile(filepath=sys.argv[-1])
"""


def main():
    with tempfile.TemporaryDirectory() as tmp:
        ws=Workspace(tmp)
        build=ws.path('work/build.py')
        build.write_text(BUILD)
        subprocess.run([os.environ['BLENDER_BIN'],'-b','--factory-startup','--python-exit-code','1','-P',str(build),
                        '--',str(ws.path('work/scene.blend'))],check=True,stdout=subprocess.DEVNULL)
        root=ws.path('evidence/reconstruction')
        root.mkdir()
        w,h=160,120
        k=np.array([[80,0,80],[0,80,60],[0,0,1]])
        cal=dict(width=w,height=h,fx=80,fy=80,cx=80,cy=60,world_to_camera=np.eye(4).tolist())
        y,x=np.indices((h,w))
        person=(x<70)&(x>50)&(y>28)&(y<90)
        tabletop=(x>=40)&(x<=120)&(y>=30)&(y<=90)
        depth=np.where(person,1.,np.where(tabletop,2.,4.))
        xyz=unproject(depth,k,np.eye(4))
        rgb=np.broadcast_to(np.uint8(120),xyz.shape)
        scores=(1+((x+y)%5)).astype('f4')
        maps=encode_maps(root,0,depth,np.ones_like(person),units='reconstruction',scale_status='unknown')
        add_vggt_confidence(root,0,maps,scores,depth,xyz,rgb)
        (root/'maps.json').write_text(json.dumps(maps))
        Image.fromarray(rgb).save(root/'frame.png')
        tracks=[]
        for tid,label,mask in [('actor','person',person),('desk','table',tabletop & ~person)]:
            Image.fromarray(mask).save(root/(tid+'.png'))
            tracks.append(dict(id=tid,label=label,frames=[dict(frame_index=0,mask=tid+'.png')]))
        manifest=dict(source_kind='single_image',frames=[dict(index=0,image='frame.png',calibration=cal,
                      evidence_maps='maps.json')],objects=tracks)
        (root/'manifest.json').write_text(json.dumps(manifest))
        result=overlay(ws,[0],track_bindings={'desk':'table'},scene_to_blender=np.eye(4),allow_unmeasured=True)
        assert not result['issues'],result['issues']
        objects=result['objects']
        assert objects['behind']['visible']==0 and objects['behind']['occluded']>0,objects['behind']
        assert objects['offscreen']['outside']==objects['offscreen']['samples'],objects['offscreen']
        assert objects['table']['visible']>100 and objects['table']['model_unsupported']==0,objects['table']
        assert objects['no cloud support']['model_unsupported']==1,objects['no cloud support']
        assert result['ranked']==int(((scores>=5)&~person).sum())
        assert result['frames'][0]['excluded_pixels']==person.sum()
        assert ws.path(result['frames'][0]['triptych']).exists()
        print('PASS: source-camera BVH render, ranked static cloud, SAM IoU, self/source occlusion and off-screen counts')


if __name__=='__main__':
    main()
