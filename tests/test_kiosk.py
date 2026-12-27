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
for want in ['Kiosk Sites', 'Home Assistant Buttons', 'button5_action', 'Button 5 (far right)', 'wheel_site_4', 'Site wheel', 'Return to home page after', 'site_button_1', 'site_button_5', 'esc_action', 'viewer_orientation', 'Landscape']:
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
import time as _time_mod
state = {'tabs': [{'id': 'K', 'type': 'page', 'url': 'http://home.lan/'}], 'calls': [], 'painted': []}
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
        if msg['method'] == 'Runtime.evaluate' and msg['params'].get('awaitPromise'):
            _time_mod.sleep(state.get('paint_delay', 0))   # a slow screen: the frame takes a while to paint
            state['painted'].append(msg['params']['expression'])
        out = json.dumps({'id': 1, 'result': {'result': {'type': 'string', 'value': 'shown'}}}).encode()
        c.sendall(bytes([0x81, 0x7e]) + struct.pack('>H', len(out)) + out if len(out) > 125 else bytes([0x81, len(out)]) + out); c.close(); return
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
RealListener = mod_buttons.ButtonListener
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
cfg.set('knob_action', 'none'); b.wheel_close(); _tk0 = __import__('time'); _tk0.sleep(0.3)
state['calls'].clear(); b.handle_button('RIGHT'); b.handle_button('ENTER'); _tk0.sleep(0.3); assert not state['calls'] and not b.crm_wheel_open, 'knob set to Nothing does nothing'
import time as _tk
def settle(): _tk.sleep(0.3)
def evals(): return [c[3]['expression'] for c in state['calls'] if c[0] == 'cdp' and c[2] == 'Runtime.evaluate']
def navs(): return [c[3]['url'] for c in state['calls'] if c[0] == 'cdp' and c[2] == 'Page.navigate']
cfg.set('knob_action', 'wheel'); cfg.set('site_button_3', ''); cfg.set('site_button_4', '')
cfg.set('wheel_site_1', 'http://w1.lan/'); cfg.set('wheel_site_2', 'http://one.lan/')  # duplicate is skipped
assert b.wheel_urls() == ['http://one.lan/', 'http://two.lan/', 'http://w1.lan/'], b.wheel_urls()
b.open_site('http://one.lan/'); settle(); state['calls'].clear()
b.handle_button('RIGHT'); settle()                       # first turn opens the wheel on the current site
assert b.crm_wheel_open and b.crm_wheel_index == 0 and not navs() and evals() and '"sel": 0' in evals()[-1]
for k in ['RIGHT', 'RIGHT', 'RIGHT', 'LEFT']: b.handle_button(k)
settle(); assert b.crm_wheel_index == 2 and '"sel": 2' in evals()[-1] and not navs(), 'turning only moves the highlight'
b.handle_button('ENTER'); settle()
assert navs() == ['http://w1.lan/'] and not b.crm_wheel_open and b.current_home == 'http://w1.lan/' and '(null)' in evals()[-1]
# back cancels
state['calls'].clear(); b.handle_button('RIGHT'); b.handle_button('RIGHT'); b.handle_button('ESC'); settle()
assert not b.crm_wheel_open and not navs() and b.current_home == 'http://w1.lan/' and '(null)' in evals()[-1]
# knob press with the wheel closed opens it; pressing again on the current site loads nothing
state['calls'].clear(); b.handle_button('ENTER'); settle(); assert b.crm_wheel_open and b.crm_wheel_index == 2
b.handle_button('ENTER'); settle(); assert not b.crm_wheel_open and not navs()
# closes by itself after a quiet spell
b.WHEEL_TIMEOUT = 0.2; b.handle_button('RIGHT'); _tk.sleep(0.5); assert not b.crm_wheel_open, 'wheel timed out'
b.WHEEL_TIMEOUT = 5.0
# a top button closes the wheel and does its own job
state['calls'].clear(); b.handle_button('RIGHT'); b.handle_button('2'); settle()
assert not b.crm_wheel_open and navs() == ['http://two.lan/']
# a fast spin never waits on the browser and loads nothing
state['calls'].clear(); t0 = _tk.monotonic()
for _ in range(25): b.handle_button('RIGHT')
assert _tk.monotonic() - t0 < 0.5 and not navs(); b.handle_button('ESC'); settle()
# at most 8 sites
for n in '1234': cfg.set(f'wheel_site_{n}', f'http://extra{n}.lan/')
cfg.set('site_button_3', 'http://three.lan/'); cfg.set('site_button_4', 'http://four.lan/')
assert len(b.wheel_urls()) == 8 and b.wheel_urls()[-1] == 'http://extra4.lan/'
cfg.set('wheel_site_1', 'http://w1.lan/')
for n in '234': cfg.set(f'wheel_site_{n}', '')
cfg.set('site_button_3', ''); cfg.set('site_button_4', '')
# page titles and icons become the wheel labels; odd titles stay text
b.learn_site({'url': 'http://w1.lan/status/rack', 'title': 'W <b>One</b>', 'faviconUrl': 'http://w1.lan/f.ico'})
b.learn_site({'url': 'http://two.lan/', 'title': 'http://two.lan/', 'faviconUrl': 'javascript:alert(1)'})
assert b.wheel_entry('http://w1.lan/') == {'name': 'W <b>One</b>', 'icon': 'http://w1.lan/f.ico'}
assert b.wheel_entry('http://two.lan/') == {'name': 'two.lan', 'icon': ''}, b.wheel_entry('http://two.lan/')
assert json.load(open(b.site_info_path()))['http://w1.lan/']['title'] == 'W <b>One</b>'
b2w = mod_buttons.Buttons(cfg, log); assert b2w.wheel_entry('http://w1.lan/')['name'] == 'W <b>One</b>', 'names survive a restart'
# slow screen: a fast spin must not queue frames that keep playing after the knob stops
import re as _re
state['paint_delay'] = 0.15; state['painted'].clear(); b.handle_button('ESC'); settle(); state['painted'].clear()
t0 = _tk.monotonic()
for _ in range(30):
    b.handle_button('RIGHT'); _tk.sleep(0.01)
spin_time = _tk.monotonic() - t0
_tk.sleep(0.6)                                   # knob stopped: at most the frame in progress + the final one
painted_at_stop = len(state['painted'])
_tk.sleep(0.6); assert len(state['painted']) == painted_at_stop, 'nothing keeps drawing after the knob stops'
assert painted_at_stop <= spin_time / 0.15 + 3, (painted_at_stop, spin_time)
last_sel = int(_re.search(r'"sel": (\d+)', state['painted'][-1]).group(1))
assert last_sel == b.crm_wheel_index, ('the last frame drawn shows where the knob actually stopped', last_sel, b.crm_wheel_index)
state['paint_delay'] = 0; b.handle_button('ESC'); settle()
print('knob site wheel OK (incl. slow screen: frames never pile up)')
b.open_site('http://five.lan/'); settle()
assert b.kiosk_id == 'K'
# kiosk tab tracked by id even when a newer tab shows the same site
state['tabs'].insert(0, {'id': 'N', 'type': 'page', 'url': 'http://five.lan/sub'}); state['calls'].clear()
b.handle_button('ESC'); assert ('close', 'N') in state['calls'] and [t['id'] for t in state['tabs']] == ['K'], state['calls']
print('kiosk tab tracking OK')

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

# Button 5: Home by default, or its own site
b.open_site('http://two.lan/'); b.handle_button('m'); assert b.current_home == 'http://home.lan/', 'button 5 goes home'
cfg.set('button5_action', 'site'); cfg.set('site_button_5', 'http://five.lan/'); b.handle_button('m'); assert b.current_home == 'http://five.lan/'
cfg.set('button5_action', 'home')
print('button 5 home OK')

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

# button listener: only real presses and knob clicks are queued, and they're handled without the stock 0.1 s pause
import struct as _st
EF = mod_buttons.EVENT_FORMAT
evfile = os.path.join(tempfile.mkdtemp(), 'event0')
with open(evfile, 'wb') as f:
    for code in [2, 3, 50, 28, 1]:   # 1, 2, m, ENTER, ESC: press, release, sync
        f.write(_st.pack(EF, 0, 0, 1, code, 1) + _st.pack(EF, 0, 0, 1, code, 0) + _st.pack(EF, 0, 0, 0, 0, 0))
    for v in [1, 1, 4294967295]:     # knob right, right, left (each followed by a sync)
        f.write(_st.pack(EF, 0, 0, 2, 6, v) + _st.pack(EF, 0, 0, 0, 0, 0))
got = []
lst = RealListener(logger=log, watchers={evfile: got.append})
lst.grab = True          # a plain file can't be claimed: logged, retried, and reading carries on
lst.listen(evfile)
queued = []
while not lst.event_q.empty(): queued.append(lst.event_q.get().event)
assert queued == ['1', '2', 'm', 'ENTER', 'ESC', 'RIGHT', 'RIGHT', 'LEFT'], queued
assert any('Could not claim' in m for _, m in log.lines)
for k in queued * 3: lst.event_q.put(mod_buttons.DeviceEvent(evfile, k))
th = threading.Thread(target=lst.handle_events, daemon=True); t0 = _t.time(); th.start()
while len(got) < 24 and _t.time() - t0 < 5: _t.sleep(0.01)
lst.stopper.set(); th.join(1)
assert len(got) == 24 and _t.time() - t0 < 1.0, ('24 events handled without 0.1 s pauses', len(got), _t.time() - t0)
# Buttons tells the listener whether to claim the devices
cfg.set('buttons_to_page', False); b.stop(); b.start(); assert b.listener.grab is True
cfg.set('buttons_to_page', True); b.stop(); b.start(); assert b.listener.grab is False; b.stop()
# a stopped listener lets go of the device within a moment, without waiting for another press
fifo = os.path.join(tempfile.mkdtemp(), 'event1'); os.mkfifo(fifo)
keep_open = os.open(fifo, os.O_RDWR)  # a writer that never writes, like an idle button
idle = RealListener(logger=log, watchers={fifo: got.append})
lt = threading.Thread(target=idle.listen, args=[fifo], daemon=True); lt.start(); _t.sleep(0.3)
t0 = _t.time(); idle.stopper.set(); lt.join(2)
assert not lt.is_alive() and _t.time() - t0 < 1.0, 'stopped listener exits without another button press'
os.close(keep_open)
print('button listener OK (no key releases/syncs queued, no per-event pause, claim retried, quick stop)')


# restart during the night, then it's day: the dim level must not stay on
open(cfg.config_script_file, 'w').write('BRIGHTNESS="226"\n')
cfg.set('night_mode', 'dim'); cfg.set('night_start', hhmm(now_min + 60)); cfg.set('night_end', hhmm(now_min + 120))
b2 = mod_buttons.Buttons(cfg, log); b2.crm_tick(BASE)
assert open(cfg.config_script_file).read() == 'BRIGHTNESS="56"\n', 'day level restored after restart'
cfg.set('night_mode', 'none')
print('restart during night OK')
