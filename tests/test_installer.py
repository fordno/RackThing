"""Installer scenarios: fresh, over 0.1, over 1.3.1, unknown file, compile failure, uninstall, host mode"""
import importlib.util, io, os, shutil, subprocess, sys, contextlib, json
UP = sys.argv[1]           # upstream scripts folder
NEW = sys.argv[2]          # rackthing_install.py under test
OLD = sys.argv[3] if len(sys.argv) > 3 else ''    # crm_install.py 1.3.1 (optional)
OLDP = sys.argv[4] if len(sys.argv) > 4 else ''   # folder with the 0.1 patch scripts (optional)

def load(path, name):
    spec = importlib.util.spec_from_file_location(name, path); m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m); return m
crm = load(NEW, 'crm'); crm.restart_kiosk = lambda check: None
old = None
if OLD:
    old = load(OLD, 'crm_old'); old.restart_kiosk = lambda check: None

import tempfile
T = tempfile.mkdtemp(prefix='crm-test-')

def fresh(d):
    shutil.rmtree(d, ignore_errors=True); shutil.copytree(UP, d); return d
def run(fn, *a):
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf): rc = fn(*a)
    return rc, buf.getvalue()
def files(d): return {n: open(os.path.join(d, n)).read() for n in crm.PATCHES}

# 1 fresh install, rerun, uninstall
d = fresh(T + '/a')
rc, out = run(crm.install_files, d, False, False, False); assert rc == 0, out
rc, out = run(crm.install_files, d, False, False, False); assert rc == 0 and out.count('already up to date') == len(crm.PATCHES) == 6, out
rc, out = run(crm.uninstall_files, d, False, False); assert rc == 0
assert all(open(os.path.join(d, n)).read() == open(os.path.join(UP, n)).read() for n in crm.PATCHES)
mc = open(os.path.join(T, 'a', 'mod_chromium.py')).read()
assert mc == open(os.path.join(UP, 'mod_chromium.py')).read(), 'uninstall restored mod_chromium too'
d1 = fresh(T + '/a1'); run(crm.install_files, d1, False, False, False); mc = open(os.path.join(d1, 'mod_chromium.py')).read()
assert "--disk-cache-size=" in mc and "Path('/var/cache/crm-chromium')" in mc and crm.MARKER in mc.splitlines()[1]
print('1 fresh / rerun / uninstall OK')

def viewer_v01(path):  # what 06_landscape_viewer.sh did: keep a .bak, swap the default viewer line
    s = open(path).read(); shutil.copy(path, path + '.bak')
    open(path, 'w').write(s.replace(crm.VIEWER_STOCK_LINE, crm.VIEWER_V01_LINE, 1))

# 2 over the 0.1 patches
if not OLDP:
    print('2 skipped (no 0.1 patch scripts given)')
else:
  d = fresh(T + '/b'); B = os.path.join(d, 'mod_buttons.py')
  for s in ['01_buttons_browser.py', '02_back_button_tabs.py']: subprocess.run([sys.executable, f'{OLDP}/{s}', B], check=True, capture_output=True)
  subprocess.run(['sh', f'{OLDP}/03_unassign_knob.sh', B], check=True, capture_output=True)
  for s in ['04_site_buttons.py', '05_site_buttons_navigate.py']: subprocess.run([sys.executable, f'{OLDP}/{s}', B], check=True, capture_output=True)
  subprocess.run(['sh', f'{OLDP}/06_landscape_viewer.sh', os.path.join(d, 'page_renderer.py')], check=True, capture_output=True)
  rc, out = run(crm.install_files, d, False, False, False); assert rc == 0 and '0.1 patches' in out and '0.1 viewer patch' in out, out
  print('2 over 0.1 OK')

# 3 over 1.3.1
if old is None:
    print('3 skipped (no 1.3.1 installer given)')
else:
    d = fresh(T + '/c')
    rc, out = run(old.install, d, False, False); assert rc == 0, out
    rc, out = run(crm.install_files, d, False, False, False); assert rc == 0 and 'RackThing 1.3.1' in out, out
    assert all(crm.MARKER in t for t in files(d).values())
    print('3 upgrade from 1.3.1 OK')

# 4 a kiosk update changed the file -> refuse, --force replaces
d = fresh(T + '/d'); run(crm.install_files, d, False, False, False)
mb = os.path.join(d, 'mod_buttons.py'); newer = open(os.path.join(UP, 'mod_buttons.py')).read() + '\n# upstream v2.1 change\n'
open(mb, 'w').write(newer)
before = files(d)
rc, out = run(crm.install_files, d, False, False, False); assert rc == 1 and 'changed by something else' in out, out
assert files(d) == before, 'nothing written'
rc, out = run(crm.uninstall_files, d, False, False); assert 'left as is' in out and open(mb).read() == newer
rc, out = run(crm.install_files, d, False, False, True); assert rc == 0 and crm.MARKER in open(mb).read()
print('4 unknown file refused, --force works, uninstall leaves it OK')

# 5 compile failure -> nothing replaced
d = fresh(T + '/e'); before = files(d)
real = crm.PATCHES['mod_buttons.py']; crm.PATCHES['mod_buttons.py'] = lambda src: real(src) + '\ndef broken(:\n'
rc, out = run(crm.install_files, d, False, False, False); crm.PATCHES['mod_buttons.py'] = real
assert rc == 1 and 'does not compile' in out and files(d) == before, out
assert not [f for f in os.listdir(d) if f.endswith(('.crm-tmp', '.crm-new.py'))]
print('5 compile failure leaves everything untouched OK')

# 6 Car Thing migration (URL in HA box, 0.1 viewer, brightness 256)
d = fresh(T + '/f'); viewer_v01(os.path.join(d, 'page_renderer.py'))
os.makedirs(T + '/etc', exist_ok=True); crm.CONFIG_JSON = T + '/etc/config.json'
json.dump({'room_scene_1': 'http://a/', 'room_scene_2': 'scene.x', 'screen_brightness': 256, 'knob_action': 'cycle', 'knob_press': 'home', 'screen_rotate': 'None', 'ui_theme': 'original'}, open(crm.CONFIG_JSON, 'w'))
crm.XORG_CONF = T + '/etc/xorg.conf'; open(crm.XORG_CONF, 'w').write('Section "Device"\n\tOption\t\t\t"Rotate"\t"CW"\nEndSection\n')
open(T + '/etc/config.sh', 'w').write('BRIGHTNESS="0"\n')
crm.subprocess.run = (lambda real_run: (lambda cmd, *a, **k: None if cmd[:2] == ['systemctl', 'restart'] else real_run(cmd, *a, **k)))(subprocess.run)
rc, out = run(crm.install_files, d, True, False, False); assert rc == 0, out
cfg = json.load(open(crm.CONFIG_JSON))
assert cfg['site_button_1'] == 'http://a/' and cfg['room_scene_1'] == '' and cfg['room_scene_2'] == 'scene.x' and cfg['viewer_orientation'] == 'landscape' and cfg['screen_brightness'] == 255, cfg
assert cfg['knob_action'] == 'wheel' and 'knob_press' not in cfg and cfg['screen_rotate'] == 'CW' and cfg['ui_theme'] == 'dark', cfg
assert open(T + '/etc/config.sh').read() == 'BRIGHTNESS="1"\n'
print('6 Car Thing settings migration OK')

# 7 host mode
H = T + '/host'; shutil.rmtree(H, ignore_errors=True); os.makedirs(H + '/etc')
crm.RULES_V4 = H + '/etc/rules.v4'; crm.HOST_DIR = H + '/repo/files/data/scripts'; crm.HOST_REPO = H + '/repo'
shutil.copytree(UP, crm.HOST_DIR)
if old is not None:
    run(old.install, crm.HOST_DIR, False, False)   # what 1.0-1.3 did to /repo
else:
    run(crm.install_files, crm.HOST_DIR, False, False, False)
RULES = """*filter
:INPUT ACCEPT [0:0]
:FORWARD ACCEPT [0:0]
:OUTPUT ACCEPT [0:0]
-A FORWARD -d 192.168.7.2/32 -p tcp -m tcp --dport 22 -m state --state NEW,RELATED,ESTABLISHED -j ACCEPT
-A FORWARD -d 192.168.7.2/32 -p tcp -m tcp --dport 9223 -m state --state NEW,RELATED,ESTABLISHED -j ACCEPT
COMMIT
*nat
:PREROUTING ACCEPT [0:0]
:POSTROUTING ACCEPT [0:0]
-A PREROUTING -i wlan0 -p tcp -m tcp --dport 2022 -j DNAT --to-destination 192.168.7.2:22
-A PREROUTING -i wlan0 -p tcp -m tcp --dport 9223 -j DNAT --to-destination 192.168.7.2:9223
-A PREROUTING -i wlan0 -p tcp -m tcp --dport 80 -j DNAT --to-destination 192.168.7.2:80
-A POSTROUTING -s 192.168.7.0/24 -j MASQUERADE
COMMIT
"""
open(crm.RULES_V4, 'w').write(RULES); loaded = []
crm.apply_rules = lambda: loaded.append(open(crm.RULES_V4).read())
rc, out = run(crm.host_install, True, False); assert open(crm.RULES_V4).read() == RULES and not loaded, 'check changes nothing'
rc, out = run(crm.host_install, False, False); assert rc == 0, out
new = open(crm.RULES_V4).read()
assert 'wlan0' not in new and new.count('! -i usb0') == 2 and '9223' not in new and '--dport 22 ' in new and 'MASQUERADE' in new and loaded, new
assert all(open(os.path.join(crm.HOST_DIR, n)).read() == open(os.path.join(UP, n)).read() for n in crm.PATCHES), 'repo restored'
assert not [f for f in os.listdir(crm.HOST_DIR) if f.endswith('.crm-stock')]
rc, out = run(crm.host_install, False, False); assert 'already set' in out
rc, out = run(crm.host_uninstall, False); assert open(crm.RULES_V4).read() == RULES
open(crm.RULES_V4, 'w').write(RULES); os.remove(crm.RULES_V4 + '.crm-backup')
rc, out = run(crm.host_install, False, True); new = open(crm.RULES_V4).read(); assert '9223' in new and 'wlan0' not in new
print('7 host mode (forwards, DevTools removal, --keep-devtools, /repo cleanup, uninstall) OK')

# 8 auto re-apply: Car Thing
crm.PERSIST_DIR = T + '/opt/crm'; crm.UNIT_DIR = T + '/systemd'; os.makedirs(crm.UNIT_DIR)
ran = []
crm.systemctl = lambda *a: ran.append(a)
active = {'kiosk': False}; crm.kiosk_is_running = lambda: active['kiosk']
restarts = []; crm.restart_kiosk = lambda check: restarts.append(check)
d = fresh(T + '/g')
rc, out = run(crm.install_files, d, True, False, False, True, True); assert rc == 0 and 'auto re-apply: on' in out, out
assert os.path.exists(crm.UNIT_DIR + '/crm-reapply.service') and os.path.exists(crm.PERSIST_DIR + '/crm_install.py')
assert ('enable', 'crm-reapply.service') in ran and 'Before=kiosk.service' in open(crm.UNIT_DIR + '/crm-reapply.service').read()
ran.clear(); run(crm.install_autofix, True); assert ('daemon-reload',) not in ran and ('enable', 'crm-reapply.service') in ran, 'unchanged: no reload'
rc, out = run(crm.reapply, d, True); assert rc == 0 and 'in place' in out, out
# a kiosk update wipes /scripts and copies fresh upstream files in
shutil.rmtree(d); shutil.copytree(UP, d); restarts.clear()
rc, out = run(crm.reapply, d, True); assert rc == 0 and 'putting them back' in out and all(crm.MARKER in t for t in files(d).values()), out
assert restarts == [], 'no restart at boot (kiosk not started yet)'
shutil.rmtree(d); shutil.copytree(UP, d); active['kiosk'] = True
rc, out = run(crm.reapply, d, True); assert restarts == [False], 'restart when the kiosk is already running'
# a newer kiosk version: refuses, leaves it alone
shutil.rmtree(d); shutil.copytree(UP, d); open(d + '/mod_buttons.py', 'a').write('\n# newer\n')
rc, out = run(crm.reapply, d, True); assert rc == 1 and 'no original v2.0 copy' in out, out
# uninstall removes the service and the saved copy
run(crm.install_files, fresh(T + '/g'), True, False, False, False, True)
rc, out = run(crm.uninstall_files, T + '/g', True, False)
assert not os.path.exists(crm.UNIT_DIR + '/crm-reapply.service') and not os.path.exists(crm.PERSIST_DIR), out
print('8 Car Thing auto re-apply (boot check, after kiosk update, newer kiosk refused, uninstall) OK')

# 9 auto re-apply: host
open(crm.RULES_V4, 'w').write(RULES)
for f in [crm.RULES_V4 + '.crm-backup']:
    if os.path.exists(f): os.remove(f)
ran.clear(); rc, out = run(crm.host_install, False, False, True); assert rc == 0, out
assert os.path.exists(crm.UNIT_DIR + '/crm-forwards.path') and 'PathChanged=' in open(crm.UNIT_DIR + '/crm-forwards.path').read()
assert ('start', 'crm-forwards.path') in ran and json.load(open(crm.PERSIST_DIR + '/settings.json')) == {'keep_devtools': False}
open(crm.RULES_V4, 'w').write(RULES)          # "Update to Latest" rewrites the forwards
rc, out = run(crm.reapply, crm.HOST_DIR, False); new = open(crm.RULES_V4).read()
assert 'wlan0' not in new and '9223' not in new, out
rc, out = run(crm.reapply, crm.HOST_DIR, False); assert 'already set' in out
# --keep-devtools is remembered by the service
open(crm.RULES_V4, 'w').write(RULES); run(crm.host_install, False, True, True)
open(crm.RULES_V4, 'w').write(RULES); run(crm.reapply, crm.HOST_DIR, False); assert '9223' in open(crm.RULES_V4).read()
rc, out = run(crm.host_uninstall, False); assert not os.path.exists(crm.UNIT_DIR + '/crm-forwards.path') and not os.path.exists(crm.PERSIST_DIR)
print('9 host auto re-apply (path watch, after update, keep-devtools remembered, uninstall) OK')


# 10 low memory: Chromium flags, zram script, zram service, backlight poll
ns = {}
exec(crm.CHROMIUM_HELPER, ns)
args = ['--a', '--disable-features=OverlayScrollbar', '--b', '--disable-features=TranslateUI', '--app=http://x/']
out = ns['crm_chromium_args'](args, False)
assert out == ['--a', '--b', '--app=http://x/', '--disable-features=OverlayScrollbar,TranslateUI'], out
out = ns['crm_chromium_args'](args, True)
assert '--disable-features=OverlayScrollbar,TranslateUI,BackForwardCache' in out and '--enable-low-end-device-mode' in out
assert '--disable-site-isolation-trials' in out and sum(a.startswith('--disable-features') for a in out) == 1
d = fresh(T + '/h'); run(crm.install_files, d, False, False, False)
bl = open(d + '/setup_backlight.sh').read()
assert 'CHECK_TIME=1 ' in bl and 'CHECK_TIME=0.2' not in bl and bl.startswith('#!/bin/bash\n# rackthing')
assert os.access(d + '/setup_backlight.sh', os.X_OK) == os.access(UP + '/setup_backlight.sh', os.X_OK), 'keeps the executable bit'
# zram script against a fake sysfs
zsys = T + '/zram0'; os.makedirs(zsys)
open(zsys + '/comp_algorithm', 'w').write('lzo [lz4] deflate\n')
cmds = []
zns = {'__name__': 'crm_zram_test'}
exec(crm.ZRAM_SCRIPT, zns)
zns['SYS'] = zsys
zns['subprocess'] = type('S', (), {'run': staticmethod(lambda c, **k: cmds.append(c)), 'DEVNULL': None})
zns['start']()
assert open(zsys + '/disksize').read() == str(256 * 1024 * 1024) and open(zsys + '/comp_algorithm').read() == 'lz4'
assert ['swapon', '-p', '100', '/dev/zram0'] in cmds and ['sysctl', '-q', '-w', 'vm.swappiness=100'] in cmds
# service install/remove
crm.ZRAM_SCRIPT_PATH = T + '/sbin/crm-zram'; ran.clear()
rc, out = run(crm.install_zram, False); assert os.access(crm.ZRAM_SCRIPT_PATH, os.X_OK) and os.path.exists(crm.UNIT_DIR + '/crm-zram.service')
assert ('enable', 'crm-zram.service') in ran and ('start', 'crm-zram.service') in ran and 'Before=kiosk.service' in open(crm.UNIT_DIR + '/crm-zram.service').read()
assert ('restart', 'crm-zram.service') not in ran, 'never restarted: that would pull everything out of swap'
ran.clear(); rc, out = run(crm.install_zram, False)
assert ('daemon-reload',) not in ran and ('start', 'crm-zram.service') in ran, 'unchanged files: no reload'
# the Car Thing's systemd refuses to reload (it misreads /run as full): turn zram on directly, explain once
os.remove(crm.UNIT_DIR + '/crm-zram.service'); ran.clear(); direct = []
crm.systemctl = lambda *a: ran.append(a) or type('R', (), {'returncode': 1 if a == ('daemon-reload',) else 0})()
real_sub_run = crm.subprocess.run
crm.subprocess.run = lambda cmd, *a, **k: direct.append(cmd) if cmd[:1] == ['/usr/bin/python3'] else real_sub_run(cmd, *a, **k)
rc, out = run(crm.install_zram, False)
crm.subprocess.run = real_sub_run; crm.systemctl = lambda *a: ran.append(a)
assert direct == [['/usr/bin/python3', crm.ZRAM_SCRIPT_PATH]] and ('start', 'crm-zram.service') not in ran, (direct, ran)
assert 'next reboot' in out and out.count('note:') == 1, out
rc, out = run(crm.remove_zram, False); assert not os.path.exists(crm.ZRAM_SCRIPT_PATH) and ('disable', '--now', 'crm-zram.service') in ran
print('10 low memory (merged Chromium flags, low-end flags, zram script + service, backlight poll) OK')

# 11 boot logo: only the boot picture changes, uninstall puts every byte back
import struct, zlib
logo_src = os.path.join(UP, '..', '..', '..', 'logos_sources', 'upgrade_success_landscape.bmp')
kiosk_pic = open(logo_src, 'rb').read()
ours = crm.bootlogo_image()
assert ours == open(os.path.join(os.path.dirname(NEW), 'bootlogo.bmp'), 'rb').read(), 'built-in logo matches installer/bootlogo.bmp'
assert crm.bmp_shape(ours) == crm.bmp_shape(kiosk_pic) == (480, 800, 16) and len(ours) == len(kiosk_pic)
def fake_partition(pics):
    """An AML_RES! logo partition like the kiosk's (header, picture list, pictures), padded to 8 MB"""
    fmt = crm.LOGO_ITEM_FORMAT; isz = struct.calcsize(fmt); start = 64 + isz * len(pics); heads = b''; body = b''
    for i, (name, data) in enumerate(pics):
        nxt = 64 + isz * (i + 1) if i < len(pics) - 1 else 0
        heads += struct.pack(fmt, crm.LOGO_ITEM_MAGIC, 0, len(data), start + len(body), 0, nxt, zlib.crc32(data) & 0xFFFFFFFF, i, 8, 0, 0, name)
        body += data + b'\0' * (-len(data) % 16)
    head = struct.pack('<Ii8sIII', 0, 2, b'AML_RES!', 64 + len(heads), len(pics), 16).ljust(64, b'\0')
    return (head + heads + body).ljust(8 * 1024 * 1024, b'\xff')
part = os.path.join(T, 'logo-partition')
original = fake_partition([(b'bootup', b'BM' + b'\1' * 500), (b'upgrade_success', kiosk_pic), (b'upgrade_error', b'BM' + b'\2' * 300)])
open(part, 'wb').write(original)
crm.PERSIST_DIR = os.path.join(T, 'persist'); crm.BOOTLOGO_BACKUP = os.path.join(crm.PERSIST_DIR, 'bootlogo-original.bmp')
crm.logo_device = lambda: contextlib.nullcontext(part)
rc, out = run(crm.install_bootlogo, True); assert 'would show the RackThing logo' in out and open(part, 'rb').read() == original, out
rc, out = run(crm.install_bootlogo, False); now = open(part, 'rb').read()
pos, start, size, dcrc = crm.logo_entry(now)
assert now[start:start + size] == ours and dcrc == zlib.crc32(ours) & 0xFFFFFFFF, 'picture and its checksum replaced'
changed = [i for i in range(len(now)) if now[i] != original[i]]
assert all(start <= i < start + size or pos + 24 <= i < pos + 28 for i in changed), 'nothing else in the partition changes'
assert open(crm.BOOTLOGO_BACKUP, 'rb').read() == kiosk_pic and 'next start' in out
rc, out = run(crm.install_bootlogo, False); assert 'already' in out and open(part, 'rb').read() == now, 'second run changes nothing'
rc, out = run(crm.remove_bootlogo, True); assert 'would put the original back' in out and open(part, 'rb').read() == now
rc, out = run(crm.remove_bootlogo, False)
assert open(part, 'rb').read() == original and not os.path.exists(crm.BOOTLOGO_BACKUP), 'uninstall: every byte back'
rc, out = run(crm.remove_bootlogo, False); assert out == '', 'nothing saved: nothing to do'
# an unexpected picture (a portrait or custom image of another size), a missing or foreign partition: left alone
odd = fake_partition([(b'upgrade_success', b'BM' + b'\0' * 1000)]); open(part, 'wb').write(odd)
rc, out = run(crm.install_bootlogo, False); assert 'left as is' in out and open(part, 'rb').read() == odd and not os.path.exists(crm.BOOTLOGO_BACKUP)
open(part, 'wb').write(b'\0' * 4096); rc, out = run(crm.install_bootlogo, False); assert 'not a logo partition' in out
crm.logo_device = lambda: contextlib.nullcontext(None); rc, out = run(crm.install_bootlogo, False); assert 'no logo partition found' in out
# only a real Car Thing install touches it, and --keep-boot-logo skips it
src = open(NEW).read()
assert "bootlogo=on_carthing and folder == CARTHING_DIR and not args.keep_boot_logo" in src
assert src.index('remove_bootlogo(check)') < src.index('remove_autofix(check)\n        remove_zram'), 'restored before the saved copy is deleted'
# finding the partition: the one whose first bytes say AML_RES!, through a device file made from sysfs numbers
fresh = load(NEW, 'crm_logo'); sysd = os.path.join(T, 'sys-mmcblk0'); files = {}
import shutil
def fake_sys(entries):
    shutil.rmtree(sysd, ignore_errors=True); files.clear()
    for name, n, head in entries:  # n None: a whole device (boot0, rpmb), not a partition
        os.makedirs(os.path.join(sysd, name)); open(os.path.join(sysd, name, 'dev'), 'w').write(f'179:{n or 99}\n')
        if n:
            open(os.path.join(sysd, name, 'partition'), 'w').write(f'{n}\n')
            files[f'179:{n}'] = os.path.join(T, f'part{n}'); open(files[f'179:{n}'], 'wb').write(head)
    os.makedirs(os.path.join(sysd, 'queue'))
# the Car Thing's kernel names partitions by their Amlogic names (seen on the real device)
fake_sys([('bootloader', 1, b'\0' * 16), ('env', 4, b'leSelinux.......'), ('logo', 7, original[:16]),
          ('boot_a', 12, b'ANDROID!........'), ('mmcblk0boot0', None, b'')])
fresh.LOGO_DISK = sysd; asked = []
fresh.block_node = lambda name, majmin: asked.append(name) or contextlib.nullcontext(files[majmin])
with fresh.logo_device() as dev: assert dev == files['179:7'], dev
assert asked == ['logo'], ('the one named logo is tried first', asked)
# other kernels: mmcblk0pN names, and the logo isn't named, so the header finds it
fake_sys([('mmcblk0p1', 1, b'\0' * 16), ('mmcblk0p4', 4, b'leSelinux.......'), ('mmcblk0p7', 7, original[:16])]); asked.clear()
with fresh.logo_device() as dev: assert dev == files['179:7'], dev
assert asked == ['mmcblk0p1', 'mmcblk0p4', 'mmcblk0p7'] and 'mmcblk0boot0' not in asked, asked
# a partition named logo that isn't one (wrong header) is skipped
fake_sys([('logo', 7, b'\0' * 16), ('misc', 8, original[:16])]); asked.clear()
with fresh.logo_device() as dev: assert dev == files['179:8'], dev
fresh.LOGO_DISK = os.path.join(T, 'no-such-disk')
with fresh.logo_device() as dev: assert dev is None
print('11 boot logo (only the picture changes, re-run, uninstall restores every byte, odd pictures left alone) OK')
