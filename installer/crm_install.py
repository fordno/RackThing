#!/usr/bin/env python3
"""carthing-rack-monitor installer (v1.3.1)

Patches superbird-debian-kiosk v2.0 so that:
  - Config page gets a "Kiosk Sites" tab: one URL per top button (1-4 and m), and a switch that
    hides the Home Assistant tabs
  - Top buttons load their site fullscreen in the kiosk tab
  - The back button closes an extra tab if one opened, otherwise steps back one page
  - Web UI screen viewer follows a new "Web Viewer Orientation" setting
  - Dark and light themes for the web UI, with a switch at the top right ("Config Page Theme" sets the
    default; Original keeps the stock look)
  - Home Assistant is optional: skipped without a token, unchanged with one
  - No extra packages (no xdotool); talks to Chromium DevTools with the Python standard library

Run it where the kiosk scripts live:
  - On the Car Thing (/scripts): patches the live files, moves any site URLs out of the
    Home Assistant button boxes, and restarts the kiosk
  - On the host Pi (/repo/files/data/scripts): patches the copy the Host Maintenance Center keeps

  sudo python3 crm_install.py               install, or reinstall over an older version
  sudo python3 crm_install.py --uninstall   put the original files back
  sudo python3 crm_install.py --check       show what it would do, change nothing
  sudo python3 crm_install.py --target DIR  use a different scripts folder

Every change starts from the original upstream file, checked by SHA-256. If no original copy
is found, nothing is written.
"""
import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys

VERSION = '1.3.1'
MARKER = f'# carthing-rack-monitor {VERSION}'
MARKER_PREFIX = '# carthing-rack-monitor '
STOCK_SUFFIX = '.crm-stock'

# superbird-debian-kiosk v2.0 / v2.0.1 (identical for these files)
STOCK_SHA256 = {
    'mod_buttons.py': 'fff64dd57fba74cfd92a621cd3d9b9ecd9f4bf043aeb41d9de096f3c875acd7b',
    'page_renderer.py': 'b0b37f11f392603ab3515c07f087dd7592b4f76ce6b4a1585a40daf76ec44668',
    'config_schema.py': 'b0ffd7e0c3c1ac88324f0f9b307b4012f0db01b30960757cc799b008cc524c4e',
}
# backups other tools or the earlier 0.1 patches may have left behind
OTHER_BACKUPS = ['.orig', '.bak', '.v1', '.v2', '.v2b', '.v3']

CARTHING_DIR = '/scripts'
HOST_REPO = '/repo'
HOST_DIR = '/repo/files/data/scripts'
CONFIG_JSON = '/etc/kiosk/config.json'


class PatchError(Exception):
    pass


def sha256(data: str) -> str:
    return hashlib.sha256(data.encode('utf-8')).hexdigest()


def sub(src: str, old: str, new: str, what: str) -> str:
    if src.count(old) != 1:
        raise PatchError(f'{what}: expected text found {src.count(old)} times, not once')
    return src.replace(old, new)


# ---------------------------------------------------------------------------------------------
# config_schema.py
# ---------------------------------------------------------------------------------------------

def site_param(n: str, label: str) -> str:
    return f'''            {{
                "name": "site_button_{n}",
                "label": "{label}",
                "tooltip": "Full URL (http:// or https://) to show when {label.lower()} is pressed. Leave empty to use the Home Assistant setting on the Home Assistant Buttons tab",
                "default": "",
                "type": "str"
            }},
'''


SITE_CATEGORY = '''    {
        'label': 'Kiosk Sites',
        'description': 'Give each top button a site to show fullscreen in the kiosk. Empty buttons fall back to Home Assistant (Home Assistant Buttons tab)',
        'parameters': [
''' + ''.join(site_param(n, f'Button {n}') for n in '1234') + site_param('5', 'Button 5') .replace(
    '"label": "Button 5"', '"label": "Button 5 (recessed m)"') + '''            {
                "name": "esc_action",
                "label": "Button next to knob",
                "tooltip": "Browser back: close an extra tab, otherwise go back one page. Home Assistant: call the scene set on the Knob tab",
                "default": "browser",
                "type": "select",
                "variant": "dropdown",
                "select_values": {
                    "browser": "Browser back",
                    "ha": "Home Assistant scene"
                }
            },
        ]
    },
'''

VIEWER_PARAM = '''            {
                "name": "viewer_orientation",
                "label": "Web Viewer Orientation",
                "tooltip": "Shape of the Device Screen box on this page. Auto follows Screen Rotation (right for the portrait image); pick Landscape for the landscape image",
                "default": "auto",
                "type": "select",
                "variant": "dropdown",
                "select_values": {
                    "auto": "Auto (follow Screen Rotation)",
                    "landscape": "Landscape",
                    "portrait": "Portrait"
                }
            },
            {
                "name": "ui_theme",
                "label": "Config Page Theme",
                "tooltip": "Default look of this web page. The switch at the top right changes it for just your browser. Original is the kiosk's stock grey look (no switch)",
                "default": "dark",
                "type": "select",
                "variant": "dropdown",
                "select_values": {
                    "dark": "Dark",
                    "light": "Light",
                    "original": "Original"
                }
            },
'''


def patch_config_schema(src: str) -> str:
    src = sub(src, '"""\nKiosk Config Schema\n"""\n', f'"""\nKiosk Config Schema\n"""\n{MARKER}\n', 'schema header')
    # brightness slider: stock max of 256 translates to backlight 0, which is off. Top out at 255 (brightest)
    src = sub(src, '''                "tooltip": "Adjust the brightness of the screen, when on",
                "default": 128,
                "type": "int",
                "variant": "slider",
                "comment": "Brightness is actually 255 (off) to 1 (brightest), and 0 (off). This translation will be done by backend",
                "validation": {
                    "min": 0,
                    "max": 256,
                    "step": 4
                }''', '''                "tooltip": "Brightness of the screen when on: 255 is brightest, 0 turns the backlight off",
                "default": 128,
                "type": "int",
                "variant": "slider",
                "comment": "Brightness is actually 255 (off) to 1 (brightest), and 0 (off). This translation will be done by backend",
                "validation": {
                    "min": 0,
                    "max": 255,
                    "step": 5
                }''', 'schema brightness')
    # viewer setting at the end of the Screen tab (after Screen Rotation)
    src = sub(src, '''                    "UD": "Upside-Down"
                }
            },
''', '''                    "UD": "Upside-Down"
                }
            },
''' + VIEWER_PARAM, 'schema screen tab')
    # Kiosk Sites tab right after Browser (the Home Assistant tabs are already last)
    src = sub(src, '''    {
        'label': 'VNC Server',''', SITE_CATEGORY + '''    {
        'label': 'VNC Server',''', 'schema VNC tab')
    # rename the original side-buttons tab so it doesn't read like "Kiosk Sites"
    src = sub(src, "'label': 'Side Buttons',", "'label': 'Home Assistant Buttons',", 'schema side buttons label')
    src = sub(src, "'label': 'HomeAssistant',", "'label': 'Home Assistant',", 'schema HA label')
    src = sub(src, "'description': 'Assign a scene, automation, or script to buttons on side',",
              "'description': 'Home Assistant scene, automation, or script per button (used when that button has no site on the Kiosk Sites tab)',",
              'schema side buttons')
    return src


# ---------------------------------------------------------------------------------------------
# page_renderer.py
# ---------------------------------------------------------------------------------------------

HA_TOGGLE_METHOD = r'''    def crm_theme_default(self) -> str:
        try:
            theme = str(self.config.get('ui_theme'))
        except KeyError:
            theme = 'dark'
        return theme if theme in ('dark', 'light', 'original') else 'dark'

    def crm_theme_head(self) -> str:
        # carthing-rack-monitor: apply this browser's saved theme (or the configured default) before drawing
        default = self.crm_theme_default()
        if default == 'original':
            return ''
        return ('<script>(function(){var t="' + default + '";'
                'try{var s=window.localStorage.getItem("crm_theme");if(s==="dark"||s==="light"){t=s;}}catch(e){}'
                'document.documentElement.setAttribute("data-crm-theme",t);})();</script>')

    def crm_theme_switch(self) -> str:
        # carthing-rack-monitor: light mode switch at the top right, remembered per browser
        if self.crm_theme_default() == 'original':
            return ''
        return ('<div id="crm_theme_row">'
                '<label class="crm_switch"><input type="checkbox" id="crm_theme_toggle"><span class="crm_slider"></span></label>'
                '<label class="crm_text" for="crm_theme_toggle">Light mode</label></div>'
                '<script>(function(){var box=document.getElementById("crm_theme_toggle");'
                'box.checked=document.documentElement.getAttribute("data-crm-theme")==="light";'
                'box.addEventListener("change",function(){var t=box.checked?"light":"dark";'
                'document.documentElement.setAttribute("data-crm-theme",t);'
                'try{window.localStorage.setItem("crm_theme",t);}catch(e){}});})();</script>')

    def crm_add_ha_toggle(self, configform: str) -> str:
        """carthing-rack-monitor: switch under the config tabs that hides the Home Assistant tabs.
        Starts on when a Home Assistant token is set; each browser then remembers its own choice."""
        try:
            has_token = bool(str(self.config.get('ha_token') or '').strip())
        except KeyError:
            has_token = False
        checked = ' checked' if has_token else ''
        toggle = (
            '<style>'
            '#crm_ha_row{display:flex;align-items:center;gap:10px;margin:8px 0 12px 0;}'
            '#crm_ha_row .crm_switch{position:relative;display:inline-block;width:42px;height:22px;flex:none;}'
            '#crm_ha_row .crm_switch input{opacity:0;width:0;height:0;}'
            '#crm_ha_row .crm_slider{position:absolute;cursor:pointer;inset:0;background:var(--crm-border,#666);border-radius:22px;transition:.2s;}'
            '#crm_ha_row .crm_slider:before{content:"";position:absolute;height:16px;width:16px;left:3px;top:3px;background:#fff;border-radius:50%;transition:.2s;}'
            '#crm_ha_row input:checked + .crm_slider{background:var(--crm-accent,#2e8b57);}'
            '#crm_ha_row input:checked + .crm_slider:before{transform:translateX(20px);}'
            '</style>'
            '<div id="crm_ha_row">'
            f'<label class="crm_switch"><input type="checkbox" id="crm_ha_toggle"{checked}><span class="crm_slider"></span></label>'
            '<label for="crm_ha_toggle" style="cursor:pointer;">Show Home Assistant settings</label>'
            '</div>'
            '<script>(function(){'
            'var HA=["Home Assistant","Knob","Home Assistant Buttons"];'
            'var box=document.getElementById("crm_ha_toggle");'
            'function apply(show){'
            'var btns=document.querySelectorAll(".tab_button");var moved=false;'
            'btns.forEach(function(b){if(HA.indexOf(b.textContent.trim())<0){return;}'
            'b.style.display=show?"":"none";'
            'if(!show&&b.getAttribute("tab_state")==="active"){moved=true;}});'
            'if(moved&&btns.length){btns[0].click();}}'
            'var saved=null;try{saved=window.localStorage.getItem("crm_show_ha");}catch(e){}'
            'if(saved!==null){box.checked=(saved==="1");}'
            'apply(box.checked);'
            'box.addEventListener("change",function(){'
            'try{window.localStorage.setItem("crm_show_ha",box.checked?"1":"0");}catch(e){}'
            'apply(box.checked);});'
            '})();</script>'
        )
        anchor = '<div class="config_editor_tab_content">'
        if anchor in configform:
            return configform.replace(anchor, toggle + anchor, 1)
        return toggle + configform
'''


THEME_CSS = '''

CRM_THEME_CSS = \"\"\"
/* carthing-rack-monitor themes: dark (default) and light */
:root {
  --crm-bg: #0e1319; --crm-panel: #161d26; --crm-panel2: #1d2631; --crm-border: #2b3746;
  --crm-text: #e3e9ef; --crm-muted: #8d9aa8; --crm-accent: #3fb68b; --crm-accent-dark: #0b1a14;
  color-scheme: dark;
}
html[data-crm-theme="light"] {
  --crm-bg: #f3f5f8; --crm-panel: #e6eaf0; --crm-panel2: #ffffff; --crm-border: #cfd6df;
  --crm-text: #1d2430; --crm-muted: #5b6676; --crm-accent: #1f8a63; --crm-accent-dark: #ffffff;
  color-scheme: light;
}
#crm_theme_row { position: absolute; top: 16px; right: 18px; display: flex; align-items: center; gap: 8px;
  font-size: 13px; color: var(--crm-muted); z-index: 5; }
#crm_theme_row .crm_switch { position: relative; display: inline-block; width: 42px; height: 22px; }
#crm_theme_row .crm_switch input { opacity: 0; width: 0; height: 0; }
#crm_theme_row .crm_slider { position: absolute; cursor: pointer; inset: 0; background: var(--crm-border); border-radius: 22px; transition: .2s; }
#crm_theme_row .crm_slider:before { content: ""; position: absolute; height: 16px; width: 16px; left: 3px; top: 3px;
  background: #fff; border-radius: 50%; transition: .2s; }
#crm_theme_row input:checked + .crm_slider { background: var(--crm-accent); }
#crm_theme_row input:checked + .crm_slider:before { transform: translateX(20px); }
#crm_theme_row label.crm_text { cursor: pointer; }
body { background: var(--crm-bg); color: var(--crm-text); font-family: system-ui, -apple-system, "Segoe UI", Roboto, Arial, sans-serif; }
h1, h2, h3 { color: var(--crm-text); font-weight: 600; }
h1#device_name { font-size: 20px; margin: 14px 0 0 14px; }
h2 { font-size: 17px; margin: 22px 0 10px 0; padding-bottom: 6px; border-bottom: 1px solid var(--crm-border); }
h3 { color: var(--crm-muted); font-size: 12px; text-transform: uppercase; letter-spacing: .07em; }
.float-child[id="body_navbar"] { padding: 0 12px; box-sizing: border-box; }
.nav_button { height: auto; padding: 9px 0; margin-bottom: -10px; background: var(--crm-panel); border: 1px solid var(--crm-border);
  border-radius: 8px; color: var(--crm-text); transition: border-color .15s, background .15s; }
.nav_button:hover { background: var(--crm-panel2); border-color: var(--crm-accent); }
.tab_buttons_group { display: flex; flex-wrap: wrap; gap: 4px; padding-top: 10px; }
.tab_button { width: auto; min-width: 92px; height: 38px; padding: 0 16px; white-space: nowrap; font-size: 15px !important;
  border: 1px solid var(--crm-border); border-bottom: none; border-radius: 8px 8px 0 0;
  background: var(--crm-panel) !important; color: var(--crm-muted) !important; }
.tab_button:hover { color: var(--crm-text) !important; }
.tab_button[tab_state="active"] { background: var(--crm-panel2) !important; color: var(--crm-text) !important; box-shadow: inset 0 2px 0 var(--crm-accent); }
.config_editor_tab_content { background: var(--crm-panel2); color: var(--crm-text); border: 1px solid var(--crm-border);
  border-radius: 0 8px 8px 8px; top: 0; margin: 0; padding: 16px; box-shadow: none; }
.config_cat_description { color: var(--crm-muted); font-size: 14px; font-style: normal; margin-bottom: 10px; }
.input_label { color: var(--crm-text); font-size: 14px; }
.config_editor_widget_group td { padding: 3px 4px; }
input[type="text"].config_editor_input_field, input[type="url"].config_editor_input_field,
input[type="number"].config_editor_input_field, select.config_editor_input_field {
  background: var(--crm-bg); color: var(--crm-text); border: 1px solid var(--crm-border); border-radius: 6px;
  padding: 6px 8px; box-sizing: border-box; font-size: 14px; }
input.config_editor_input_field:focus, select.config_editor_input_field:focus { outline: none; border-color: var(--crm-accent); }
input[type="range"], input[type="checkbox"], input[type="radio"] { accent-color: var(--crm-accent); }
.device_button, .maint_button, input[type="submit"].config_editor_input_field {
  background: var(--crm-panel); color: var(--crm-text); border: 1px solid var(--crm-border); border-radius: 8px;
  font-size: 14px; cursor: pointer; transition: border-color .15s, background .15s; }
.device_button:hover, .maint_button:hover { border-color: var(--crm-accent); background: var(--crm-panel2); }
.device_button { width: 86px; height: 32px; margin: 0 4px 6px 0; }
.maint_button { margin: 0 6px 6px 0; }
input[type="submit"].config_editor_input_field { background: var(--crm-accent); border-color: var(--crm-accent);
  color: var(--crm-accent-dark); font-weight: 600; }
input[type="submit"].config_editor_input_field:hover { filter: brightness(1.1); }
#vnc_client_screen { border: 1px solid var(--crm-border); border-radius: 8px; background: #000; overflow: hidden; }
#config_status_label, #version_label { color: var(--crm-muted); font-size: 13px; }
.log_content { background: #0b1016; border: 1px solid var(--crm-border); border-radius: 8px; padding: 10px 12px; box-sizing: border-box; }
#page_overlay { background: #090d12; }
#crm_ha_row label { color: var(--crm-text); font-size: 14px; }
\"\"\"
'''


def patch_page_renderer(src: str) -> str:
    src = sub(src, '"""\nWebserver Page Renderer\n"""\n', f'"""\nWebserver Page Renderer\n"""\n{MARKER}\n', 'renderer header')
    src = sub(src, """            vnc_style = f'height: {bignum}px; width: {smallnum}px'
            if self.config.get('screen_rotate') in ['CW', 'CCW']:
                vnc_style = f'height: {smallnum}px; width: {bignum}px'
""", """            vnc_style = f'height: {bignum}px; width: {smallnum}px'
            try:
                orientation = self.config.get('viewer_orientation')
            except KeyError:
                orientation = 'auto'
            if orientation == 'landscape' or (orientation == 'auto' and self.config.get('screen_rotate') in ['CW', 'CCW']):
                vnc_style = f'height: {smallnum}px; width: {bignum}px'
""", 'renderer viewer box')
    # show each top button's site as a tooltip in the button simulator
    src = sub(src, """                        for name, key in buttons.items():
                            with tag('button', type='button', klass='device_button', onclick=f'simulate_key("{key}");'):
                                text(name)

            doc.stag('br')""", """                        for name, key in buttons.items():
                            try:
                                site = str(self.config.get(f'site_button_{name}') or '')
                            except KeyError:
                                site = ''
                            with tag('button', type='button', klass='device_button', title=site or 'no site set', onclick=f'simulate_key("{key}");'):
                                text(name)

            doc.stag('br')""", 'renderer button titles')
    # dark theme: appended to the stock style sheet unless the theme is set to Original
    src = sub(src, "from mod_common import get_version\n", "from mod_common import get_version\n" + THEME_CSS, 'renderer theme css')
    src = sub(src, """            css_content = jsf.read()
        return web.Response(text=css_content, status=200, content_type='text/css')
""", """            css_content = jsf.read()
        try:
            theme = self.config.get('ui_theme')
        except KeyError:
            theme = 'dark'
        if theme != 'original':
            css_content += CRM_THEME_CSS
        return web.Response(text=css_content, status=200, content_type='text/css')
""", 'renderer theme switch')
    # theme switch: set the theme before the page draws, switch at the top right of every page
    src = sub(src, """                with tag('link', rel='stylesheet', href='/style.css', type='text/css'):
                    pass
""", """                with tag('link', rel='stylesheet', href='/style.css', type='text/css'):
                    pass
                doc.asis(self.crm_theme_head())
""", 'renderer theme head')
    src = sub(src, """                with tag('h1', id="device_name"):
                    text('Device:')
""", """                with tag('h1', id="device_name"):
                    text('Device:')
                doc.asis(self.crm_theme_switch())
""", 'renderer theme switch row')
    # switch under the config tabs that hides/shows the Home Assistant tabs
    src = sub(src, """        configform = self.config.renderer.render_form()
""", """        configform = self.config.renderer.render_form()
        configform = self.crm_add_ha_toggle(configform)
""", 'renderer toggle call')
    src = sub(src, """    # #### Request handlers
""", HA_TOGGLE_METHOD + """
    # #### Request handlers
""", 'renderer toggle method')
    return src


# ---------------------------------------------------------------------------------------------
# mod_buttons.py
# ---------------------------------------------------------------------------------------------

BUTTON_METHODS = r'''
    # ---- carthing-rack-monitor: site buttons and browser control ----

    def cfg(self, key: str, default=None):
        """Config value, or default if this key doesn't exist (for example before the schema is patched)"""
        try:
            value = self.config.get(key)
        except KeyError:
            return default
        return default if value is None else value

    def devtools_port(self) -> int:
        try:
            from mod_chromium import Chromium  # pylint: disable=import-outside-toplevel
            return int(Chromium.crdp_port)
        except Exception:
            return 9222

    def devtools(self, path: str) -> bytes:
        """Chromium DevTools HTTP endpoint (tab list, close, activate)"""
        url = f'http://127.0.0.1:{self.devtools_port()}/json{path}'
        try:
            with urllib.request.urlopen(url, timeout=2) as resp:
                return resp.read()
        except urllib.error.HTTPError as ex:
            if ex.code != 405:
                raise
            req = urllib.request.Request(url, method='PUT')  # newer Chromium wants PUT for some calls
            with urllib.request.urlopen(req, timeout=2) as resp:
                return resp.read()

    def page_tabs(self) -> list:
        return [t for t in json.loads(self.devtools('')) if t.get('type') == 'page']

    def kiosk_tab(self, tabs: list) -> dict:
        """The tab showing the current site; the last one if none match"""
        home = self.current_home or ''
        for tab in tabs:
            if home and tab.get('url', '').startswith(home):
                return tab
        return tabs[-1]

    def cdp(self, tab: dict, method: str, params: dict):
        """Send one Chrome DevTools Protocol command over a bare websocket (standard library only)"""
        ws_url = tab.get('webSocketDebuggerUrl') or f"ws://127.0.0.1:{self.devtools_port()}/devtools/page/{tab['id']}"
        hostport, path = ws_url[len('ws://'):].split('/', 1)
        host, port = hostport.rsplit(':', 1)
        sock = socket.create_connection((host, int(port)), timeout=3)
        try:
            key = base64.b64encode(os.urandom(16)).decode()
            sock.sendall((f'GET /{path} HTTP/1.1\r\nHost: {hostport}\r\nUpgrade: websocket\r\n'
                          f'Connection: Upgrade\r\nSec-WebSocket-Key: {key}\r\nSec-WebSocket-Version: 13\r\n\r\n').encode())
            resp = b''
            while b'\r\n\r\n' not in resp:
                chunk = sock.recv(1024)
                if not chunk:
                    raise ConnectionError('DevTools closed the websocket handshake')
                resp += chunk
            status = resp.split(b'\r\n', 1)[0]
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
        """Load url in the kiosk tab (stays fullscreen), then close any other tabs"""
        try:
            tabs = self.page_tabs()
            if not tabs:
                raise RuntimeError('no browser tab found')
            kiosk = self.kiosk_tab(tabs)
            self.cdp(kiosk, 'Page.navigate', {'url': url})
            for tab in tabs:
                if tab['id'] != kiosk['id']:
                    self.devtools(f"/close/{tab['id']}")
            self.devtools(f"/activate/{kiosk['id']}")
            self.current_home = url
            self.log.info(f'Switched kiosk to {url}')
        except Exception as ex:
            self.log.warning(f'Could not switch kiosk to {url}: {ex}')

    def browser_back(self):
        """Close an extra tab if one is open, otherwise go back one page in the kiosk tab"""
        try:
            tabs = self.page_tabs()
            if not tabs:
                return
            kiosk = self.kiosk_tab(tabs)
            extra = [t for t in tabs if t['id'] != kiosk['id']]
            if extra:
                for tab in extra:
                    self.devtools(f"/close/{tab['id']}")
                self.devtools(f"/activate/{kiosk['id']}")
                return
            self.cdp(kiosk, 'Runtime.evaluate', {'expression': 'history.back()'})
        except Exception as ex:
            self.log.warning(f'Back button failed: {ex}')

    def preset_button(self, number: str):
        """Top button: its site if one is set, otherwise the Home Assistant scene"""
        site = str(self.cfg(f'site_button_{number}', '')).strip()
        scene = str(self.cfg(f'room_scene_{number}', '')).strip()
        if not site and scene.startswith(('http://', 'https://')):
            site = scene  # URL left in the HA box (carthing-rack-monitor 0.1 setups)
        if site:
            if site.startswith(('http://', 'https://')):
                self.open_site(site)
            else:
                self.log.warning(f'Button {number}: site must start with http:// or https://, got {site!r}')
        elif scene:
            self.call_scene(scene)
'''

NEW_HANDLE_BUTTON = '''    def handle_button(self, pressed_key: str):
        """Handle a button press"""
        try:
            if pressed_key in ['1', '2', '3', '4', 'm', 'ENTER', 'ESC', 'LEFT', 'RIGHT']:
                self.log.debug(f'Pressed button: {pressed_key}')

                # top buttons
                if pressed_key in ['1', '2', '3', '4', 'm']:
                    self.preset_button('5' if pressed_key == 'm' else pressed_key)

                elif pressed_key == 'ESC':
                    if self.cfg('esc_action', 'browser') == 'ha' and self.ha is not None:
                        self.call_scene(self.cfg('esc_scene', ''))
                    else:
                        self.browser_back()

                # knob: Home Assistant light, only when Home Assistant is set up
                elif self.light_buffer is not None:
                    if pressed_key == 'ENTER':
                        self.light_buffer.toggle()
                    elif pressed_key == 'LEFT':
                        self.light_lower()
                    elif pressed_key == 'RIGHT':
                        self.light_raise()
        except Exception as ex:
            self.log.exception(f'Exception while handling a button press: {ex}')
'''


def patch_mod_buttons(src: str) -> str:
    src = sub(src, '"""\nButtons monitoring, to integrate with Home Assistant\n"""\n',
              f'"""\nButtons monitoring, to integrate with Home Assistant\n"""\n{MARKER}\n', 'buttons header')
    src = sub(src, 'import time\nimport struct\nimport platform\n',
              'import time\nimport struct\nimport platform\nimport json\nimport os\nimport socket\nimport base64\n'
              'import urllib.request\nimport urllib.error\n', 'buttons imports')
    src = sub(src, """        self.light_buffer: BufferedLight = None  # pyright: ignore[reportAttributeAccessIssue]

    def start(self):""", """        self.light_buffer: BufferedLight = None  # pyright: ignore[reportAttributeAccessIssue]
        self.current_home: str = str(self.cfg('url', '') or '')

    def start(self):""", 'buttons init')
    src = sub(src, """            self.ha = HAManager(config=self.config, logger=self.log)
            self.ha.start()
            if self.ha is None:  # type: ignore
                raise ConnectionError('Failed to connect to Home Assistant')
            self.light_buffer = BufferedLight(self.log, self.ha, self.room_light)
            self.light_buffer.start()
""", """            if str(self.cfg('ha_token', '') or '').strip():
                try:
                    self.ha = HAManager(config=self.config, logger=self.log)
                    self.ha.start()
                    self.light_buffer = BufferedLight(self.log, self.ha, self.room_light)
                    self.light_buffer.start()
                except Exception as ex:
                    self.log.warning(f'Home Assistant unavailable, buttons only control the browser: {ex}')
                    self.ha = None  # pyright: ignore[reportAttributeAccessIssue]
                    self.light_buffer = None  # pyright: ignore[reportAttributeAccessIssue]
            else:
                self.log.info('No Home Assistant token set: buttons only control the browser')
""", 'buttons start')
    src = sub(src, """    def call_scene(self, scene: str):
        \"\"\"Call a scene\"\"\"
        self.log.info(f'Recalling: {scene}')
        self.ha.recall(scene)
""", """    def call_scene(self, scene: str):
        \"\"\"Call a scene\"\"\"
        if self.ha is None or not scene:
            return
        self.log.info(f'Recalling: {scene}')
        self.ha.recall(scene)
""" + BUTTON_METHODS, 'buttons call_scene')
    start = src.index('    def handle_button(self, pressed_key: str):')
    end = src.index("            self.log.exception(f'Exception while handling a button press: {ex}')\n", start)
    end += len("            self.log.exception(f'Exception while handling a button press: {ex}')\n")
    src = src[:start] + NEW_HANDLE_BUTTON + src[end:]
    return src


PATCHES = {
    'config_schema.py': patch_config_schema,
    'page_renderer.py': patch_page_renderer,
    'mod_buttons.py': patch_mod_buttons,
}


# ---------------------------------------------------------------------------------------------
# finding the original files
# ---------------------------------------------------------------------------------------------

def read(path: str):
    try:
        with open(path, encoding='utf-8') as f:
            return f.read()
    except (OSError, UnicodeDecodeError):
        return None


def git_head(folder: str, name: str):
    """Original file from the host's /repo git checkout"""
    if not os.path.abspath(folder).startswith(HOST_REPO + '/'):
        return None
    rel = os.path.relpath(os.path.join(folder, name), HOST_REPO)
    try:
        out = subprocess.run(['git', '-C', HOST_REPO, 'show', f'HEAD:{rel}'], capture_output=True, check=True)
        return out.stdout.decode('utf-8')
    except Exception:
        return None


def find_stock(folder: str, name: str):
    """Return (text, where) of an original copy matching the known hash, or (None, report)"""
    path = os.path.join(folder, name)
    want = STOCK_SHA256[name]
    seen = []
    for label, text in [('saved original', read(path + STOCK_SUFFIX)), ('current file', read(path))] + \
            [(f'backup {s}', read(path + s)) for s in OTHER_BACKUPS] + [('git HEAD', git_head(folder, name))]:
        if text is None:
            continue
        if sha256(text) == want:
            return text, label
        seen.append(label)
    return None, ', '.join(seen) or 'no copies'


def installed_version(text):
    if not text:
        return None
    for line in text.splitlines()[:6]:
        if line.startswith(MARKER_PREFIX):
            return line[len(MARKER_PREFIX):].strip()
    return None


# ---------------------------------------------------------------------------------------------
# Car Thing extras: config migration and kiosk restart
# ---------------------------------------------------------------------------------------------

def migrate_config(check: bool, renderer_was_landscape: bool):
    """Move site URLs out of the Home Assistant boxes, and keep the landscape viewer if 0.1 set it"""
    text = read(CONFIG_JSON)
    if text is None:
        return []
    try:
        cfg = json.loads(text)
    except ValueError:
        return [f'{CONFIG_JSON} is not valid JSON, left alone']
    notes = []
    for n in '12345':
        old = str(cfg.get(f'room_scene_{n}', '') or '')
        if old.startswith(('http://', 'https://')) and not cfg.get(f'site_button_{n}'):
            cfg[f'site_button_{n}'] = old
            cfg[f'room_scene_{n}'] = ''
            notes.append(f'button {n}: moved {old} to Kiosk Sites')
    try:
        brightness = int(cfg.get('screen_brightness', 128))
    except (TypeError, ValueError):
        brightness = 128
    if brightness > 255:
        cfg['screen_brightness'] = 255
        notes.append('Screen Brightness 256 (backlight off) changed to 255 (brightest)')
        if not check:
            fix_backlight_script()
    if renderer_was_landscape and 'viewer_orientation' not in cfg:
        cfg['viewer_orientation'] = 'landscape'
        notes.append('Web Viewer Orientation set to Landscape (matches the 0.1 viewer patch)')
    if notes and not check:
        backup = CONFIG_JSON + '.crm-backup'
        if not os.path.exists(backup):
            shutil.copy2(CONFIG_JSON, backup)
        tmp = CONFIG_JSON + '.crm-tmp'
        with open(tmp, 'w', encoding='utf-8') as f:
            f.write(json.dumps(cfg))
        os.replace(tmp, CONFIG_JSON)
    return notes


def fix_backlight_script():
    """The backlight service reads /etc/kiosk/config.sh: 1 is brightest, 0 is off"""
    path = os.path.join(os.path.dirname(CONFIG_JSON), 'config.sh')
    text = read(path)
    if text is not None and 'BRIGHTNESS="0"' in text:
        with open(path, 'w', encoding='utf-8') as f:
            f.write(text.replace('BRIGHTNESS="0"', 'BRIGHTNESS="1"'))
        subprocess.run(['systemctl', 'restart', 'backlight'], check=False)


def restart_kiosk(check: bool):
    if check:
        print('  would restart the kiosk service')
        return
    print('  restarting the kiosk service...')
    subprocess.run(['systemctl', 'restart', 'kiosk'], check=False)


def py_compile_ok(path: str) -> bool:
    import py_compile  # pylint: disable=import-outside-toplevel
    try:
        py_compile.compile(path, doraise=True)
        return True
    except py_compile.PyCompileError as ex:
        print(f'  compile error in {path}: {ex}')
        return False


# ---------------------------------------------------------------------------------------------

def detect_target(arg):
    if arg:
        return arg, os.path.abspath(arg) == CARTHING_DIR
    if os.path.isfile(os.path.join(CARTHING_DIR, 'mod_buttons.py')):
        return CARTHING_DIR, True
    if os.path.isfile(os.path.join(HOST_DIR, 'mod_buttons.py')):
        return HOST_DIR, False
    sys.exit('Could not find the kiosk scripts (/scripts on the Car Thing, /repo/files/data/scripts on the host). Use --target.')


def install(folder: str, on_carthing: bool, check: bool) -> int:
    print(f'carthing-rack-monitor {VERSION}: {"checking" if check else "installing"} in {folder}')
    plan = {}
    renderer_was_landscape = False
    for name, patch in PATCHES.items():
        path = os.path.join(folder, name)
        current = read(path)
        if current is None:
            print(f'  {name}: missing')
            return 1
        stock, where = find_stock(folder, name)
        if stock is None:
            print(f'  {name}: no original v2.0 copy found (looked at: {where}). Nothing changed.')
            print('  This installer only patches superbird-debian-kiosk v2.0 / v2.0.1.')
            return 1
        if name == 'page_renderer.py' and installed_version(current) is None and \
                "vnc_style = f'height: {smallnum}px; width: {bignum}px'\n            if self.config" in current:
            renderer_was_landscape = True
        try:
            new = patch(stock)
        except PatchError as ex:
            print(f'  {name}: {ex}. Nothing changed.')
            return 1
        ver = installed_version(current)
        state = 'already up to date' if current == new else (f'replacing {ver}' if ver else
                                                          ('original' if current == stock else 'modified, starting over from the original'))
        print(f'  {name}: original from {where}; {state}')
        plan[name] = (path, stock, new, current != new)

    if check:
        if on_carthing:
            for note in migrate_config(True, renderer_was_landscape):
                print(f'  config: would {note}')
        print('Check only, nothing changed.')
        return 0

    for name, (path, stock, new, changed) in plan.items():
        if not os.path.exists(path + STOCK_SUFFIX):
            with open(path + STOCK_SUFFIX, 'w', encoding='utf-8') as f:
                f.write(stock)
        if changed:
            tmp = path + '.crm-tmp'
            with open(tmp, 'w', encoding='utf-8') as f:
                f.write(new)
            shutil.copymode(path, tmp)
            if not py_compile_ok(tmp):
                os.remove(tmp)
                print('Stopped before writing that file. Run with --uninstall to put any already-patched files back.')
                return 1
            os.replace(tmp, path)
    if on_carthing:
        for note in migrate_config(False, renderer_was_landscape):
            print(f'  config: {note}')
        restart_kiosk(False)
    else:
        print('  host copy updated. Before "Update to Latest" in the Host Maintenance Center, run:')
        print(f'    sudo git -C {HOST_REPO} stash      then run this installer again afterwards')
    print('Done. Set sites on the config page, Kiosk Sites tab.')
    return 0


def uninstall(folder: str, on_carthing: bool, check: bool) -> int:
    print(f'carthing-rack-monitor {VERSION}: {"checking uninstall" if check else "uninstalling"} in {folder}')
    restored = 0
    for name in PATCHES:
        path = os.path.join(folder, name)
        stock, where = find_stock(folder, name)
        current = read(path)
        if stock is None:
            print(f'  {name}: no original copy found, left as is')
            continue
        if current == stock:
            print(f'  {name}: already original')
            continue
        print(f'  {name}: restoring original (from {where})')
        if not check:
            tmp = path + '.crm-tmp'
            with open(tmp, 'w', encoding='utf-8') as f:
                f.write(stock)
            if os.path.exists(path):
                shutil.copymode(path, tmp)
            os.replace(tmp, path)
        restored += 1
    if on_carthing and restored:
        if os.path.exists(CONFIG_JSON + '.crm-backup'):
            print(f'  your settings from before install are saved in {CONFIG_JSON}.crm-backup')
        restart_kiosk(check)
    print('Check only, nothing changed.' if check else 'Done.')
    return 0


def main():
    ap = argparse.ArgumentParser(description='carthing-rack-monitor kiosk patch installer')
    ap.add_argument('--uninstall', action='store_true', help='restore the original files')
    ap.add_argument('--check', action='store_true', help='show what would happen, change nothing')
    ap.add_argument('--target', help='kiosk scripts folder (default: detect)')
    ap.add_argument('--version', action='version', version=VERSION)
    args = ap.parse_args()
    folder, on_carthing = detect_target(args.target)
    if not args.check and os.geteuid() != 0:
        sys.exit('Run with sudo.')
    if args.uninstall:
        return uninstall(folder, on_carthing, args.check)
    return install(folder, on_carthing, args.check)


if __name__ == '__main__':
    sys.exit(main())
