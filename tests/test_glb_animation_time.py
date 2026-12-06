import json
from pathlib import Path
import struct
import tempfile
import unittest

import numpy as np

from spatial_harness.previs.glb_animation_time import align_seconds


class AnimationClockTests(unittest.TestCase):
    def test_time_accessors_preserve_shared_geometry_and_cubic_derivatives(self):
        with tempfile.TemporaryDirectory() as directory:
            path=Path(directory)/'scene.glb'
            times=np.array([0,2],dtype='<f4')
            # Two morph weights, with per-key incoming tangent, value and outgoing tangent.
            values=np.arange(12,dtype='<f4').reshape(2,3,2)
            binary=times.tobytes()+values.tobytes()
            acc=[{'count':2,'componentType':5126,'type':'SCALAR','bufferView':0,'min':[0],'max':[2]},
                 {'count':12,'componentType':5126,'type':'SCALAR','bufferView':1}]
            doc={'asset':{'version':'2.0','extras':{'existing':'value'}},'buffers':[{'byteLength':len(binary)}],
                 'bufferViews':[{'buffer':0,'byteOffset':0,'byteLength':8},
                                {'buffer':0,'byteOffset':8,'byteLength':48}],
                 'accessors':acc,'animations':[{'samplers':[{'input':0,'output':1,'interpolation':'CUBICSPLINE'},
                                                           {'input':0,'output':1,'interpolation':'LINEAR'}]}]}
            encoded=json.dumps(doc).encode();encoded+=b' '*(-len(encoded)%4)
            path.write_bytes(struct.pack('<4sIIII',b'glTF',2,28+len(encoded)+len(binary),len(encoded),0x4e4f534a)
                             +encoded+struct.pack('<II',len(binary),0x004e4942)+binary)
            self.assertFalse(align_seconds(path,1.))
            self.assertTrue(align_seconds(path,1.25))
            raw=path.read_bytes();length=struct.unpack_from('<I',raw,12)[0]
            result=json.loads(raw[20:20+length]);payload=raw[28+length:]
            self.assertEqual(payload[:len(binary)],binary)
            self.assertEqual(result['asset']['extras']['existing'],'value')
            cubic,linear=result['animations'][0]['samplers']
            self.assertEqual(linear['input'],cubic['input'])
            self.assertEqual(linear['output'],1)
            self.assertEqual(result['accessors'][cubic['input']]['max'],[2.5])
            output=result['accessors'][cubic['output']]
            view=result['bufferViews'][output['bufferView']]
            fixed=np.frombuffer(payload,'<f4',count=12,offset=view['byteOffset']).reshape(2,3,2)
            np.testing.assert_allclose(fixed[:,1],values[:,1])
            np.testing.assert_allclose(fixed[:,::2],values[:,::2]/1.25)
            self.assertFalse(align_seconds(path,1.25))
            self.assertEqual(path.read_bytes(),raw)
