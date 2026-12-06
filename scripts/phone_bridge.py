#!/usr/bin/env python3
"""Restricted HTTPS LAN bridge to an existing local SSH tunnel (stdlib only).

Certificate creation uses mkcert when installed, otherwise the system openssl CLI.
Neither program is downloaded, and no trust store is modified automatically.
"""
import argparse
import sys
from tempfile import TemporaryDirectory
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import ipaddress
from pathlib import Path
import select
import secrets
import shutil
import socket
import ssl
import subprocess
from urllib.parse import urlsplit

sys.path.insert(0,str(Path(__file__).resolve().parent))
from phone_local import Hub, desktop_allowed, upgrade as local_upgrade

STATIC = {'/phone', '/phone.html', '/phone.js', '/phone-core.js', '/phone-transport.js',
          '/phone.css', '/i18n.js', '/i18n-en.js', '/phone-ca.crt'}
POST = {'/api/phone/exchange', '/api/phone/disconnect','/api/phone/verify'}


def allowed(method, target, upgrade=False):
    parsed = urlsplit(target)
    if parsed.scheme or parsed.netloc or parsed.fragment or not target.startswith('/'):
        return False
    path = parsed.path
    return ((method == 'GET' and path in STATIC and not upgrade)
            or (method == 'POST' and path in POST and not upgrade)
            or (method == 'GET' and path in ('/api/phone/ws','/api/phone/local') and upgrade))


def lan_ip():
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        try:
            s.connect(('10.255.255.255', 1))
            return s.getsockname()[0]
        except OSError:
            return socket.gethostbyname(socket.gethostname())


LAN_CA_NETWORKS = (
    '10.0.0.0/255.0.0.0',
    '172.16.0.0/255.240.0.0',
    '192.168.0.0/255.255.0.0',
    '127.0.0.0/255.0.0.0',
)
LAN_CA_NAMES = (*('IP:' + net for net in LAN_CA_NETWORKS), 'DNS:localhost')


def restricted_ca(openssl, path):
    if not path.is_file():
        return False
    result = subprocess.run(
        [openssl, 'x509', '-in', str(path), '-noout', '-ext', 'nameConstraints'],
        capture_output=True, text=True,
    )
    lines = [line.strip() for line in result.stdout.splitlines()]
    return (result.returncode == 0
            and lines[:2] == ['X509v3 Name Constraints: critical', 'Permitted:']
            and set(lines[2:]) == set(LAN_CA_NAMES))


def certificates(folder, address):
    address = ipaddress.IPv4Address(address)
    if not any(address in ipaddress.IPv4Network(net) for net in LAN_CA_NETWORKS):
        raise ValueError('Use an RFC 1918 LAN or loopback IPv4 address for the phone bridge.')
    address = str(address)
    folder.mkdir(parents=True, exist_ok=True, mode=0o700)
    cert, key, ca = [folder / n for n in ('phone.pem', 'phone-key.pem', 'phone-ca.crt')]
    identity = folder / 'address.txt'
    issuer = folder / 'issuer.txt'
    mkcert = shutil.which('mkcert')
    mode = 'mkcert' if mkcert else 'openssl'
    cached_mode = issuer.read_text() if issuer.is_file() else ''
    openssl = shutil.which('openssl') if not mkcert else None
    if mkcert:
        print('Phone trust uses this computer’s general-purpose mkcert root CA. '
              '手机上安装的是这台电脑通用的 mkcert 根证书。', flush=True)
    elif not openssl:
        raise SystemExit('Install mkcert or OpenSSL first. No Python packages are needed.')

    ca_key = folder / 'ca-key.pem'
    reuse_ca = not mkcert and ca_key.is_file() and restricted_ca(openssl, ca)
    if ((mkcert and cached_mode == mode) or reuse_ca) and all(
        p.is_file() for p in (cert, key, ca, identity)
    ) and identity.read_text() == address:
        return cert, key, ca

    with TemporaryDirectory(prefix='issue-', dir=folder) as temporary:
        temp = Path(temporary)
        new_cert, new_key, new_ca = (temp / p.name for p in (cert, key, ca))
        if mkcert:
            subprocess.run([mkcert, '-cert-file', str(new_cert), '-key-file', str(new_key),
                            address, 'localhost'], check=True)
            root = subprocess.check_output([mkcert, '-CAROOT'], text=True).strip()
            shutil.copyfile(Path(root) / 'rootCA.pem', new_ca)
        else:
            def run(*args):
                subprocess.run([openssl, *map(str, args)], check=True,
                               stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)

            signer, signer_key = ca, ca_key
            if not reuse_ca:
                signer, signer_key = new_ca, temp / ca_key.name
                run('req', '-x509', '-newkey', 'rsa:2048', '-nodes', '-days', '365',
                    '-keyout', signer_key, '-out', signer, '-subj', '/CN=Pooh Phone Local CA',
                    '-addext', 'basicConstraints=critical,CA:TRUE',
                    '-addext', 'keyUsage=critical,keyCertSign,cRLSign',
                    '-addext', 'nameConstraints=critical,permitted;' + ',permitted;'.join(LAN_CA_NAMES))
                signer_key.chmod(0o600)
            csr, extensions = temp / 'phone.csr', temp / 'phone.ext'
            extensions.write_text(
                f'subjectAltName=IP:{address},DNS:localhost\n'
                'basicConstraints=critical,CA:FALSE\n'
                'keyUsage=critical,digitalSignature,keyEncipherment\n'
                'extendedKeyUsage=serverAuth\n'
            )
            run('req', '-newkey', 'rsa:2048', '-nodes', '-keyout', new_key,
                '-out', csr, '-subj', '/CN=Pooh Phone')
            run('x509', '-req', '-in', csr, '-CA', signer, '-CAkey', signer_key,
                '-set_serial', '0x' + secrets.token_hex(16),
                '-days', '90', '-out', new_cert, '-extfile', extensions)
            run('verify', '-CAfile', signer, '-verify_ip', address, new_cert)
            if not reuse_ca:
                if ca.is_file():
                    print('Replaced the old phone CA. Remove its certificate from the phone and install the new one. '
                          '请删除手机上旧的 Pooh 根证书，再安装新的证书。', flush=True)
                signer_key.replace(ca_key)
        new_key.chmod(0o600)
        if new_ca.is_file():
            new_ca.replace(ca)
        new_key.replace(key)
        new_cert.replace(cert)
        issuer.write_text(mode)
        identity.write_text(address)
    return cert, key, ca


class Bridge(BaseHTTPRequestHandler):
    protocol_version = 'HTTP/1.1'

    def log_message(self, *_):
        pass  # No request paths, tokens, or device names in logs.

    def do_GET(self):
        self.proxy()

    def do_POST(self):
        self.proxy()

    def proxy(self):
        upgrade = self.headers.get('Upgrade', '').lower() == 'websocket'
        if self.server.desktop:
            if (self.path!='/api/phone/local' or self.command!='GET' or not desktop_allowed(
                    self.client_address[0],self.headers.get('Origin'),self.server.upstream)):
                self.send_error(403)
                return
            local_upgrade(self,'desktop')
            return
        if self.path=='/api/phone/local' and self.command=='GET':
            if self.headers.get('Origin')!=self.server.origin:
                self.send_error(403)
                return
            local_upgrade(self,'phone')
            return
        if not allowed(self.command, self.path, upgrade):
            self.send_error(403, 'Phone controls only')
            return
        if self.headers.get('Transfer-Encoding'):
            self.send_error(400, 'Chunked requests are not supported')
            return
        try:
            size = int(self.headers.get('Content-Length', '0'))
        except ValueError:
            size = -1
        if size < 0 or size > 4096 or (self.command == 'GET' and size):
            self.send_error(413)
            return
        if urlsplit(self.path).path == '/phone-ca.crt':
            data = self.server.ca.read_bytes()
            self.send_response(200)
            self.send_header('Content-Type', 'application/x-x509-ca-cert')
            self.send_header('Content-Disposition', 'attachment; filename="pooh-phone-ca.crt"')
            self.send_header('Content-Length', str(len(data)))
            self.end_headers()
            self.wfile.write(data)
            return
        self.connection.settimeout(10)
        self.connection.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        data = self.rfile.read(size)
        if len(data) != size:
            self.send_error(400)
            return
        try:
            with socket.create_connection(('127.0.0.1', self.server.upstream), timeout=10) as upstream:
                upstream.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
                headers = [('Host', '127.0.0.1'), ('X-Pooh-Phone-Bridge', '1'), ('Connection', 'Upgrade' if upgrade else 'close')]
                # Allowlist, never forward desktop credentials or proxy identity headers.
                for name in ('Content-Type', 'Sec-WebSocket-Key', 'Sec-WebSocket-Version', 'Upgrade'):
                    value = self.headers.get(name)
                    if value:
                        headers.append((name, value))
                request = f'{self.command} {self.path} HTTP/1.1\r\n'+''.join(f'{k}: {v}\r\n' for k,v in headers)+f'Content-Length: {len(data)}\r\n\r\n'
                upstream.sendall(request.encode('latin1')+data)
                self.close_connection = True
                # Raw bidirectional stream preserves WebSocket framing and upgrade response.
                self.connection.settimeout(10)
                while True:
                    ready = [self.connection] if upgrade and self.connection.pending() else select.select([upstream, self.connection] if upgrade else [upstream], [], [], 15)[0]
                    if not ready:
                        return
                    for source in ready:
                        chunk = source.recv(65536)
                        if not chunk:
                            return
                        destination = self.connection if source is upstream else upstream
                        destination.sendall(chunk)
        except (OSError, ValueError):
            self.close_connection = True


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--upstream', type=int, default=18767, help='Existing SSH tunnel on 127.0.0.1')
    p.add_argument('--port', type=int, default=8443)
    p.add_argument('--listen', default='0.0.0.0')
    p.add_argument('--ip', default=None, help='Computer LAN IPv4 address, if auto-detection chooses a VPN')
    p.add_argument('--cert-dir', type=Path, default=Path.home()/'.pooh-phone')
    a = p.parse_args()
    address = str(ipaddress.IPv4Address(a.ip or lan_ip()))
    cert, key, ca = certificates(a.cert_dir, address)
    server = ThreadingHTTPServer((a.listen, a.port), Bridge)
    server.desktop = False
    server.origin = f'https://{address}:{a.port}'
    server.hub = Hub(a.upstream)
    desktop = None
    try:
        desktop = ThreadingHTTPServer(('127.0.0.1',8444),Bridge)
    except OSError as exc:
        print(f'Local desktop port unavailable ({exc}); cluster forwarding remains available.',flush=True)
    else:
        desktop.desktop,desktop.upstream,desktop.hub=True,a.upstream,server.hub
        desktop.daemon_threads=True
        threading.Thread(target=desktop.serve_forever,daemon=True).start()
    server.daemon_threads = True
    server.upstream, server.ca = a.upstream, ca
    tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    tls.minimum_version = ssl.TLSVersion.TLSv1_2
    tls.load_cert_chain(cert, key)
    server.socket = tls.wrap_socket(server.socket, server_side=True)
    url = f'https://{address}:{a.port}'
    print(f'Pooh phone bridge: {url} -> 127.0.0.1:{a.upstream}', flush=True)
    print(f'在电脑配对框填写 / Paste into desktop pairing: {url}\n'
          f'CA certificate / 证书: {ca}\n'
          '把 CA 证书通过 AirDrop/USB 传给手机（或在浏览器访问下方证书地址下载）。\n'
          'iPhone: 设置 → 已下载描述文件 → 安装；设置 → 通用 → 关于本机 → 证书信任设置 → 启用完全信任。\n'
          'iPhone: Settings → Profile Downloaded → Install; General → About → Certificate Trust Settings → enable full trust.\n'
          'Android: Settings → Security → Encryption & credentials → Install a certificate → CA certificate.\n'
          f'证书下载 / Certificate download: {url}/phone-ca.crt\n'
          '先确认手机访问 HTTPS 没有证书警告，再扫码，并点击「允许使用动作与方向」。\n'
          'Trust the CA first, scan the QR code, then tap Allow motion and orientation.\n'
          'Ctrl-C 停止中转 / stop bridge. Remove this local CA from the phone when no longer needed.', flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        if desktop is not None:
            desktop.shutdown()
            desktop.server_close()
        server.server_close()


if __name__ == '__main__':
    main()
