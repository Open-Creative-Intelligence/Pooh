"""Stdlib wire format shared by the workbench and the LAN bridge."""
import base64
import json
import math
import re
import struct
import time

MAX_JPEG = 60 * 1024
MAX_HEADER = 2048
COMMON = {'clock', 'clockReply', 'diagnostics'}
BY_ROLE = {'phone': COMMON | {'pose','preview','command','bridge_offer','bye','ping'},
           'desktop': COMMON | {'telemetry','frame','ack','ping'}}


def jpeg_size(data):
    if not 4 <= len(data) <= MAX_JPEG or not data.startswith(b'\xff\xd8') or not data.endswith(b'\xff\xd9'):
        raise ValueError('Invalid JPEG')
    i = 2
    while i+4 < len(data) and data[i] == 255:
        i += 1
        while i < len(data) and data[i] == 255:
            i += 1
        if i+3 >= len(data):
            break
        marker = data[i]
        length = int.from_bytes(data[i+1:i+3], 'big')
        if length < 2 or i+1+length > len(data) or marker == 0xda:
            break
        if marker in (0xc0, 0xc1, 0xc2) and length >= 8:
            height, width = struct.unpack_from('>HH', data, i+4)
            return width, height
        i += 1 + length
    raise ValueError('Invalid JPEG header')


def decode_frame(data):
    if len(data) < 5 or len(data) > 2+MAX_HEADER+MAX_JPEG:
        raise ValueError('Invalid binary frame')
    n = int.from_bytes(data[:2],'big')
    if not 1 <= n <= MAX_HEADER or n+2 >= len(data):
        raise ValueError('Invalid binary header')
    m = json.loads(data[2:2+n].decode('utf-8'))
    raw = data[2+n:]
    if not isinstance(m,dict) or m.get('type') != 'frame':
        raise ValueError('Binary messages must be frames')
    validate_message(m, raw)
    return m, raw


def encode_frame(m, data):
    head = json.dumps(m, ensure_ascii=False, separators=(',',':')).encode()
    if len(head)>MAX_HEADER:
        raise ValueError('Oversized binary header')
    return struct.pack('>H',len(head))+head+data


def validate_message(m, jpeg=None):
    if not isinstance(m, dict) or m.get('v') != 1:
        raise ValueError('Invalid phone message')
    if not isinstance(m.get('project'), str) or not isinstance(m.get('token'), str):
        raise ValueError('Missing phone capability')
    if type(m.get('seq')) is not int or not 0 <= m['seq'] <= 2**53:
        raise ValueError('Invalid sequence')
    def number(x, limit):
        return type(x) in (float, int) and math.isfinite(x) and abs(x) <= limit
    kind = m.get('type')
    if kind == 'pose':
        q, g = m.get('q'), m.get('gesture')
        if (not isinstance(q, list) or len(q) != 4 or not all(number(x, 1) for x in q)
                or abs(sum(x*x for x in q) - 1) > .02):
            raise ValueError('Invalid quaternion')
        # Gesture counters are cumulative: a dropped packet never loses a movement.
        if not isinstance(g, list) or len(g) not in (4, 6) or not all(number(x, 10000) for x in g):
            raise ValueError('Invalid gesture')
        if not number(m.get('sensitivity'), 3) or m['sensitivity'] < .1 or m.get('lens') not in ('dolly', 'focal'):
            raise ValueError('Invalid controls')
        if 'sampleTime' in m and not number(m['sampleTime'], 2**53):
            raise ValueError('Invalid sample time')
        if 'focal' in m and (not number(m['focal'], 85) or m['focal'] < 14):
            raise ValueError('Invalid focal length')
        if type(m.get('locked')) is not bool:
            raise ValueError('Invalid lock')
    elif kind == 'command':
        if m.get('action') not in ('recenter', 'snapshot', 'start', 'stop', 'review') or not number(m.get('smoothing'), 1) or m['smoothing'] < 0:
            raise ValueError('Invalid command')
    elif kind == 'preview':
        if m.get('resolution',480) not in (360,480,720):
            raise ValueError('Invalid resolution')
        if type(m.get('enabled')) is not bool or ('received' in m and (type(m['received']) is not int or not 0 <= m['received'] <= 2**53)):
            raise ValueError('Invalid preview receipt')
    elif kind in ('frame', 'telemetry'):
        for key, limit in (('t', 60), ('duration', 60), ('aspect', 10), ('focal', 400)):
            if not number(m.get(key), limit) or m[key] < 0:
                raise ValueError('Invalid viewfinder metadata')
        if m['aspect'] < .1 or m['focal'] < 8 or type(m.get('recording')) is not bool:
            raise ValueError('Invalid viewfinder metadata')
        for key in ('camera', 'shot'):
            if not isinstance(m.get(key), str) or len(m[key]) > 80:
                raise ValueError('Invalid viewfinder label')
        if kind == 'frame':
            limit = 720 if jpeg is not None else 480
            if any(type(m.get(k)) is not int or not 1 <= m[k] <= limit for k in ('width', 'height')):
                raise ValueError('Invalid preview dimensions')
            if jpeg is None:
                image = m.get('image')
                if not isinstance(image, str) or not image.startswith('data:image/jpeg;base64,') or len(image) > 81943:
                    raise ValueError('Invalid JPEG frame')
                jpeg = base64.b64decode(image[23:], validate=True)
            elif not number(m.get('captured'), 2**53) or m['captured'] < 0 or 'image' in m:
                raise ValueError('Invalid capture time')
            if jpeg_size(jpeg) != (m['width'], m['height']):
                raise ValueError('JPEG dimensions do not match')
    elif kind in ('clock', 'clockReply'):
        for key in ('a',) if kind == 'clock' else ('a', 'b', 'c'):
            if not number(m.get(key), 2**53) or m[key] < 0:
                raise ValueError('Invalid clock')
    elif kind == 'diagnostics':
        if not isinstance(m.get('ua'), str) or len(m['ua']) > 220:
            raise ValueError('Invalid browser')
        for key in ('renderFps','pose50','pose95','receivedFps','previewFps','frame50','frame95','bytes'):
            if m.get(key) is not None and (not number(m[key], 2**53) or m[key] < 0):
                raise ValueError('Invalid diagnostics')
    elif kind == 'bridge_offer':
        if not isinstance(m.get('secret'), str) or not re.fullmatch('[a-f0-9]{64}', m['secret']):
            raise ValueError('Invalid local handshake')
    elif kind == 'ack':
        if type(m.get('ref')) is not int or type(m.get('ok')) is not bool or type(m.get('recording')) is not bool or not isinstance(m.get('message',''),str) or len(m.get('message',''))>160:
            raise ValueError('Invalid command acknowledgement')
    elif kind not in ('hello', 'ping', 'ack', 'bye'):
        raise ValueError('Invalid message type')
    return m



class StreamGuard:
    """One sequence and message budget per authenticated socket, on either path."""
    def __init__(self, project, role, first):
        self.project, self.role, self.last = project, role, first
        self.since = time.monotonic()
        self.allowance = 200.
        self.frames = []

    def accept(self, m):
        if m['project'] != self.project or m['seq'] <= self.last or m['type'] not in BY_ROLE[self.role]:
            raise PermissionError('Invalid scope, role, or sequence')
        now = time.monotonic()
        self.allowance = min(200., self.allowance + (now-self.since)*100)-1
        self.since, self.last = now, m['seq']
        if self.allowance < 0:
            raise ValueError('Message rate exceeded')

    def frame_slot(self, binary):
        now = time.monotonic()
        self.frames = [t for t in self.frames if now-t < 1]
        if len(self.frames) >= (24 if binary else 10):
            return False
        self.frames.append(now)
        return True


def acknowledge(pending, request):
    if not request['enabled'] or 'received' not in request:
        pending.clear()
    elif request['received'] in pending:
        for seq in list(pending):
            if seq <= request['received']:
                pending.pop(seq)


def reserve_frame(pending, seq, size, owner, binary):
    # Keep old text-frame clients within their original aggregate byte budget.
    budget = 2*MAX_JPEG if binary else MAX_JPEG
    if len(pending) >= 2 or sum(n for _,n in pending.values())+size > budget:
        return False
    pending[seq] = (owner, size)
    return True
