import json
import os
from pathlib import Path
import sys
import tempfile
import unittest

from spatial_harness.core import Workspace
from spatial_harness.blender.blender_session import request, stop

# Protocol test double. This does not test Blender geometry or rendering.
FAKE = '''
import json, os, time
from pathlib import Path
ipc=Path(os.environ["SPATIAL_WORKSPACE"])/"logs/blender-session"
(ipc/"ready.json").write_text(json.dumps({"pid":os.getpid()}))
counter=0
while True:
 for path in ipc.glob("request-*.json"):
  data=json.loads(path.read_text());path.unlink();counter+=1
  if data.get("query")=="hang":time.sleep(60)
  result={"ok":True,"pid":os.getpid(),"counter":counter}
  target=ipc/("response-"+data["id"]+".json")
  tmp=target.with_suffix(".tmp");tmp.write_text(json.dumps(result));tmp.replace(target)
 time.sleep(.01)
'''

class SessionTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.ws=Workspace(Path(self.temp.name)/"task")
        self.exe=Path(self.temp.name)/"fake-blender"
        self.exe.write_text("#!"+sys.executable+"\n"+FAKE)
        self.exe.chmod(0o755)

    def tearDown(self):
        stop(self.ws)
        self.temp.cleanup()

    def test_reuses_process_and_live_state(self):
        a=request(self.ws,str(self.exe))
        b=request(self.ws,str(self.exe))
        self.assertEqual(a["pid"],b["pid"])
        self.assertEqual(b["counter"],2)

    def test_timeout_stops_process_then_next_call_starts_fresh(self):
        a=request(self.ws,str(self.exe))
        with self.assertRaises(TimeoutError):
            request(self.ws,str(self.exe),query="hang",timeout=.1)
        self.assertFalse(self.ws.path("logs/blender-session/ready.json").exists())
        b=request(self.ws,str(self.exe))
        self.assertNotEqual(a["pid"],b["pid"])
        self.assertEqual(b["counter"],1)

    def test_restore_invalidates_live_session(self):
        self.ws.path("work/value.txt").write_text("original")
        version=self.ws.snapshot()
        a=request(self.ws,str(self.exe))
        self.ws.path("work/value.txt").write_text("changed")
        self.ws.restore(version)
        self.assertEqual(self.ws.path("work/value.txt").read_text(),"original")
        b=request(self.ws,str(self.exe))
        self.assertNotEqual(a["pid"],b["pid"])

if __name__=="__main__":
    unittest.main()
