#!/usr/bin/env python3
"""Patch 05: site buttons load in the existing kiosk tab (stays fullscreen).

Replaces patch 04's open_site(). Sends Chrome DevTools Protocol Page.navigate to the kiosk tab over
a bare websocket (Python standard library only, nothing to install), then closes any other tabs.

Apply after patch 04. Usage: sudo python3 05_site_buttons_navigate.py /scripts/mod_buttons.py
Saves the previous version as mod_buttons.py.v3.
"""
import sys, shutil
path = sys.argv[1]
src = open(path).read()

def sub(old, new):
    global src
    if src.count(old) != 1:
        sys.exit(f'patch failed, text not found exactly once: {old.strip()[:60]!r}')
    src = src.replace(old, new)

sub("import urllib.request\n", "import urllib.request\nimport socket\nimport base64\nimport os\n")

sub("""    def open_site(self, url: str):
        # show url in a fresh tab, then close every other tab
        try:
            old = [t for t in json.loads(self.devtools('')) if t.get('type') == 'page']
            new = json.loads(self.devtools('/new?' + url))
            self.devtools(f"/activate/{new['id']}")
            for t in old:
                if t['id'] != new['id']:
                    self.devtools(f"/close/{t['id']}")
            self.current_home = url
            self.log.info(f'Switched kiosk to {url}')
        except Exception as ex:
            self.log.warning(f'Could not switch kiosk to {url}: {ex}')
""", """    def cdp(self, ws_url: str, method: str, params: dict):
        # send one Chrome DevTools Protocol command over a bare websocket (stdlib only)
        hostport, path = ws_url[len('ws://'):].split('/', 1)
        host, port = hostport.rsplit(':', 1)
        sock = socket.create_connection((host, int(port)), timeout=3)
        try:
            key = base64.b64encode(os.urandom(16)).decode()
            sock.sendall((f'GET /{path} HTTP/1.1\\r\\nHost: {hostport}\\r\\nUpgrade: websocket\\r\\n'
                          f'Connection: Upgrade\\r\\nSec-WebSocket-Key: {key}\\r\\nSec-WebSocket-Version: 13\\r\\n\\r\\n').encode())
            resp = b''
            while b'\\r\\n\\r\\n' not in resp:
                chunk = sock.recv(1024)
                if not chunk:
                    raise ConnectionError('DevTools closed the websocket handshake')
                resp += chunk
            status = resp.split(b'\\r\\n', 1)[0]
            if b' 101 ' not in status:
                raise ConnectionError(status.decode(errors='replace'))
            payload = json.dumps({'id': 1, 'method': method, 'params': params}).encode()
            mask = os.urandom(4)
            header = bytearray([0x81])
            if len(payload) < 126:
                header.append(0x80 | len(payload))
            else:
                header.append(0x80 | 126)
                header += struct.pack('>H', len(payload))
            sock.sendall(bytes(header) + mask + bytes(b ^ mask[i % 4] for i, b in enumerate(payload)))
            try:
                sock.recv(4096)
            except socket.timeout:
                pass
        finally:
            sock.close()

    def open_site(self, url: str):
        # load url in the existing kiosk tab (stays fullscreen), then close any other tabs
        try:
            tabs = [t for t in json.loads(self.devtools('')) if t.get('type') == 'page']
            if not tabs:
                raise RuntimeError('no browser tab found')
            home = getattr(self, 'current_home', None) or self.config.get('url') or ''
            kiosk = next((t for t in tabs if home and t.get('url', '').startswith(home)), tabs[-1])
            ws = kiosk.get('webSocketDebuggerUrl') or f"ws://127.0.0.1:9222/devtools/page/{kiosk['id']}"
            self.cdp(ws, 'Page.navigate', {'url': url})
            for t in tabs:
                if t['id'] != kiosk['id']:
                    self.devtools(f"/close/{t['id']}")
            self.devtools(f"/activate/{kiosk['id']}")
            self.current_home = url
            self.log.info(f'Switched kiosk to {url}')
        except Exception as ex:
            self.log.warning(f'Could not switch kiosk to {url}: {ex}')
""")

shutil.copy(path, path + '.v3')
open(path, 'w').write(src)
print('patched', path, '- previous version saved as', path + '.v3')
