"""Convert an explicitly exported browser scene into a reviewable Blender document."""
import bpy,sys
from pathlib import Path
folder=Path(sys.argv[sys.argv.index('--')+1])
bpy.ops.object.select_all(action='SELECT');bpy.ops.object.delete(use_global=False)
bpy.ops.import_scene.gltf(filepath=str(folder/'scene.glb'))
bpy.ops.wm.save_as_mainfile(filepath=str(folder/'scene.blend'))
