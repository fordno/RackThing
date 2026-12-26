#!/usr/bin/env python3
"""Patch 01: buttons control the browser instead of Home Assistant.

- Skips Home Assistant entirely when ha_token is empty (otherwise HA setup could stop the
  button listener from starting)
- Knob left/right: mouse-wheel scroll (unassigned again by patch 03)
- Button next to the knob (ESC): browser back (replaced by patch 02)

Target: /scripts/mod_buttons.py on the Car Thing, superbird-debian-kiosk v2.0.
Usage: sudo python3 01_buttons_browser.py /scripts/mod_buttons.py
Saves the untouched file as mod_buttons.py.orig the first time it runs.
"""
import os, sys, shutil
path = sys.argv[1]
src = open(path).read()

def sub(old, new):
    global src
    if src.count(old) != 1:
        sys.exit(f'patch failed, text not found exactly once: {old.strip()[:60]!r}')
    src = src.replace(old, new)

sub("import time\n", "import time\nimport subprocess\n")

sub("""            self.ha = HAManager(config=self.config, logger=self.log)
            self.ha.start()
            if self.ha is None:  # type: ignore
                raise ConnectionError('Failed to connect to Home Assistant')
            self.light_buffer = BufferedLight(self.log, self.ha, self.room_light)
            self.light_buffer.start()
""", """            if self.config.get('ha_token'):
                try:
                    self.ha = HAManager(config=self.config, logger=self.log)
                    self.ha.start()
                    self.light_buffer = BufferedLight(self.log, self.ha, self.room_light)
                    self.light_buffer.start()
                except Exception as ex:
                    self.log.warning(f'Home Assistant unavailable, buttons only control the browser: {ex}')
                    self.ha = None
                    self.light_buffer = None
            else:
                self.log.info('No ha_token set: skipping Home Assistant, buttons control the browser')
""")

sub("""        self.log.info(f'Recalling: {scene}')
        self.ha.recall(scene)
""", """        if self.ha is None or not scene:
            return
        self.log.info(f'Recalling: {scene}')
        self.ha.recall(scene)

    def xdo(self, *args: str):
        # send input to the browser with xdotool
        try:
            subprocess.run(['/usr/bin/xdotool', *args], env={'DISPLAY': ':0'}, timeout=2, check=False)
        except Exception as ex:
            self.log.warning(f'xdotool {args} failed: {ex}')
""")

sub("""                    if pressed_key == 'ENTER':
                        self.light_buffer.toggle()
                    elif pressed_key == 'LEFT':
                        self.light_lower()
                    elif pressed_key == 'RIGHT':
                        self.light_raise()
                    if pressed_key == 'ESC':
                        esc_scene = self.config.get('esc_scene')
                        self.call_scene(esc_scene)
""", """                    if pressed_key == 'LEFT':
                        self.xdo('click', '4')  # knob left: scroll up
                    elif pressed_key == 'RIGHT':
                        self.xdo('click', '5')  # knob right: scroll down
                    elif pressed_key == 'ESC':
                        self.xdo('key', 'alt+Left')  # button next to knob: browser back
                    elif pressed_key == 'ENTER' and self.light_buffer is not None:
                        self.light_buffer.toggle()
""")

if not os.path.exists(path + '.orig'):
    shutil.copy(path, path + '.orig')
open(path, 'w').write(src)
print('patched', path, '- original saved as', path + '.orig')
