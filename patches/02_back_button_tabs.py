#!/usr/bin/env python3
"""Patch 02: smarter back button, plus arrow-key scrolling.

- Knob: Up/Down arrow keys instead of mouse wheel (unassigned again by patch 03)
- Back button: if an extra tab is open (any tab not on the kiosk URL), close it and switch back
  to the kiosk tab through Chromium DevTools on 127.0.0.1:9222; otherwise browser back (alt+Left)

Apply after patch 01. Usage: sudo python3 02_back_button_tabs.py /scripts/mod_buttons.py
Saves the previous version as mod_buttons.py.v1.
"""
import sys, shutil
path = sys.argv[1]
src = open(path).read()

def sub(old, new):
    global src
    if src.count(old) != 1:
        sys.exit(f'patch failed, text not found exactly once: {old.strip()[:60]!r}')
    src = src.replace(old, new)

sub("import subprocess\n", "import subprocess\nimport json\nimport urllib.request\n")
sub("self.xdo('click', '4')  # knob left: scroll up", "self.xdo('key', 'Up')  # knob left: scroll up")
sub("self.xdo('click', '5')  # knob right: scroll down", "self.xdo('key', 'Down')  # knob right: scroll down")
sub("self.xdo('key', 'alt+Left')  # button next to knob: browser back",
    "self.browser_back()  # button next to knob: close extra tab, else browser back")

sub("""            self.log.warning(f'xdotool {args} failed: {ex}')
""", """            self.log.warning(f'xdotool {args} failed: {ex}')

    def devtools(self, path: str):
        # Chromium DevTools HTTP endpoint: tab list, close, activate
        url = f'http://127.0.0.1:9222/json{path}'
        try:
            with urllib.request.urlopen(url, timeout=1) as resp:
                return resp.read()
        except Exception:
            req = urllib.request.Request(url, method='PUT')
            with urllib.request.urlopen(req, timeout=1) as resp:
                return resp.read()

    def browser_back(self):
        # close an extra tab if one is open, otherwise go back in history
        try:
            tabs = [t for t in json.loads(self.devtools('')) if t.get('type') == 'page']
            if len(tabs) > 1:
                home = self.config.get('url') or ''
                extra = [t for t in tabs if not t.get('url', '').startswith(home)] or tabs[:1]
                self.devtools(f"/close/{extra[0]['id']}")
                keep = [t for t in tabs if t['id'] != extra[0]['id']]
                if keep:
                    self.devtools(f"/activate/{keep[0]['id']}")
                return
        except Exception as ex:
            self.log.warning(f'DevTools tab check failed, using browser back: {ex}')
        self.xdo('key', 'alt+Left')
""")

shutil.copy(path, path + '.v1')
open(path, 'w').write(src)
print('patched', path, '- previous version saved as', path + '.v1')
