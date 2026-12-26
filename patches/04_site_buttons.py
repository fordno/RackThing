#!/usr/bin/env python3
"""Patch 04: top buttons switch kiosk sites.

A top button (1-4, or m) whose config box (room_scene_1 ... room_scene_5) holds an http(s) URL
loads that site. Anything else still goes to Home Assistant. Patch 05 replaces this version's
open_site() so the site loads in the existing kiosk tab (this version opens a new tab, which
shows as a normal, non-kiosk browser window).

Apply after patch 03. Usage: sudo python3 04_site_buttons.py /scripts/mod_buttons.py
Saves the previous version as mod_buttons.py.v2b.
"""
import sys, shutil
path = sys.argv[1]
src = open(path).read()

def sub(old, new):
    global src
    if src.count(old) != 1:
        sys.exit(f'patch failed, text not found exactly once: {old.strip()[:60]!r}')
    src = src.replace(old, new)

sub("""                    self.call_scene(room_scene)
""", """                    if room_scene and str(room_scene).startswith(('http://', 'https://')):
                        self.open_site(room_scene)
                    else:
                        self.call_scene(room_scene)
""")

sub("home = self.config.get('url') or ''",
    "home = getattr(self, 'current_home', None) or self.config.get('url') or ''")

sub("""        self.xdo('key', 'alt+Left')
""", """        self.xdo('key', 'alt+Left')

    def open_site(self, url: str):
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
""")

shutil.copy(path, path + '.v2b')
open(path, 'w').write(src)
print('patched', path, '- previous version saved as', path + '.v2b')
