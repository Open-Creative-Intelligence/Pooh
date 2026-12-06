"""Local, project-scoped WebSocket data plane. Uses Python's standard library."""
import base64
import hashlib
import hmac
import ipaddress
import json
from pathlib import Path
import re
import socket
import struct
import sys
import threading
import time
from urllib.request import Request, urlopen

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'src'))
from spatial_harness.app.phone_protocol import StreamGuard, acknowledge, decode_frame, encode_frame, reserve_frame, validate_message

MAX_PACKET = 84*1024


def desktop_allowed(address, origin, upstream):
    return ipaddress.ip_address(address).is_loopback and origin in (
        f'http://127.0.0.1:{upstream}', f'http://localhost:{upstream}')


class Peer:
    def __init__(self, handler):
        self.h = handler
        self.lock = threading.Lock()
        self.project = self.token = self.role = None
        self.expires = 0

    def close(self):
        try:
            self.h.connection.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass

    def write(self, opcode, data):
        n = len(data)
        header = bytes([128|opcode]) + (bytes([n]) if n<126 else b'\x7e'+struct.pack('>H',n) if n<65536 else b'\x7f'+struct.pack('>Q',n))
        with self.lock:
            self.h.connection.sendall(header+data)

    def send(self, m, jpeg=None):
        value = dict(m, v=1, project=self.project, token=self.token)
        if jpeg is None:
            self.write(1,json.dumps(value,separators=(',',':')).encode())
        else:
            self.write(2,encode_frame(value,jpeg))

    def exact(self, n):
        data = self.h.rfile.read(n)
        if len(data)!=n:
            raise EOFError()
        return data

    def read(self):
        message = bytearray()
        kind = None
        while True:
            a,b = self.exact(2)
            op,n = a&15,b&127
            if a&112 or not b&128 or op not in (0,1,2,8,9,10):
                raise ValueError('Invalid WebSocket frame')
            if n==126:
                n = struct.unpack('>H',self.exact(2))[0]
            elif n==127:
                n = struct.unpack('>Q',self.exact(8))[0]
            if n+len(message)>MAX_PACKET or (op>=8 and (n>125 or not a&128)):
                raise ValueError('Invalid WebSocket length')
            mask=self.exact(4)
            raw=self.exact(n)
            key=(mask*((n+3)//4))[:n]
            data=(int.from_bytes(raw,'big')^int.from_bytes(key,'big')).to_bytes(n,'big')
            if op==8:
                raise EOFError()
            if op>=9:
                if op==9:
                    self.write(10,data)
                continue
            if (kind is None)==(op==0):
                raise ValueError('Invalid fragment')
            kind=kind or op
            message.extend(data)
            if a&128:
                break
        if kind==2:
            return decode_frame(bytes(message))
        if len(message)>4096:
            raise ValueError('Oversized text')
        return json.loads(message.decode()),None


class Hub:
    def __init__(self, upstream):
        self.upstream=upstream
        self.lock=threading.RLock()
        self.rooms={}

    def verify(self, peer, watch=False):
        payload=json.dumps(dict(project=peer.project,token=peer.token,watch=watch)).encode()
        req=Request(f'http://127.0.0.1:{self.upstream}/api/phone/verify',payload,headers={'Content-Type':'application/json','X-Pooh-Phone-Bridge':'1'})
        with urlopen(req, timeout=13 if watch else 3) as r:
            grant=json.load(r)
        if grant.get('project')!=peer.project or grant.get('role')!=peer.role or grant['expires']<=time.time():
            raise ValueError('Invalid session')
        peer.expires=grant['expires']

    def revoke(self, peer):
        with self.lock:
            room=self.rooms.get(peer.project)
            if not room or peer not in room['peers'].values():
                return
            peers=list(self.rooms.pop(peer.project)['peers'].values())
        for p in peers:
            p.close()

    def monitor(self, peer, done):
        while not done.is_set():
            start=time.monotonic()
            try:
                if time.time()>=peer.expires:
                    raise ValueError('Expired')
                # The authority wakes this bounded long poll immediately on revocation.
                self.verify(peer,watch=True)
            except (OSError,ValueError,KeyError):
                self.revoke(peer)
                return
            done.wait(max(0, min(10-(time.monotonic()-start),peer.expires-time.time())))

    def serve(self, h, role):
        peer=Peer(h)
        done=threading.Event()
        try:
            h.connection.settimeout(10)
            msg,_=peer.read()
            if not isinstance(msg,dict):
                raise ValueError('Invalid opening message')
            if role=='desktop':
                if msg.get('type')!='localProbe' or not re.fullmatch('[a-f0-9]{32}',msg.get('nonce','')):
                    return
                with self.lock:
                    room=self.rooms.get(msg.get('project'))
                    if not room or 'phone' not in room['peers']:
                        return
                    proof=hmac.new(room['secret'].encode(),('pooh-local:'+msg['nonce']).encode(),hashlib.sha256).hexdigest()
                peer.write(1,json.dumps(dict(type='localProof',proof=proof)).encode())
                msg,_=peer.read()
            validate_message(msg)
            if msg['type']!='hello':
                return
            peer.project,peer.token,peer.role=msg['project'],msg['token'],role
            self.verify(peer)
            if role=='desktop':
                with self.lock:
                    partner=room['peers'].get('phone')
                if partner is None:
                    return
                try:
                    self.verify(partner)
                except (OSError,ValueError,KeyError):
                    self.revoke(partner)
                    return
            with self.lock:
                if role=='phone':
                    if not re.fullmatch('[a-f0-9]{64}',msg.get('secret','')):
                        return
                    room=self.rooms.setdefault(peer.project,{'peers':{},'pending':{},'preview':False})
                    if role not in room['peers']:
                        room['secret']=msg['secret']
                elif self.rooms.get(peer.project) is not room:
                    return
                if role in room['peers']:
                    return
                room['peers'][role]=peer
                both=len(room['peers'])==2
                joined=list(room['peers'].values())
            for p in joined:
                p.send(dict(type='localStatus',ready=both))
            threading.Thread(target=self.monitor,args=(peer,done),daemon=True).start()
            h.connection.settimeout(30)
            guard=StreamGuard(peer.project,role,msg['seq'])
            while True:
                msg,jpeg=peer.read()
                if jpeg is None:
                    validate_message(msg)
                guard.accept(msg)
                kind=msg['type']
                if kind in ('bye','bridge_offer') or not hmac.compare_digest(msg['token'],peer.token) or time.time()>=peer.expires:
                    raise ValueError('Invalid local session')
                if kind=='ping':
                    peer.send(dict(type='pong',seq=msg['seq']))
                    continue
                with self.lock:
                    dest=room['peers'].get('phone' if role=='desktop' else 'desktop')
                    if self.rooms.get(peer.project) is not room or not dest:
                        continue
                    pending=room['pending']
                    if kind=='preview':
                        room['preview']=msg['enabled']
                        acknowledge(pending,msg)
                    if kind=='frame' and (jpeg is None or not room['preview'] or not guard.frame_slot(True)
                                          or not reserve_frame(pending,msg['seq'],len(jpeg),peer,True)):
                        continue
                if kind in ('pose','command'):
                    msg['execute']=True
                dest.send(msg,jpeg)
        except (OSError,ValueError,EOFError,KeyError,TypeError):
            pass
        finally:
            done.set()
            others=[]
            with self.lock:
                room=self.rooms.get(peer.project)
                if room and room['peers'].get(role) is peer:
                    room['peers'].pop(role)
                    others=list(room['peers'].values())
                    room['pending'].clear()
                    if role=='phone' or not others:
                        self.rooms.pop(peer.project,None)
            for other in others:
                try:
                    self.verify(other)
                    other.send(dict(type='localStatus',ready=False))
                except (OSError,ValueError,KeyError):
                    other.close()
                if role=='phone':
                    other.close()
            peer.close()


def upgrade(h, role):
    if (h.headers.get('Upgrade','').lower()!='websocket' or h.headers.get('Sec-WebSocket-Version')!='13'
            or 'upgrade' not in [s.strip().lower() for s in h.headers.get('Connection','').split(',')]):
        h.send_error(400)
        return
    key=h.headers.get('Sec-WebSocket-Key','')
    try:
        if len(base64.b64decode(key,validate=True))!=16:
            raise ValueError()
    except ValueError:
        h.send_error(400)
        return
    accept=base64.b64encode(hashlib.sha1((key+'258EAFA5-E914-47DA-95CA-C5AB0DC85B11').encode()).digest()).decode()
    h.send_response(101)
    h.send_header('Upgrade','websocket')
    h.send_header('Connection','Upgrade')
    h.send_header('Sec-WebSocket-Accept',accept)
    h.end_headers()
    h.close_connection=True
    h.connection.setsockopt(socket.IPPROTO_TCP,socket.TCP_NODELAY,1)
    h.server.hub.serve(h,role)
