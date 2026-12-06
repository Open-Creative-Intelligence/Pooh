"""Real Blender acceptance check. Uses an isolated copy, never the input scene."""
import argparse
import json
import os
from pathlib import Path
import shutil
import tempfile
from spatial_harness.core import Workspace
from spatial_harness.blender.blender_session import request, stop

p=argparse.ArgumentParser()
p.add_argument("--blend",type=Path,required=True)
p.add_argument("--blender",required=True)
p.add_argument("--output",type=Path,required=True)
args=p.parse_args()
args.output.mkdir(parents=True,exist_ok=True)
with tempfile.TemporaryDirectory(prefix="spatial-blender-") as folder:
    ws=Workspace(folder)
    shutil.copy2(args.blend,ws.path("work/scene.blend"))
    try:
        initial=request(ws,args.blender)
        assert initial["ok"],initial
        # Querying by name prevents truncation of a large scene index from hiding the target.
        target=request(ws,args.blender,query="Door_pull")
        names=[o["name"] for o in target["objects"] if o["type"]=="MESH"]
        if not names:
            raise ValueError("This acceptance example requires a mesh named Door_pull")
        name=names[0]
        ws.path("work/edit.py").write_text("import bpy\nbpy.data.objects["+repr(name)+"].location.z += 0.03\n")
        edited=request(ws,args.blender,"execute",script="/work/edit.py",
                       preview_objects=[name],allowed_objects=[name])
        assert edited["ok"],edited
        assert edited["pid"]==initial["pid"]
        assert edited["changes"]["changed"]==[name],edited
        assert ws.path("work/scene.png").stat().st_size>100
        before_error=request(ws,args.blender,query=name)
        ws.path("work/fail.py").write_text("import bpy\nbpy.data.objects["+repr(name)+"].location.z += 5\nraise RuntimeError('intentional rollback check')\n")
        failure=request(ws,args.blender,"execute",script="work/fail.py")
        assert not failure["ok"] and failure["rolled_back"],failure
        restored=request(ws,args.blender,query=name)
        assert before_error["objects"]==restored["objects"]
        for filename in ("scene.blend","scene.glb","scene.png","scene-index.json"):
            shutil.copy2(ws.path("work/"+filename),args.output/filename)
        (args.output/"verification.json").write_text(json.dumps(
            {"passed":True,"same_process":True,"rollback_verified":True,"execution":edited,
             "visual_fidelity_verified":False},indent=2))
        print("PASS: process reuse, actual modification, render/export, exception rollback.")
    finally:
        stop(ws)
