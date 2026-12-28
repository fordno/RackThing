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
import html as _html
tabs = [_html.unescape(t) for t in re.findall(r'class="tab_button"[^>]*>([^<]+)<', form)]
assert tabs == ['Home & Browser', 'Kiosk Sites', 'Status Board', 'VNC Server', 'Screen', 'Home Assistant', 'Knob', 'Home Assistant Buttons'], tabs
for want in ['status_check_1', 'status_check_12', 'status_interval', 'alert_banner', 'alert_after', 'alert_wake_night', 'health_warnings']:
    assert want in form, want
assert 'Side Buttons' not in form and 'Site Buttons' not in form
print('config schema + form OK, tab order', tabs)

# --- the RackThing config page (drawn from the schema)
import page_renderer
from html.parser import HTMLParser
from config_schema import CONFIG_SCHEMA
pr = page_renderer.PageRenderer.__new__(page_renderer.PageRenderer)
pr.config = cfg; pr.log = log; pr.port = 80; pr.version='x'
pr.novncjs_file = os.path.join(SCRIPTS, 'novnc.js')
full_page = page_renderer.PageRenderer.render_full_page
pr.render_full_page = lambda body, entrypoint='': body
SCHEMA_NAMES = [p['name'] for c in CONFIG_SCHEMA for p in c['parameters']]

class FormPost(HTMLParser):
    """What a browser sends for the untouched form: the same rules as a real submit"""
    def __init__(s):
        super().__init__(); s.fields = []; s.names = set(); s.select = None; s.first = None; s.chosen = None; s.in_form = False
    def handle_starttag(s, tag, attrs):
        a = dict(attrs)
        if tag == 'form' and a.get('id') == 'crm_form': s.in_form = True
        if not s.in_form: return
        if tag == 'input' and a.get('name'):
            s.names.add(a['name']); t = a.get('type', 'text')
            if t in ('checkbox', 'radio'):
                if 'checked' in a: s.fields.append((a['name'], a.get('value', 'on')))
            else: s.fields.append((a['name'], a.get('value', '')))
        if tag == 'select': s.select = a['name']; s.names.add(a['name']); s.first = s.chosen = None
        if tag == 'option' and s.select:
            if s.first is None: s.first = a['value']
            if 'selected' in a: s.chosen = a['value']
    def handle_endtag(s, tag):
        if tag == 'select' and s.select:
            s.fields.append((s.select, s.chosen if s.chosen is not None else s.first)); s.select = None
        if tag == 'form': s.in_form = False

def post_untouched():
    fp = FormPost(); fp.feed(pr.get_web_home(None).text)
    return fp, json.loads(configmod.Config.config_urlquery_to_json(urlencode(fp.fields)))

fp, saved = post_untouched()
assert fp.names == set(SCHEMA_NAMES), ('every setting is a field on the page', set(SCHEMA_NAMES) ^ fp.names)
assert saved == cfg.config, [k for k in saved if saved[k] != cfg.config[k]]
# odd values survive an untouched save too: checks without spaces, a theme from an older version
cfg.set('status_check_3', 'nas=nas.lan'); cfg.set('status_check_4', 'just-a-host'); cfg.set('night_start', '7:30')
fp, saved = post_untouched()
assert saved['status_check_3'] == 'nas=nas.lan' and saved['status_check_4'] == 'just-a-host' and saved['night_start'] == '7:30'
cfg.set('ui_theme', 'original'); fp, saved = post_untouched(); assert saved['ui_theme'] == 'dark', 'old Original theme saves as Dark'
cfg.set('ui_theme', 'dark'); cfg.set('status_check_3', ''); cfg.set('status_check_4', ''); cfg.set('night_start', '22:00')
html = pr.get_web_home(None).text
assert 'value="original"' not in html and 'value="light"' in html
# the Car Thing drawing (landscape) or a plain portrait screen
assert 'class="device"' in html and 'id="vnc_client_screen"' in html, 'landscape drawing'
assert 'title="http://example.lan:3000/"' in html and 'title="No site set"' in html, 'button titles'
assert "simulate_key('m')" in html and "simulate_key('ESC')" in html and "simulate_key('ENTER')" in html
cfg.set('viewer_orientation', 'auto'); html = pr.get_web_home(None).text
assert 'class="pscreen"' in html and 'class="device"' not in html, 'auto portrait'
cfg.set('screen_rotate', 'CW'); assert 'class="device"' in pr.get_web_home(None).text, 'auto CW'
cfg.set('screen_rotate', 'None'); cfg.set('viewer_orientation', 'portrait'); assert 'class="pscreen"' in pr.get_web_home(None).text
cfg.set('viewer_orientation', 'landscape')
# one Home Assistant tab, marked off until a token is set
cfg.set('ha_token', ''); html = pr.get_web_home(None).text
tab_names = [_html.unescape(re.sub('<[^>]+>', '', t)) for t in re.findall(r'role="tab"[^>]*>(.*?)</button>', html)]
assert tab_names == ['Home & Browser', 'Kiosk Sites', 'Status Board', 'Screen', 'VNC', 'Home Assistantoff'], tab_names
cfg.set('ha_token', 'abc'); assert '<span class="off">off</span>' not in pr.get_web_home(None).text; cfg.set('ha_token', '')
# values are escaped, dimmed settings are marked, sliders read in their units
cfg.set('site_button_4', 'http://x.lan/"><script>alert(1)</script>'); html = pr.get_web_home(None).text
assert '<script>alert(1)' not in html and '&quot;&gt;&lt;script&gt;' in html; cfg.set('site_button_4', '')
assert 'data-dep="home_page=url"' in html and 'data-dep="night_mode!=none"' in html and 'data-dep="knob_action=wheel"' in html
cfg.set('screen_brightness', 128); assert '>50%</output>' in pr.get_web_home(None).text
assert page_renderer.PageRenderer.crm_fmt('pct', '', 0) == 'Off' and page_renderer.PageRenderer.crm_fmt('x', '', 1) == '1.0\u00d7'
assert page_renderer.PageRenderer.crm_fmt('unit', 'MB', 64) == '64 MB'
# the page frame, style sheet, menu and logs
frame = full_page(pr, '<p>x</p>', 'config_entrypoint();')
assert frame.startswith('<!DOCTYPE html>') and 'data-crm-theme' in frame and 'id="crm_theme_btn"' in frame and 'id="version_label"' in frame
assert 'id="device_name"' in frame and 'id="page_overlay"' in frame and '/script.js' in frame and 'config_entrypoint();' in frame
assert page_renderer.CRM_JS in frame and 'RackThing ' + page_renderer.RACKTHING_VERSION in frame
css = pr.get_web_css(None).text; assert 'html[data-crm-theme="light"]' in css and '.savebar' in css
# the wordmark's font travels with the page (Inter ExtraBold, only its letters), with its license note
import base64 as _b64
font_b64 = re.search(r'url\(data:font/woff2;base64,([A-Za-z0-9+/=]+)\)', css).group(1)
assert _b64.b64decode(font_b64)[:4] == b'wOF2' and len(font_b64) < 4000, 'a small WOFF2'
assert 'SIL Open Font License' in css and '"RackThing Wordmark"' in css and 'font-weight: 800' in css
links = pr.render_pagelinks(); assert 'Browser DevTools' not in links and 'service=Kiosk' in links, 'DevTools link hidden by default'
cfg.set('show_devtools_link', True); assert 'Browser DevTools' in pr.render_pagelinks(); cfg.set('show_devtools_link', False)
pr.get_content_log = lambda svc: 'ERROR <b>bold</b> & more\n'
class Req: rel_url = types.SimpleNamespace(query={'service': 'Kiosk'})
logs = pr.get_web_logs(Req()).text
assert '&lt;b&gt;bold&lt;/b&gt;' in logs and '<b>bold</b>' not in logs and 'id="log_content"' in logs, 'log lines are escaped'
f2 = {k: v for k, v in cfg.config.items() if v not in ('', False)}; f2['show_devtools_link'] = 'on'
js2 = json.loads(configmod.Config.config_urlquery_to_json(urlencode(f2))); assert js2['show_devtools_link'] is True
# the page script: save bar, check rows, results, tab memory
for want in ["'/status.json'", "'#crm_save'", "'Reload Page'", "' is skipped: '", "'#install'",
             'reportValidity', 'beforeunload', "'crm_tab'", 'stepUp']:
    assert want in page_renderer.CRM_JS, want
assert 'innerHTML' not in page_renderer.CRM_JS, 'names and URLs are set as text, never as HTML'
print('config page OK (every setting posts back unchanged, device, tabs, escaping, frame, logs)')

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
cfg.set('home_page', 'url')  # the tests below were written for the Browser URL as home; the status board default is tested at the end
cfg.set('update_check', False)  # no calls to GitHub from the tests; tested against a local server at the end
cfg.set('health_warnings', False)  # the 5 s page probe would add calls to the counts below; tested on its own at the end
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

# ---------------- v1.12: status board, alert banner, display health ----------------
import subprocess as _sp, http.server
Bt = mod_buttons.Buttons
# check parsing: type from the target
pc = Bt.parse_check
assert pc('') is None and pc('   ') is None and pc('Name =') is None
assert pc('mini-01 = 10.0.0.21') == {'name': 'mini-01', 'kind': 'ping', 'target': '10.0.0.21', 'host': '10.0.0.21', 'port': 0}
assert pc('Grafana = http://grafana.lan:3000/d/x')['kind'] == 'http'
assert pc('k3s API = 10.0.0.21:6443')['kind'] == 'port' and pc('k3s API = 10.0.0.21:6443')['port'] == 6443
assert pc('nas.lan') == {'name': 'nas.lan', 'kind': 'ping', 'target': 'nas.lan', 'host': 'nas.lan', 'port': 0}, 'no name: target is the name'
assert pc('v6 = fe80::1')['kind'] == 'ping' and pc('v6 = [fe80::1]:22')['port'] == 22
assert pc('bad = host:99999') is None and pc('bad = host:abc') is None
assert pc('evil = -f') is None and pc('evil = a;rm -rf /') is None and pc('evil = $(reboot)') is None, 'nothing odd reaches ping'
assert len(pc('x' * 80 + ' = h')['name']) == 40
print('status board: check parsing OK')

# running checks: HTTP (up, auth-protected, server error), port (open, closed), ping (stubbed)
class H(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        code = {'/ok': 200, '/auth': 401, '/bad': 503}.get(self.path, 404)
        self.send_response(code); self.end_headers(); self.wfile.write(b'x')
    def log_message(self, *a): pass
hs = http.server.ThreadingHTTPServer(('127.0.0.1', 0), H); HP = hs.server_address[1]
threading.Thread(target=hs.serve_forever, daemon=True).start()
lsock = socket.socket(); lsock.bind(('127.0.0.1', 0)); lsock.listen(4); OPEN = lsock.getsockname()[1]
tmp = socket.socket(); tmp.bind(('127.0.0.1', 0)); CLOSED = tmp.getsockname()[1]; tmp.close()
rc = b.run_check
up, d = rc(pc(f'web = http://127.0.0.1:{HP}/ok')); assert up and d.startswith('HTTP \u00b7 ') and d.endswith(' ms'), d
assert rc(pc(f'web = http://127.0.0.1:{HP}/auth'))[0] is True, 'login page still means up'
assert rc(pc(f'web = http://127.0.0.1:{HP}/bad')) == (False, 'HTTP 503')
assert rc(pc(f'web = http://127.0.0.1:{CLOSED}/')) == (False, 'no response')
assert rc(pc(f'svc = 127.0.0.1:{OPEN}')) == (True, f'port {OPEN} \u00b7 open')
assert rc(pc(f'svc = 127.0.0.1:{CLOSED}')) == (False, f'port {CLOSED} closed')
pings = []
def fake_ping(cmd, **k):
    pings.append(cmd)
    ok = cmd[-1] == 'up.lan'
    return _sp.CompletedProcess(cmd, 0 if ok else 1, stdout='64 bytes from x: icmp_seq=1 ttl=64 time=2.43 ms\n' if ok else '')
mod_buttons.subprocess.run = fake_ping
assert rc(pc('a = up.lan')) == (True, 'ping \u00b7 2 ms') and pings[-1] == ['ping', '-c', '1', '-W', '2', 'up.lan']
assert rc(pc('a = down.lan')) == (False, 'no reply')
def no_ping(cmd, **k): raise FileNotFoundError('ping')
mod_buttons.subprocess.run = no_ping; assert rc(pc('a = up.lan')) == (False, 'ping not installed')
mod_buttons.subprocess.run = fake_ping
print('status board: running checks OK (HTTP up/401/503/refused, port open/closed, ping, no ping)')

# a round of checks, the snapshot (failures first, config order otherwise), and the log
for n in range(1, 13): cfg.set(f'status_check_{n}', '')
cfg.set('status_check_1', 'mini-01 = up.lan'); cfg.set('status_check_2', 'NAS = down.lan'); cfg.set('status_check_3', f'Grafana = http://127.0.0.1:{HP}/ok')
cfg.set('status_check_5', 'junk = a;b')  # unusable: skipped
snap = b.status_snapshot(); assert [c['state'] for c in snap['checks']] == ['pending'] * 3 and snap['total'] == 3
log.lines.clear()
b.status_round(b.status_checks())
snap = b.status_snapshot()
assert [c['name'] for c in snap['checks']] == ['NAS', 'mini-01', 'Grafana'], 'down first'
assert snap['up'] == 2 and snap['checks'][0]['state'] == 'down' and snap['checks'][0]['detail'] == 'no reply'
assert ('warning', 'Status board: NAS is down (no reply)') in log.lines
assert json.dumps(snap), 'JSON-safe'
print('status board: rounds and snapshot OK')

# alert banner: after 2 failures in a row, drawn over the kiosk page each tick, back dismisses it
cfg.set('alert_banner', True); cfg.set('alert_after', 2); cfg.set('alert_wake_night', True)
cfg.set('night_mode', 'none'); cfg.set('home_return_minutes', 0)
state['tabs'] = [{'id': 'K', 'type': 'page', 'url': 'http://home.lan/'}]; b.kiosk_id = 'K'
def banners(): return [e for e in evals() if 'MONITOR' in e or '__crm_alert' in e]
state['calls'].clear(); b.crm_tick()
assert b.alerting() == [] and banners() == [], 'one failure: no banner yet'
b.status_round(b.status_checks()); assert [e['name'] for e in b.alerting()] == ['NAS']
state['calls'].clear(); b.crm_tick()
drawn = banners(); assert len(drawn) == 1 and '"NAS is down"' in drawn[0] and 'press back to dismiss' in drawn[0], drawn
state['calls'].clear(); b.crm_tick(); assert len(banners()) == 1, 'redrawn every tick (survives page changes)'
state['calls'].clear(); b.handle_button('ESC')
assert b.alerting() == [] and not [c for c in evals() if 'history.back' in c], 'back dismissed the banner, did not go back'
assert any('(null)' in e for e in banners()), 'banner cleared'
state['calls'].clear(); b.handle_button('ESC'); assert [c for c in evals() if 'history.back' in c], 'then back works again'
state['calls'].clear(); b.crm_tick(); assert banners() == [], 'nothing to draw: no calls'
b.status_round(b.status_checks()); assert b.alerting() == [], 'still down: stays dismissed'
# recovers, then fails again: the alert comes back
mod_buttons.subprocess.run = lambda cmd, **k: _sp.CompletedProcess(cmd, 0, stdout='time=1 ms')
b.status_round(b.status_checks()); assert b.crm_acked == set() and b.status_snapshot()['up'] == 3
assert ('info', 'Status board: NAS is back up') in log.lines
mod_buttons.subprocess.run = fake_ping
b.status_round(b.status_checks()); b.status_round(b.status_checks()); assert [e['name'] for e in b.alerting()] == ['NAS']
# two down: one banner naming both
cfg.set('status_check_4', f'API = 127.0.0.1:{CLOSED}')
b.status_round(b.status_checks()); b.status_round(b.status_checks())
st = b.overlay_state(); assert st['alert']['title'] == '2 checks down: NAS, API', st
cfg.set('alert_banner', False); assert b.alerting() == [] and b.overlay_state() is None, 'banner off'
cfg.set('alert_banner', True); cfg.set('status_check_4', '')
print('alert banner OK (threshold, redraw, back dismisses, comes back after recovery, several down, off)')

# an alert wakes the screen at night until it's dismissed
open(cfg.config_script_file, 'w').write('BRIGHTNESS="56"\n'); calls.clear()
b.crm_wake_until = 0; b.crm_night = None
cfg.set('night_mode', 'dim'); cfg.set('night_start', hhmm(now_min - 30)); cfg.set('night_end', hhmm(now_min + 30))
mod_buttons.subprocess.run = lambda *a, **k: calls.append(a[0])
b.crm_tick(); assert open(cfg.config_script_file).read() == 'BRIGHTNESS="56"\n', 'alert: stays at day brightness'
cfg.set('alert_wake_night', False); b.crm_tick(); assert open(cfg.config_script_file).read() == 'BRIGHTNESS="226"\n', 'setting off: dims'
cfg.set('alert_wake_night', True); b.crm_tick(); assert open(cfg.config_script_file).read() == 'BRIGHTNESS="56"\n'
b.handle_button('ESC'); b.crm_wake_until = 0; b.crm_tick()
assert open(cfg.config_script_file).read() == 'BRIGHTNESS="226"\n', 'dismissed: back to the night level'
cfg.set('night_mode', 'none'); b.crm_tick(); mod_buttons.subprocess.run = fake_ping
print('alert at night OK')

# status as a site: buttons and the wheel
cfg.set('site_button_3', 'Status'); state['calls'].clear(); b.handle_button('3')
assert navs() == ['http://localhost/status'] and b.current_home == 'http://localhost/status'
cfg.set('wheel_site_1', 'status'); assert 'http://localhost/status' in b.wheel_urls()
assert b.wheel_entry('http://localhost/status')['name'] == 'Status board'
cfg.set('site_button_3', ''); cfg.set('wheel_site_1', '')
print('status as a site OK')

# display health: low memory (after 15 s) and a page that stopped answering
mem = os.path.join(tempfile.mkdtemp(), 'meminfo'); b.crm_meminfo = mem
def setmem(mb): open(mem, 'w').write(f'MemTotal: 500000 kB\nMemFree: 1000 kB\nMemAvailable: {mb * 1024} kB\n')
cfg.set('health_warnings', True)
setmem(30); b.health_probe(); b.health_probe(); assert b.crm_health == [], 'not after 10 s'
b.health_probe(); assert b.crm_health == ['Low memory: 30 MB free'] and b.status_snapshot()['health'] == b.crm_health
st = b.overlay_state(); assert st['health'] == 'Low memory: 30 MB free'
setmem(200); b.health_probe(); b.health_probe(); assert b.crm_health, 'not cleared after 10 s'
b.health_probe(); assert b.crm_health == []
real_cdp = b.cdp; sent = []
def hung_cdp(tab, method, params, wait=0):
    sent.append(method)
    if method == 'Runtime.evaluate': raise socket.timeout('no reply from DevTools')
b.cdp = hung_cdp
for _ in range(3): b.health_probe()
assert 'Page.reload' not in sent, 'not after 15 s'
b.health_probe(); assert 'Page.reload' in sent and b.crm_health == ['Page stopped responding, reloaded']
assert ('warning', 'Display health: the page stopped responding, reloading it') in log.lines
b.cdp = real_cdp; b.health_probe(); assert b.crm_page_bad == 0
cfg.set('health_warnings', False); b.health_probe(); assert b.crm_health == []
state['calls'].clear(); b.reload_page()
assert any(c[0] == 'cdp' and c[2] == 'Page.reload' for c in state['calls']), 'config page: Reload page'
print('display health OK (low memory, hung page reloaded, off), Reload page OK')

# the web server's status page and JSON
import mod_webserver
ws = types.SimpleNamespace(buttons=b)
page = mod_webserver.WebServer.get_web_status(ws, None)
assert page.status == 200 and page.content_type == 'text/html' and 'Rack status' in page.text and '/status.json' in page.text
assert 'innerHTML' not in page.text, 'names are set as text, never as HTML'
data = json.loads(mod_webserver.WebServer.get_web_status_json(ws, None).text)
assert data['total'] == 3 and data['checks'][0]['name'] == 'NAS'
broken = json.loads(mod_webserver.WebServer.get_web_status_json(types.SimpleNamespace(buttons=None), None).text)
assert broken['total'] == 0 and 'error' in broken
assert all('n' in c for c in data['checks']) and data['checks'][0]['n'] >= 1, 'each result says which box it came from'
print('status page + JSON OK')

# ---------------- v1.13: the status board is the home page by default, and stays off the wheel ----------------
form = cfg.renderer.render_form()
assert 'Home page URL' in form and 'Custom URL (below)' in form and 'Browser URL' not in form
assert form.index('name="home_page"') < form.index('name="url"') < form.index('name="browser_scale"') < form.index('name="site_button_1"'), 'Home page sits right above the URL box, on the first tab'
cfg.set('home_page', 'status')
assert b.home_site() == 'http://localhost/status'
assert mod_buttons.Buttons(cfg, log).current_home == 'http://localhost/status', 'starts on the board'
state['tabs'] = [{'id': 'K', 'type': 'page', 'url': 'http://one.lan/'}]; b.kiosk_id = 'K'
cfg.set('button5_action', 'home'); state['calls'].clear(); b.handle_button('m')
assert navs() == ['http://localhost/status'], 'Button 5 goes to the board'
# the home page is never on the wheel, whichever it is
cfg.set('site_button_1', 'http://one.lan/'); cfg.set('site_button_2', 'status'); cfg.set('site_button_3', ''); cfg.set('site_button_4', '')
for n in '1234': cfg.set(f'wheel_site_{n}', '')
cfg.set('wheel_site_1', 'http://localhost/status/'); cfg.set('wheel_site_2', 'http://two.lan/')
assert b.wheel_urls() == ['http://one.lan/', 'http://two.lan/'], b.wheel_urls()
cfg.set('home_page', 'url'); cfg.set('url', 'http://two.lan')
assert b.home_site() == 'http://two.lan' and b.wheel_urls() == ['http://one.lan/', 'http://localhost/status'], b.wheel_urls()
state['calls'].clear(); b.handle_button('m'); assert navs() == ['http://two.lan'], 'Browser URL as home'
cfg.set('home_page', 'status'); cfg.set('site_button_2', ''); cfg.set('wheel_site_1', ''); cfg.set('wheel_site_2', '')
# at boot Chromium can open the board before the web server is up: an untitled board gets loaded again
state['tabs'] = [{'id': 'K', 'type': 'page', 'url': 'http://localhost/status', 'title': 'localhost/status'}]
state['calls'].clear(); b.board_retry(); assert navs() == [], 'one miss can just be loading'
b.board_retry(); assert navs() == ['http://localhost/status'], 'loaded again'
state['tabs'][0]['title'] = 'Rack status'; state['calls'].clear(); b.board_retry(); b.board_retry(); assert navs() == [], 'loaded fine: left alone'
state['tabs'] = [{'id': 'K', 'type': 'page', 'url': 'http://one.lan/', 'title': 'one.lan'}]; b.board_retry(); b.board_retry(); assert navs() == [], 'other sites untouched'
# Chromium starts on the home page
src = open(os.path.join(SCRIPTS, 'mod_chromium.py')).read()
assert "url: str = crm_home_url(self.config)" in src
ns = {}; exec(src[src.index('def crm_home_url'):src.index('def crm_chromium_args')], ns)
cfg.set('url', 'http://dash.lan/')
cfg.set('home_page', 'status'); assert ns['crm_home_url'](cfg) == 'http://localhost/status'
# start-up: the backlight is held off while setup_display.sh resets the display (the panel flashed purple)
assert "crm_display_setup(cs_script)  # rackthing" in src and 'crm_blank_screen()  # rackthing' not in src
import pathlib, subprocess as _sp
class FakeFB:  # like the kernel's framebuffer: full -> ENOSPC
    def __init__(s, size): s.mem = bytearray(b'\xab' * size); s.pos = 0
    def __enter__(s): return s
    def __exit__(s, *a): return False
    def write(s, data):
        if s.pos >= len(s.mem): raise OSError(28, 'No space left on device')
        n = min(len(data), len(s.mem) - s.pos); s.mem[s.pos:s.pos + n] = data[:n]; s.pos += n; return n
class FakeFile:
    def __init__(s, path, log): s.path = path; s.log = log
    def __enter__(s): return s
    def __exit__(s, *a): return False
    def write(s, text): s.log.append(('write', s.path, text))
    def __iter__(s): return iter(['BRIGHTNESS="31"\n'])
events = []; fb = FakeFB(480 * 800 * 4)
def fake_open(path, mode='r', *a, **k):
    if path == '/dev/fb0': events.append(('blank',)); return fb
    if path == '/etc/kiosk/config.sh': return FakeFile(path, events)
    return FakeFile(path, events)
script = os.path.join(tempfile.mkdtemp(), 'setup_display.sh')
open(script, 'w').write('#!/bin/bash\nfbset -fb /dev/fb0 -g 480 800 480 800 32\necho 0x10001 > /sys/class/graphics/fb0/free_scale\n'
                        '# make sure backlight is on\necho 100 > /sys/devices/platform/backlight/backlight/aml-bl/brightness\n')
fake_sp = types.SimpleNamespace(run=lambda cmd, **k: events.append(('run', cmd, k.get('input'))))
ns.update(open=fake_open, Path=pathlib.Path, subprocess=fake_sp, os=types.SimpleNamespace(remove=lambda p: events.append(('remove', p))),
          time=types.SimpleNamespace(sleep=lambda t: events.append(('sleep', t))))
ns['crm_display_setup'](pathlib.Path(script))
kinds = [e[0] if e[0] != 'write' else ('hold' if e[1] == ns['CRM_BACKLIGHT_HOLD'] else 'backlight ' + e[2]) for e in events]
assert kinds == ['hold', 'backlight 0', 'run', 'blank', 'sleep', 'remove', 'backlight 31'], kinds
ran = [e for e in events if e[0] == 'run'][0]
assert ran[1] == ['bash', '-s'] and 'fbset' in ran[2] and 'free_scale' in ran[2] and 'aml-bl' not in ran[2], 'the script, minus its backlight-on line'
assert fb.mem == bytearray(len(fb.mem)), 'picture blacked out'
# the backlight comes back on even if the setup fails
events.clear(); fake_sp.run = lambda cmd, **k: (_ for _ in ()).throw(RuntimeError('boom'))
try: ns['crm_display_setup'](pathlib.Path(script))
except RuntimeError: pass
assert events[-1] == ('write', ns['CRM_BACKLIGHT'], '31') and ('remove', ns['CRM_BACKLIGHT_HOLD']) in events
class EndlessFB(FakeFB):
    def write(s, data): return len(data)  # never says it's full
fb = EndlessFB(0); ns['open'] = lambda path, *a, **k: fb; ns['crm_blank_screen']()  # returns: capped
ns['open'] = lambda path, *a, **k: (_ for _ in ()).throw(PermissionError(13, 'denied')); ns['crm_blank_screen']()  # no framebuffer: fine
assert ns['crm_brightness']() == '100', 'no config.sh: the backlight script default'
# the backlight service: off while a fresh hold exists, normal without one or with a stale one
bl_src = open(os.path.join(SCRIPTS, 'setup_backlight.sh')).read()
tmp = tempfile.mkdtemp(); bl_file = os.path.join(tmp, 'brightness'); hold = os.path.join(tmp, 'hold')
one = (bl_src.replace('/sys/devices/platform/backlight/backlight/aml-bl/brightness', bl_file).replace('/run/crm-backlight-hold', hold)
       .replace('while :;do', 'for _once in 1; do').replace('CHECK_TIME=1', 'CHECK_TIME=0').replace('/etc/kiosk/config.sh', os.path.join(tmp, 'none.sh')))
one = one[:one.index('# try to leave backlight on')]  # one pass of the loop, without the line after it
def tick():
    # Popen: earlier tests replace subprocess.run with a fake ping
    assert _sp.Popen(['bash', '-c', one], stdout=_sp.DEVNULL, stderr=_sp.DEVNULL).wait() == 0; return open(bl_file).read().strip()
assert tick() == '100', 'no hold: normal brightness'
open(hold, 'w').close(); assert tick() == '0', 'fresh hold: off'
old = _time_mod.time() - 30; os.utime(hold, (old, old)); assert tick() == '100', 'stale hold ignored'
cfg.set('home_page', 'url'); assert ns['crm_home_url'](cfg) == 'http://dash.lan/'
# saving the Browser URL or Home page sends Chromium to the home page, not always the Browser URL
ws_src = open(os.path.join(SCRIPTS, 'mod_webserver.py')).read()
assert "if 'url' in changed_params or 'home_page' in changed_params:" in ws_src and 'chromium_navigate(self.buttons.home_site())' in ws_src
cfg.set('home_page', 'status')
print('status board as the home page OK (default, Button 5, idle return target, off the wheel, retry at boot, Chromium start, saving)')

# ---------------- v1.14: tap a tile to open it, flag unusable check boxes, update notice ----------------
cp = Bt.check_problem
assert cp('') is None and cp('mini-01 = 10.0.0.21') is None and cp('Web = https://x.lan') is None
assert cp('NAS =') == 'nothing after ='
assert cp('API = host:99999') == 'the port must be a number from 1 to 65535' and cp('API = host:ssh') == 'the port must be a number from 1 to 65535'
assert cp('NAS = nas lan') == 'no spaces in the address'
assert cp('x = a;b').startswith('use an IP address')
for n in range(1, 13): cfg.set(f'status_check_{n}', '')
cfg.set('status_check_1', 'ok = up.lan'); cfg.set('status_check_4', 'API = host:99999'); cfg.set('status_check_7', 'Router =')
snap = b.status_snapshot()
assert snap['invalid'] == [{'n': 4, 'text': 'API = host:99999', 'reason': 'the port must be a number from 1 to 65535'},
                           {'n': 7, 'text': 'Router =', 'reason': 'nothing after ='}], snap['invalid']
assert snap['total'] == 1, 'skipped checks are not tiles'
print('check problems OK')

# update notice: only a newer release counts; off means no notice
assert snap['version'] == mod_buttons.RACKTHING_VERSION and snap['repo'] == 'fordno/RackThing' and snap['latest'] is None
assert Bt.version_tuple('v1.14.0') == (1, 14, 0) and Bt.version_tuple('1.2.3-beta') == (1, 2, 3) and Bt.version_tuple('nightly') is None
rel = {'tag': 'v9.9.9'}
class R(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        body = json.dumps({'tag_name': rel['tag']}).encode()
        self.send_response(200); self.send_header('Content-Type', 'application/json'); self.end_headers(); self.wfile.write(body)
    def log_message(self, *a): pass
rs = http.server.ThreadingHTTPServer(('127.0.0.1', 0), R); threading.Thread(target=rs.serve_forever, daemon=True).start()
b.crm_release_url = f'http://127.0.0.1:{rs.server_address[1]}/releases/latest'
cfg.set('update_check', True)
b.update_check(); assert b.crm_latest == '9.9.9' and b.status_snapshot()['latest'] == '9.9.9'
rel['tag'] = 'v' + mod_buttons.RACKTHING_VERSION; b.update_check(); assert b.crm_latest is None, 'same version: no notice'
rel['tag'] = 'v1.0.0'; b.update_check(); assert b.crm_latest is None, 'older: no notice'
rel['tag'] = 'v9.9.9'; b.update_check(); cfg.set('update_check', False); assert b.status_snapshot()['latest'] is None, 'turned off: hidden'
cfg.set('update_check', False)
print('update notice OK')

# the status page makes web checks into links; the config page shows problems and the update notice
page = mod_webserver.WebServer.get_web_status(ws, None).text
assert r"var web = k.kind === 'http' && /^https?:\/\//i.test(k.target || '');" in page and "document.createElement(web ? 'a' : 'div')" in page
print('tap to open OK')
