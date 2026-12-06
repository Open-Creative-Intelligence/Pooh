"""Local hub boundaries and exact binary wire interoperability."""
import io
import json
import shutil
import subprocess
from tempfile import TemporaryDirectory
import struct
import sys
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from PIL import Image
from spatial_harness.app.phone_protocol import decode_frame, encode_frame
import test_phone

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from phone_local import Hub, desktop_allowed
from phone_bridge import LAN_CA_NAMES, allowed, certificates, restricted_ca


class LocalTests(unittest.TestCase):
    def test_origin_and_loopback_both_required(self):
        for host in ('127.0.0.1','localhost'):
            self.assertTrue(desktop_allowed('127.0.0.1',f'http://{host}:18767',18767))
        for address,origin in [('192.168.1.2','http://localhost:18767'),('127.0.0.1','http://localhost:8767'),
                               ('127.0.0.1','http://evil.example:18767'),('127.0.0.1',None)]:
            self.assertFalse(desktop_allowed(address,origin,18767))

    def test_verification_and_revocation(self):
        hub=Hub(18767)
        phone=SimpleNamespace(role='phone',project='test',token='a',expires=time.time()+30,close=Mock())
        desk=SimpleNamespace(role='desktop',project='test',token='b',expires=time.time()+30,close=Mock())
        for pid,role,exp in [('wrong','phone',time.time()+30),('test','desktop',time.time()+30),('test','phone',0)]:
            data=json.dumps(dict(project=pid,role=role,expires=exp)).encode()
            with patch('phone_local.urlopen',return_value=io.BytesIO(data)),self.assertRaises(ValueError):
                hub.verify(phone)
        hub.rooms['test']={'peers':{'phone':phone,'desktop':desk}}
        with patch.object(hub,'verify',side_effect=OSError('revoked')):
            hub.monitor(phone,SimpleNamespace(is_set=lambda:False,wait=lambda _:False))
        phone.close.assert_called_once()
        desk.close.assert_called_once()
        self.assertFalse(hub.rooms)

    def test_cluster_revocation_wakes_watch_without_poll_interval(self):
        import threading
        from concurrent.futures import ThreadPoolExecutor
        from starlette.testclient import TestClient
        from spatial_harness.app.phone import Sessions
        f=test_phone.PhoneRouteTests();f.setUp();self.addCleanup(f.doCleanups)
        d,p=f.pair()
        checked=threading.Event()
        auth=Sessions.auth
        def watched(s,project,token):
            value=auth(s,project,token)
            checked.set()
            return value
        with TestClient(f.f.app) as c, ThreadPoolExecutor(1) as pool, patch.object(Sessions,'auth',watched):
            watch=pool.submit(c.post,'/api/phone/verify',json=dict(p,watch=True))
            self.assertTrue(checked.wait(2))
            self.assertEqual(c.post('/api/phone/disconnect',json=d).status_code,200)
            self.assertEqual(watch.result(timeout=2).status_code,403)

    def test_authority_and_binary_routes(self):
        f=test_phone.PhoneRouteTests();f.setUp();self.addCleanup(f.doCleanups)
        d,p=f.pair()
        base=dict(v=1,project=f.pid,token=d['token'],seq=2,type='frame',captured=123456,t=0,duration=5,
                  aspect=2,focal=35,camera='主',shot='1',recording=False,width=720,height=360)
        image=io.BytesIO();Image.new('RGB',(720,360)).save(image,'JPEG')
        packet=encode_frame(base,image.getvalue())
        self.assertEqual(decode_frame(packet),(base,image.getvalue()))
        for bad in (packet[:2],b'\xff\xff'+packet,encode_frame(dict(base,type='pose'),image.getvalue()),
                    encode_frame(dict(base,width=480),image.getvalue()),packet[:-2],packet+b'0'*61440):
            with self.assertRaises(ValueError):decode_frame(bad)
        for cred,role in ((p,'phone'),(d,'desktop')):
            reply=f.c.post('/api/phone/verify',json=cred).json()
            self.assertEqual(set(reply),{'project','role','expires'})
            self.assertEqual((reply['project'],reply['role']),(f.pid,role))
        self.assertEqual(f.c.post('/api/phone/verify',json=dict(p,project='other')).status_code,403)
        def msg(cred,seq,kind,**opts):return dict(v=1,project=f.pid,token=cred['token'],type=kind,seq=seq,**opts)
        with f.c.websocket_connect('/api/phone/ws') as desk,f.c.websocket_connect('/api/phone/ws') as phone:
            desk.send_json(msg(d,0,'hello'));desk.receive_json()
            phone.send_json(msg(p,0,'hello'));phone.receive_json();desk.receive_json()
            phone.send_json(msg(p,1,'preview',enabled=True));desk.receive_json()
            desk.send_bytes(packet)
            forwarded,raw=decode_frame(phone.receive_bytes())
            self.assertEqual(forwarded['token'],p['token'])
            self.assertEqual(raw,image.getvalue())
        self.assertEqual(f.c.post('/api/phone/disconnect',json=p).status_code,200)
        self.assertEqual(f.c.post('/api/phone/verify',json=d).status_code,403)



class BridgeCertificateTests(unittest.TestCase):
    def test_lan_bridge_has_a_phone_only_allowlist(self):
        self.assertTrue(allowed('GET', '/phone'))
        self.assertTrue(allowed('POST', '/api/phone/exchange'))
        self.assertTrue(allowed('GET', '/api/phone/ws', upgrade=True))
        self.assertFalse(allowed('GET', '/api/bootstrap'))
        self.assertFalse(allowed('GET', '/api/phone/ws'))
        self.assertFalse(allowed('GET', '//external.example/phone'))

    @unittest.skipUnless(shutil.which('openssl'), 'OpenSSL is required for certificate inspection')
    def test_replaces_unrestricted_ca_and_enforces_lan_constraints(self):
        openssl = shutil.which('openssl')

        def run(*args):
            return subprocess.run([openssl, *map(str, args)], capture_output=True, text=True)

        with TemporaryDirectory() as tmp, patch('phone_bridge.shutil.which',
                side_effect=lambda name: openssl if name == 'openssl' else None):
            folder = Path(tmp)
            ca, ca_key = folder / 'phone-ca.crt', folder / 'ca-key.pem'
            old = run('req', '-x509', '-newkey', 'rsa:2048', '-nodes', '-days', '1',
                      '-keyout', ca_key, '-out', ca, '-subj', '/CN=Old bridge',
                      '-addext', 'basicConstraints=critical,CA:TRUE')
            self.assertEqual(old.returncode, 0, old.stderr)
            old_root = ca.read_bytes()
            with patch('builtins.print') as console:
                cert, _, _ = certificates(folder, '192.168.1.24')
            console.assert_called_once()
            self.assertIn('Remove its certificate', console.call_args.args[0])
            self.assertNotEqual(ca.read_bytes(), old_root)
            self.assertTrue(restricted_ca(openssl, ca))
            parsed = run('x509', '-in', ca, '-noout', '-ext', 'nameConstraints')
            self.assertEqual(parsed.returncode, 0, parsed.stderr)
            self.assertIn('X509v3 Name Constraints: critical', parsed.stdout)
            for name in LAN_CA_NAMES:
                self.assertIn(name, parsed.stdout)
            result = run('verify', '-CAfile', ca, '-verify_ip', '192.168.1.24', cert)
            self.assertEqual(result.returncode, 0, result.stderr)
            bad_key, bad_csr = folder / 'outside-key.pem', folder / 'outside.csr'
            bad_cert, extensions = folder / 'outside.pem', folder / 'outside.ext'
            extensions.write_text('subjectAltName=IP:203.0.113.5\n')
            request = run('req', '-newkey', 'rsa:2048', '-nodes', '-keyout', bad_key,
                          '-out', bad_csr, '-subj', '/CN=Outside fixture')
            self.assertEqual(request.returncode, 0, request.stderr)
            leaf = run('x509', '-req', '-in', bad_csr, '-CA', ca, '-CAkey', ca_key,
                       '-set_serial', '1', '-days', '1', '-out', bad_cert, '-extfile', extensions)
            self.assertEqual(leaf.returncode, 0, leaf.stderr)
            outside = run('verify', '-CAfile', ca, '-verify_ip', '203.0.113.5', bad_cert)
            self.assertNotEqual(outside.returncode, 0)
            self.assertIn('permitted subtree violation', outside.stderr)
            before = ca.read_bytes(), cert.read_bytes()
            certificates(folder, '192.168.1.24')
            self.assertEqual((ca.read_bytes(), cert.read_bytes()), before)
            with self.assertRaises(ValueError):
                certificates(folder, '203.0.113.5')
