"""Kiosk behaviour after patching: config page, viewer, themes, buttons (against a fake Chromium DevTools), rack features"""
import sys, types, json, socket, threading, base64, hashlib, struct, tempfile, os
SCRIPTS = sys.argv[1]
sys.path.insert(0, SCRIPTS)
# --- stubs for things only on the device
for name in ['homeassistant_api', 'urllib3', 'coloredlogs']:
    m = types.ModuleType(name); sys.modules[name] = m
sys.modules['homeassistant_api'].Client = object; sys.modules['homeassistant_api'].Domain = object
sys.modules['homeassistant_api'].errors = types.SimpleNamespace()
sys.modules['urllib3'].disable_warnings=lambda *a: None
sys.modules['urllib3'].exceptions=types.SimpleNamespace(InsecureRequestWarning=Warning)
class Log:
    def __init__(s): s.lines=[]
    def __getattr__(s, lvl):
        return lambda msg, *a, **k: s.lines.append((lvl, str(msg)))
log = Log()
import config as configmod
configmod.CONFIG_FOLDER = configmod.Path(tempfile.mkdtemp())
cfg = configmod.Config(log)
form = cfg.renderer.render_form()
for want in ['Kiosk Sites', 'Home Assistant Buttons', 'knob_press', 'Return to home page after', 'site_button_1', 'site_button_5', 'Button 5 (recessed m)', 'esc_action', 'viewer_orientation', 'Landscape']:
    assert want in form, want
# form round trip: what the page posts
from urllib.parse import urlencode
fields = dict(cfg.config); fields['site_button_2'] = 'http://example.lan:3000/'; fields['viewer_orientation']='landscape'
fields = {k: v for k, v in fields.items() if v not in ('', False)}
js = json.loads(configmod.Config.config_urlquery_to_json(urlencode(fields)))
assert js['site_button_2'] == 'http://example.lan:3000/' and js['site_button_1'] == '' and js['viewer_orientation'] == 'landscape' and js['esc_action'] == 'browser'
cfg.from_json(json.dumps(js))
import re
tabs = re.findall(r'class="tab_button"[^>]*>([^<]+)<', form)
assert tabs == ['Browser', 'Kiosk Sites', 'VNC Server', 'Screen', 'Home Assistant', 'Knob', 'Home Assistant Buttons'], tabs
assert 'Side Buttons' not in form and 'Site Buttons' not in form
print('config schema + form OK, tab order', tabs)

# --- page renderer viewer box + button titles
import page_renderer
pr = page_renderer.PageRenderer.__new__(page_renderer.PageRenderer)
pr.config = cfg; pr.log = log; pr.port = 80; pr.version='x'
pr.novncjs_file = os.path.join(SCRIPTS, 'novnc.js')
pr.render_full_page = lambda body, entrypoint='': body
html = pr.get_web_home(None).text
assert 'height: 360.0px; width: 600px' in html, 'landscape box'
assert 'title="http://example.lan:3000/"' in html and 'title="no site set"' in html
cfg.set('viewer_orientation', 'auto'); html = pr.get_web_home(None).text
assert 'height: 600px; width: 360.0px' in html, 'auto portrait'
cfg.set('screen_rotate', 'CW'); html = pr.get_web_home(None).text
assert 'height: 360.0px; width: 600px' in html, 'auto CW'
cfg.set('screen_rotate', 'None'); cfg.set('viewer_orientation', 'portrait')
assert 'height: 600px; width: 360.0px' in pr.get_web_home(None).text
cfg.set('ha_token', ''); html = pr.get_web_home(None).text
i_tabs = html.index('tab_buttons_group'); i_tog = html.index('id="crm_ha_row"'); i_content = html.index('class="config_editor_tab_content"')
assert i_tabs < i_tog < i_content, 'toggle sits between the tab row and the tab content'
assert 'id="crm_ha_toggle">' in html, 'off without token'
cfg.set('ha_token', 'abc'); assert 'id="crm_ha_toggle" checked>' in pr.get_web_home(None).text, 'on with token'
cfg.set('ha_token', '')
links = pr.render_pagelinks(); assert 'Browser DevTools' not in links and 'Home' in links, 'DevTools link hidden by default'
cfg.set('show_devtools_link', True); assert 'Browser DevTools' in pr.render_pagelinks(); cfg.set('show_devtools_link', False)
assert 'show_devtools_link' in cfg.renderer.render_form()
f2 = {k: v for k, v in cfg.config.items() if v not in ('', False)}; f2['show_devtools_link'] = 'on'
js2 = json.loads(configmod.Config.config_urlquery_to_json(urlencode(f2))); assert js2['show_devtools_link'] is True
print('page renderer OK (viewer, titles, HA toggle, DevTools link)')

# --- fake Chromium DevTools (HTTP + websocket on one port)
state = {'tabs': [{'id': 'K', 'type': 'page', 'url': 'http://home.lan/'}], 'calls': []}
srv = socket.socket(); srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1); srv.bind(('127.0.0.1', 0)); srv.listen(8)
PORT = srv.getsockname()[1]
def handle(c):
    req = b''
    while b'\r\n\r\n' not in req: req += c.recv(4096)
    line = req.split(b'\r\n')[0].decode(); method, path, _ = line.split(' ')
    if b'Upgrade: websocket' in req:
        key = [l for l in req.split(b'\r\n') if l.lower().startswith(b'sec-websocket-key')][0].split(b': ')[1]
        acc = base64.b64encode(hashlib.sha1(key + b'258EAFA5-E914-47DA-95CA-C5AB0DC85B11').digest())
        c.sendall(b'HTTP/1.1 101 Switching Protocols\r\nUpgrade: websocket\r\nConnection: Upgrade\r\nSec-WebSocket-Accept: ' + acc + b'\r\n\r\n')
        h = c.recv(2); ln = h[1] & 0x7f
        if ln == 126: ln = struct.unpack('>H', c.recv(2))[0]
        mask = c.recv(4); data = b''
        while len(data) < ln: data += c.recv(ln - len(data))
        msg = json.loads(bytes(b ^ mask[i % 4] for i, b in enumerate(data)))
        tab = path.rsplit('/', 1)[1]
        state['calls'].append(('cdp', tab, msg['method'], msg['params']))
        if msg['method'] == 'Page.navigate':
            for t in state['tabs']:
                if t['id'] == tab: t['url'] = msg['params']['url']
        out = json.dumps({'id': 1, 'result': {}}).encode()
        c.sendall(bytes([0x81, len(out)]) + out); c.close(); return
    body = b''
    if path == '/json':
        body = json.dumps([dict(t, webSocketDebuggerUrl=f'ws://127.0.0.1:{PORT}/devtools/page/{t["id"]}') for t in state['tabs']]).encode()
    elif path.startswith('/json/close/'):
        tid = path.rsplit('/', 1)[1]; state['tabs'] = [t for t in state['tabs'] if t['id'] != tid]; state['calls'].append(('close', tid)); body = b'Target is closing'
    elif path.startswith('/json/activate/'):
        state['calls'].append(('activate', path.rsplit('/', 1)[1])); body = b'Target activated'
    c.sendall(b'HTTP/1.1 200 OK\r\nContent-Length: %d\r\n\r\n' % len(body) + body); c.close()
def serve():
    while True:
        c, _ = srv.accept(); threading.Thread(target=handle, args=(c,), daemon=True).start()
threading.Thread(target=serve, daemon=True).start()
mc = types.ModuleType('mod_chromium'); mc.Chromium = type('Chromium', (), {'crdp_port': PORT}); sys.modules['mod_chromium'] = mc

import mod_buttons
cfg.set('url', 'http://home.lan/'); cfg.set('ha_token', '')
b = mod_buttons.Buttons(cfg, log)
assert b.current_home == 'http://home.lan/'
# start(): no HA token -> skip HA, listener start stubbed
mod_buttons.ButtonListener = lambda **k: types.SimpleNamespace(start=lambda: None, stop=lambda: None, cleanup=lambda: None)
b.start(); assert b.ha is None and b.light_buffer is None
cfg.set('site_button_1', 'http://one.lan/'); cfg.set('site_button_2', '')
cfg.set('room_scene_2', 'http://legacy.lan/'); cfg.set('room_scene_3', 'scene.office_blue'); cfg.set('site_button_4', 'one.lan')
state['calls'].clear()
b.handle_button('1')
assert ('cdp', 'K', 'Page.navigate', {'url': 'http://one.lan/'}) in state['calls'] and b.current_home == 'http://one.lan/'
b.handle_button('2'); assert b.current_home == 'http://legacy.lan/', 'legacy URL in HA box'
b.handle_button('3')  # HA scene but no HA -> nothing, no crash
b.handle_button('4'); assert any('must start with http' in m for _, m in log.lines)
# a link opened a new tab -> back closes it and re-activates the kiosk tab
state['tabs'].insert(0, {'id': 'X', 'type': 'page', 'url': 'http://other.site/'}); state['calls'].clear()
b.handle_button('ESC')
assert ('close', 'X') in state['calls'] and ('activate', 'K') in state['calls'] and len(state['tabs']) == 1
# only the kiosk tab -> history.back via CDP
state['calls'].clear(); b.handle_button('ESC')
assert state['calls'] == [('cdp', 'K', 'Runtime.evaluate', {'expression': 'history.back()'})], state['calls']
# site button with an extra tab open: navigates kiosk tab, closes the extra
state['tabs'].insert(0, {'id': 'Y', 'type': 'page', 'url': 'http://popup/'}); state['calls'].clear()
b.handle_button('1'); assert ('close', 'Y') in state['calls'] and state['tabs'][0]['id'] == 'K'
# knob does nothing without HA, no exceptions
for k in ['LEFT', 'RIGHT', 'ENTER']: b.handle_button(k)
assert not [m for l, m in log.lines if l == 'exception'], [m for l, m in log.lines if l == 'exception']
# DevTools down -> warning, no crash
mc.Chromium.crdp_port = 1; b.handle_button('1'); b.handle_button('ESC')
assert any('Could not switch kiosk' in m for _, m in log.lines) and any('Back button failed' in m for _, m in log.lines)
print('mod_buttons OK (site buttons, legacy URLs, back/close tab, history.back, no HA, DevTools down)')

# ---------------- v1.4 rack features ----------------
mc.Chromium.crdp_port = PORT
state['tabs'] = [{'id': 'K', 'type': 'page', 'url': 'http://one.lan/'}]
b.kiosk_id = None; b.current_home = 'http://one.lan/'
cfg.set('site_button_1', 'http://one.lan/'); cfg.set('site_button_2', 'http://two.lan/'); cfg.set('site_button_3', '')
cfg.set('site_button_4', ''); cfg.set('site_button_5', 'http://five.lan/'); cfg.set('room_scene_2', '')
# knob does nothing unless set to cycle
state['calls'].clear(); b.crm_last_knob = 0; b.handle_button('RIGHT'); assert not state['calls']
cfg.set('knob_action', 'cycle'); b.crm_knob_settle = 0.05
import time as _tk
def spin(*steps):
    for st in steps: b.handle_button('RIGHT' if st > 0 else 'LEFT')
    _tk.sleep(0.25)
state['calls'].clear(); spin(1); assert b.current_home == 'http://two.lan/', b.current_home
spin(1); assert b.current_home == 'http://five.lan/'
spin(1); assert b.current_home == 'http://one.lan/', 'wraps around'
spin(-1); assert b.current_home == 'http://five.lan/'
# fast spin: 7 clicks right = one page load, landing 7 sites on (7 % 3 = 1 -> one.lan)
state['calls'].clear(); spin(1, 1, 1, 1, 1, 1, 1)
navs = [c for c in state['calls'] if c[0] == 'cdp' and c[2] == 'Page.navigate']
assert len(navs) == 1 and b.current_home == 'http://one.lan/', (navs, b.current_home)
# back and forth that cancels out: no page load at all
state['calls'].clear(); spin(1, -1, 1, -1); assert not [c for c in state['calls'] if c[0] == 'cdp'], 'net zero spin does nothing'
# the button handler never waits on a page load during a spin
t0 = _tk.monotonic()
for _ in range(20): b.handle_button('RIGHT')
assert _tk.monotonic() - t0 < 0.5, 'knob clicks are handled instantly'
_tk.sleep(0.25); b.open_site('http://five.lan/')
assert b.kiosk_id == 'K'
# kiosk tab tracked by id even when a newer tab shows the same site
state['tabs'].insert(0, {'id': 'N', 'type': 'page', 'url': 'http://five.lan/sub'}); state['calls'].clear()
b.handle_button('ESC'); assert ('close', 'N') in state['calls'] and [t['id'] for t in state['tabs']] == ['K'], state['calls']
print('knob cycling + kiosk tab tracking OK')

# home return
import time as _t
cfg.set('home_return_minutes', 0); b.crm_tick(1000.0)  # off: nothing
cfg.set('home_return_minutes', 2)
b.crm_last_state = None; b.crm_tick(1000.0)            # first look: counts as activity
state['calls'].clear(); b.crm_tick(1000.0 + 119); assert not state['calls'], 'not yet'
b.crm_tick(1000.0 + 121); assert b.current_home == 'http://home.lan/', 'returned to the Browser URL after 2 min'
# at home: never reloads
state['calls'].clear()
for k in range(1, 6): b.crm_tick(2000.0 + 200 * k)
assert not [c for c in state['calls'] if c[0] == 'cdp'], 'no reload at home'
# page change (touch) resets the timer
b.open_site('http://two.lan/'); b.crm_tick(5000.0); state['tabs'][0]['url'] = 'http://two.lan/page2'
b.crm_tick(5100.0); b.crm_tick(5100.0 + 100); assert b.current_home == 'http://two.lan/', 'timer restarted by page change'
b.crm_tick(5100.0 + 121); assert b.current_home == 'http://home.lan/'
cfg.set('home_return_minutes', 0)
print('home return OK')

# knob press: home page (Browser URL) by default, nothing when set to Nothing
b.open_site('http://two.lan/'); b.handle_button('ENTER'); assert b.current_home == 'http://home.lan/', 'knob press goes home'
b.open_site('http://two.lan/'); cfg.set('knob_press', 'none'); b.handle_button('ENTER'); assert b.current_home == 'http://two.lan/'
cfg.set('knob_press', 'home')
print('knob press home OK')

# night schedule
calls = []
mod_buttons.subprocess.run = lambda *a, **k: calls.append(a[0])
tmpd = tempfile.mkdtemp(); cfg.config_script_file = configmod.Path(tmpd, 'config.sh')
open(cfg.config_script_file, 'w').write('BRIGHTNESS="128"\n')
BASE = int(_t.time()); lt = _t.localtime(BASE); now_min = lt.tm_hour * 60 + lt.tm_min
hhmm = lambda m: f'{(m // 60) % 24:02d}:{m % 60:02d}'
cfg.set('screen_brightness', 200); cfg.set('night_brightness', 30)
b.crm_night = None; b.crm_wake_until = 0
cfg.set('night_mode', 'none'); b.crm_tick(BASE); assert calls == [], 'off: never touches the backlight'
cfg.set('night_mode', 'dim'); cfg.set('night_start', hhmm(now_min - 30)); cfg.set('night_end', hhmm(now_min + 30))
b.crm_tick(BASE); assert open(cfg.config_script_file).read() == 'BRIGHTNESS="226"\n' and calls == [['systemctl', 'restart', 'backlight']]
b.crm_tick(BASE + 5); assert len(calls) == 1, 'no repeat restarts'
# config page rewrites brightness at night -> put night level back
open(cfg.config_script_file, 'w').write('BRIGHTNESS="56"\n'); b.crm_tick(BASE + 10); assert 'BRIGHTNESS="226"' in open(cfg.config_script_file).read()
# button press wakes for 2 minutes
b.handle_button('3'); assert open(cfg.config_script_file).read() == 'BRIGHTNESS="56"\n', 'woke to day brightness'
b.crm_tick(_t.time() + 60); assert open(cfg.config_script_file).read() == 'BRIGHTNESS="56"\n'
b.crm_tick(_t.time() + 130); assert open(cfg.config_script_file).read() == 'BRIGHTNESS="226"\n', 'back to dim after wake'
cfg.set('night_mode', 'dark'); b.crm_tick(_t.time() + 140); assert open(cfg.config_script_file).read() == 'BRIGHTNESS="0"\n'
cfg.set('night_mode', 'none'); b.crm_tick(_t.time() + 150); assert open(cfg.config_script_file).read() == 'BRIGHTNESS="56"\n', 'restored when turned off'
# window across midnight + bad times
assert b.parse_hhmm('22:00') == 1320 and b.parse_hhmm('7:05') == 425 and b.parse_hhmm('25:00') == -1 and b.parse_hhmm('abc') == -1
cfg.set('night_mode', 'dim'); cfg.set('night_start', 'bad'); assert b.is_night(BASE) is False
assert b.backlight_value(255) == 1 and b.backlight_value(0) == 0 and b.backlight_value(256) == 1 and b.backlight_value(5) == 251
print('night schedule OK')

# timer thread starts and stops with the service
b.stop(); b.start(); assert b.crm_stop is not None; b.stop(); assert b.crm_stop is None
print('timer thread start/stop OK')

# restart during the night, then it's day: the dim level must not stay on
open(cfg.config_script_file, 'w').write('BRIGHTNESS="226"\n')
cfg.set('night_mode', 'dim'); cfg.set('night_start', hhmm(now_min + 60)); cfg.set('night_end', hhmm(now_min + 120))
b2 = mod_buttons.Buttons(cfg, log); b2.crm_tick(BASE)
assert open(cfg.config_script_file).read() == 'BRIGHTNESS="56"\n', 'day level restored after restart'
cfg.set('night_mode', 'none')
print('restart during night OK')
