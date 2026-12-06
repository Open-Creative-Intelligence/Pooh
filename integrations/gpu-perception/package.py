"""Package only worker source and install instructions; never models, keys or user projects."""
from pathlib import Path
import zipfile

root=Path(__file__).resolve().parents[2]
files=['src/spatial_harness/__init__.py','src/spatial_harness/reconstruction/__init__.py',
       'src/spatial_harness/reconstruction/pose.py','src/spatial_harness/reconstruction/geometry.py','src/spatial_harness/reconstruction/worker.py',
       'integrations/gpu-perception/install.sh','integrations/gpu-perception/README.md']
out=Path(__file__).parent/'dist/gpu-perception-worker.zip';out.parent.mkdir(exist_ok=True)
with zipfile.ZipFile(out,'w',zipfile.ZIP_DEFLATED) as z:
    for file in files:z.write(root/file,file)
print(out)
