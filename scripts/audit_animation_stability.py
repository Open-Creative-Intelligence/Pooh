"""Blender read-only audit: blender -b scene.blend --python THIS -- OUTPUT.json."""
import json
import sys
from pathlib import Path
import bpy
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'src/spatial_harness'))
from animation_stability_blender import inspect

scene=bpy.context.scene
names=[o.name for o in scene.objects if o.type!='CAMERA' and (
    o.animation_data and o.animation_data.action or o.type=='ARMATURE' or
    o.type=='MESH' and o.data.shape_keys and o.data.shape_keys.animation_data)]
report=inspect(names,scene.frame_start,scene.frame_end,scene.render.fps/scene.render.fps_base)
report.update(source_blend=bpy.data.filepath,source_modified=False)
output=Path(sys.argv[sys.argv.index('--')+1])
output.parent.mkdir(parents=True,exist_ok=True)
output.write_text(json.dumps(report,indent=2))
print(json.dumps({k:report[k] for k in ('sample_count','structural_passed','counts','peaks','needs_review')}))
