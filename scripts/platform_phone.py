"""Phone acceptance mode for platform_run.py; fresh fixture only, no model calls."""
import json
import os
from pathlib import Path
import shutil
import signal
import struct
import subprocess
from urllib.parse import quote


def fixture():
    # Two visible triangles, ground and an upright marker: small deterministic glTF.
    positions=[-3,0,-3, 3,0,-3, 3,0,3, -3,0,3, -.5,0,0, .5,0,0, 0,2,0]
    indices=[0,2,1,0,3,2,4,5,6]
    raw=struct.pack('<21f',*positions)+struct.pack('<9H',*indices)
    raw+=b'\0'*(-len(raw)%4)
    doc={'asset':{'version':'2.0'},'scene':0,'scenes':[{'nodes':[0]}],
         'nodes':[{'mesh':0,'name':'Phone acceptance marker'}],
         'meshes':[{'primitives':[{'attributes':{'POSITION':0},'indices':1,'material':0}]}],
         'materials':[{'doubleSided':True,'pbrMetallicRoughness':{'baseColorFactor':[.6,.55,.9,1],'metallicFactor':0,'roughnessFactor':1}}],
         'buffers':[{'byteLength':len(raw)}], 'bufferViews':[{'buffer':0,'byteOffset':0,'byteLength':84},{'buffer':0,'byteOffset':84,'byteLength':18}],
         'accessors':[{'bufferView':0,'componentType':5126,'count':7,'type':'VEC3','min':[-3,0,-3],'max':[3,2,3]}, {'bufferView':1,'componentType':5123,'count':9,'type':'SCALAR'}]}
    data=json.dumps(doc).encode();data+=b' '*(-len(data)%4)
    return struct.pack('<4sII',b'glTF',2,28+len(data)+len(raw))+struct.pack('<I4s',len(data),b'JSON')+data+struct.pack('<I4s',len(raw),b'BIN\0')+raw


def run(out, url, Platform, model=None):
    if not url:
        raise ValueError('--phone requires POOH_PLATFORM_URL pointing to the new site or an existing tunnel')
    out.mkdir(parents=True,exist_ok=True)
    path=out/'run-record.json';path.touch(exist_ok=False)
    record={'status':'running','stage':'bootstrap','feature':'phone-camera','real_phone':False}
    def save():path.write_text(json.dumps(record,ensure_ascii=False,indent=2))
    save()
    def interrupted(signum, frame):
        raise KeyboardInterrupt('Platform phone run interrupted by signal '+str(signum))
    signal.signal(signal.SIGTERM, interrupted)
    try:
        api=Platform(url);api.bootstrap()
        if api.call('/api/codex/connection')['busy']:
            raise RuntimeError('Site busy; phone validation did not start')
        project=api.call('/api/projects',model.read_bytes() if model else fixture(),headers={'Content-Type':'application/octet-stream','x-title':quote('Phone camera acceptance - isolated test'),'x-filename':'phone-fixture.glb'})
        record.update(project_id=project['id'],stage='browser');save()
        node=os.getenv('NODE_BIN') or shutil.which('node')
        if not node:raise RuntimeError('Node is required for phone browser acceptance')
        subprocess.run([node,str(Path(__file__).resolve().parents[1]/'tests/browser_phone.cjs'),url,project['id'],str(out)],check=True)
        record.update(json.loads((out/'browser-result.json').read_text()),status='done',stage='complete')
    except BaseException as exc:
        record.update(status='interrupted' if isinstance(exc, KeyboardInterrupt) else 'failed',error=str(exc));save();raise
    save();print(path,flush=True);return 0
