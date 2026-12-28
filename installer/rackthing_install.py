#!/usr/bin/env python3
"""RackThing installer (v1.16.0)

Patches superbird-debian-kiosk v2.0 so that:
  - A redesigned config page: the Car Thing with its live screen and clickable buttons on the left,
    settings in tabs on the right (help under each one, a save bar), dark and light themes
  - Config page gets a "Kiosk Sites" tab: one URL per top button (1-4 and m)
  - Top buttons load their site fullscreen in the kiosk tab
  - The back button closes an extra tab if one opened, otherwise steps back one page
  - The config page's live screen follows a new "Live screen shape" setting
  - Home Assistant is optional: skipped without a token, unchanged with one
  - Knob site wheel: turning the knob shows a wheel of up to 8 sites over the page, pressing it opens the
    highlighted one; Button 5 is a Home button (the status board unless set otherwise)
  - Rack display extras, off until set: return to the home page after a quiet spell, night schedule that
    dims or turns off the backlight
  - Screen Brightness slider tops out at 255 (the stock 256 turns the backlight off)
  - Buttons and knob go only to the kiosk, not also to the web page as keypresses (setting to allow both)
  - Button events are handled as fast as they arrive (the stock loop paused 0.1 s per event)
  - Chromium gets a small disk cache (the stock kiosk turns it off), so switching sites is faster
  - Low memory mode for the Car Thing's 490 MB: Chromium keeps fewer pages and processes in memory, and
    compressed swap in RAM (zram) stops the system thrashing on heavy sites
  - Status board, alert banner and display health checks
  - The RackThing logo on the Car Thing's boot screen (--keep-boot-logo leaves it as it is)
  - No extra packages (no xdotool); talks to Chromium DevTools with the Python standard library

Run it on both devices:
  - Car Thing (/scripts): patches the kiosk, moves any site URLs out of the Home Assistant button
    boxes, sets the boot logo, and restarts the kiosk
  - Host Pi: fixes the port forwards so the web UI and Car Thing SSH work over Ethernet as well as
    Wi-Fi, removes the LAN forward for Chromium DevTools (port 9223; --keep-devtools keeps it),
    and undoes any older version of this patch in /repo (the Car Thing never uses that copy)

  sudo python3 rackthing_install.py               install, or update an older version
  sudo python3 rackthing_install.py --uninstall   undo everything this installer changed
  sudo python3 rackthing_install.py --check       show what it would do, change nothing
  sudo python3 rackthing_install.py --no-autofix  install without the automatic re-apply service

Unless --no-autofix is given, it keeps a copy of itself in /opt/carthing-rack-monitor and adds a small
service that puts its changes back on its own: on the Car Thing at every boot (a kiosk update reboots
it), on the host Pi whenever the port forward rules are rewritten.

Kiosk files are always patched from the original upstream file, checked by SHA-256. A file that
is neither original nor ours (for example after a kiosk update to a newer version) is left alone.
After "Update to Latest" in the Host Maintenance Center, the services re-apply everything; without
them, run this again on both devices.
"""
import argparse
import base64
import contextlib
import hashlib
import json
import os
import shutil
import stat
import struct
import subprocess
import sys
import zlib

VERSION = '1.16.0'
MARKER = f'# rackthing {VERSION}'
REPO = 'fordno/RackThing'  # for the update notice on the config page
MARKER_PREFIXES = ('# rackthing ', '# carthing-rack-monitor ')  # the project's name before 1.11
STOCK_SUFFIX = '.crm-stock'

# superbird-debian-kiosk v2.0 / v2.0.1 (identical for these files)
STOCK_SHA256 = {
    'mod_buttons.py': 'fff64dd57fba74cfd92a621cd3d9b9ecd9f4bf043aeb41d9de096f3c875acd7b',
    'page_renderer.py': 'b0b37f11f392603ab3515c07f087dd7592b4f76ce6b4a1585a40daf76ec44668',
    'config_schema.py': 'b0ffd7e0c3c1ac88324f0f9b307b4012f0db01b30960757cc799b008cc524c4e',
    'mod_chromium.py': '80a5672353c6e9277f54bd0617f0550e06924d1ad1c616fcd816bc20aca1a841',
    'setup_backlight.sh': 'bebc4f72980f13215991ed01cf1fb123c0948e48437acabc65bb94777b8005b9',
    'mod_webserver.py': 'e38716b4eb19d9328edd2b9331953448be420bf631d0ac2e13ff7bdb2aae2fdc',
}
# backups other tools or the earlier 0.1 patches may have left behind
OTHER_BACKUPS = ['.orig', '.bak', '.v1', '.v2', '.v2b', '.v3']

CARTHING_DIR = '/scripts'
HOST_REPO = '/repo'
HOST_DIR = '/repo/files/data/scripts'
CONFIG_JSON = '/etc/kiosk/config.json'
RULES_V4 = '/etc/iptables/rules.v4'
XORG_CONF = '/etc/X11/xorg.conf'
DEVTOOLS_PORT = '9223'

# what the 0.1 patches left in place (used to recognise a file we may replace)
V01_SIGNATURES = {
    'mod_buttons.py': ['def xdo(self', 'def browser_back(self'],
}
VIEWER_STOCK_LINE = "            vnc_style = f'height: {bignum}px; width: {smallnum}px'\n            if self.config"
VIEWER_V01_LINE = "            vnc_style = f'height: {smallnum}px; width: {bignum}px'\n            if self.config"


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
                "tooltip": "Full URL (http:// or https://) to show when {label.lower()} is pressed, or status for the status board. Leave empty to use the Home Assistant setting on the Home Assistant Buttons tab",
                "default": "",
                "type": "str"
            }},
'''


SITE_CATEGORY = '''    {
        'label': 'Kiosk Sites',
        'description': 'Give each top button a site to show fullscreen in the kiosk. Empty buttons fall back to Home Assistant (Home Assistant Buttons tab)',
        'parameters': [
''' + ''.join(site_param(n, f'Button {n}') for n in '1234') + '''            {
                "name": "button5_action",
                "label": "Button 5 (far right)",
                "tooltip": "Home: back to the home page (set on the Home & Browser tab). Site: the Button 5 site below",
                "default": "home",
                "type": "select",
                "variant": "dropdown",
                "select_values": {
                    "home": "Home",
                    "site": "Site"
                }
            },
''' + site_param('5', 'Button 5 site').replace('when button 5 site is pressed', 'when Button 5 is pressed (Button 5 set to Site)') + '''            {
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
            {
                "name": "knob_action",
                "label": "Knob",
                "tooltip": "Site wheel: turn the knob to show a wheel of sites (Buttons 1-4 plus the wheel-only sites below) and move between them; press it to open the highlighted site. Back closes the wheel. Ignored while Home Assistant is set up (the knob controls its light)",
                "default": "wheel",
                "type": "select",
                "variant": "dropdown",
                "select_values": {
                    "wheel": "Site wheel",
                    "none": "Nothing"
                }
            },
            {
                "name": "wheel_site_1",
                "label": "Wheel-only site 1",
                "tooltip": "Extra site for the knob wheel (not on a button). Full URL, or leave empty. The wheel shows up to 8 sites",
                "default": "",
                "type": "str"
            },
            {
                "name": "wheel_site_2",
                "label": "Wheel-only site 2",
                "tooltip": "Extra site for the knob wheel (not on a button). Full URL, or leave empty. The wheel shows up to 8 sites",
                "default": "",
                "type": "str"
            },
            {
                "name": "wheel_site_3",
                "label": "Wheel-only site 3",
                "tooltip": "Extra site for the knob wheel (not on a button). Full URL, or leave empty. The wheel shows up to 8 sites",
                "default": "",
                "type": "str"
            },
            {
                "name": "wheel_site_4",
                "label": "Wheel-only site 4",
                "tooltip": "Extra site for the knob wheel (not on a button). Full URL, or leave empty. The wheel shows up to 8 sites",
                "default": "",
                "type": "str"
            },
            {
                "name": "home_return_minutes",
                "label": "Return to home page after (minutes)",
                "tooltip": "Go back to the home page (set on the Home & Browser tab) after this many minutes with no button presses and no page changes. 0 turns it off",
                "default": 0,
                "type": "int",
                "variant": "slider",
                "validation": {
                    "min": 0,
                    "max": 60,
                    "step": 1
                }
            },
        ]
    },
'''

def status_param(n: int) -> str:
    tip = ('Name = target, like mini-01 = 10.0.0.21. An IP address or hostname is pinged, host:port checks '
           'that the port is open, and an http:// or https:// address checks that the page answers. Leave empty to skip')
    return f'''            {{
                "name": "status_check_{n}",
                "label": "Check {n}",
                "tooltip": "{tip}",
                "default": "",
                "type": "str"
            }},
'''


STATUS_CATEGORY = '''    {
        'label': 'Status Board',
        'description': 'Each check is a tile on the status board, which is the home page unless the Home & Browser tab says otherwise (put status in a site box to show it anywhere else). From another computer it is at /status on this page',
        'parameters': [
''' + ''.join(status_param(n) for n in range(1, 13)) + '''            {
                "name": "status_interval",
                "label": "Check every (seconds)",
                "tooltip": "How often each check runs",
                "default": 30,
                "type": "int",
                "variant": "slider",
                "validation": {
                    "min": 15,
                    "max": 300,
                    "step": 15
                }
            },
            {
                "name": "alert_banner",
                "label": "Alert banner",
                "tooltip": "Show a red banner on the Car Thing when a check fails. The back button dismisses it until that check fails again",
                "default": True,
                "type": "bool"
            },
            {
                "name": "alert_after",
                "label": "Alert after (failed checks in a row)",
                "tooltip": "How many checks in a row must fail before the banner shows, so one dropped ping doesn't raise an alert",
                "default": 2,
                "type": "int",
                "variant": "slider",
                "validation": {
                    "min": 1,
                    "max": 5,
                    "step": 1
                }
            },
            {
                "name": "alert_wake_night",
                "label": "Alerts wake the screen at night",
                "tooltip": "During the night schedule, an alert turns the screen back to normal brightness until it is dismissed or fixed",
                "default": True,
                "type": "bool"
            },
            {
                "name": "health_warnings",
                "label": "Display health warnings",
                "tooltip": "Warn on the Car Thing's screen when it is low on memory, and reload the page if it stops responding",
                "default": True,
                "type": "bool"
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
                "tooltip": "Default look of this web page. The Light/Dark button at the top right changes it for just your browser",
                "default": "dark",
                "type": "select",
                "variant": "dropdown",
                "select_values": {
                    "dark": "Dark",
                    "light": "Light"
                }
            },
            {
                "name": "night_mode",
                "label": "Night Schedule",
                "tooltip": "Dim the screen or turn the backlight off between the times below. Any button press brightens it for 2 minutes",
                "default": "none",
                "type": "select",
                "variant": "dropdown",
                "select_values": {
                    "none": "Off",
                    "dim": "Dim",
                    "dark": "Backlight off"
                }
            },
            {
                "name": "night_start",
                "label": "Night Starts (HH:MM)",
                "tooltip": "24-hour time, like 22:00",
                "default": "22:00",
                "type": "str"
            },
            {
                "name": "night_end",
                "label": "Night Ends (HH:MM)",
                "tooltip": "24-hour time, like 07:00",
                "default": "07:00",
                "type": "str"
            },
            {
                "name": "night_brightness",
                "label": "Night Brightness",
                "tooltip": "Brightness when the Night Schedule is set to Dim (255 is brightest)",
                "default": 30,
                "type": "int",
                "variant": "slider",
                "validation": {
                    "min": 5,
                    "max": 255,
                    "step": 5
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
    # Browser tab -> Home & Browser: the Home page choice right above the URL it can use
    src = sub(src, """        'label': 'Browser',
        'description': 'Configure browser details',
        'parameters': [
            {
                "name": "url",
                "label": "Browser URL",
                "tooltip": "URL to point the browser at",""", """        'label': 'Home & Browser',
        'description': 'The home page is what the kiosk starts on, what Button 5 (Home) opens, and where it returns when nobody has used it for a while. It is left off the knob wheel',
        'parameters': [
            {
                "name": "home_page",
                "label": "Home page",
                "tooltip": "Status board: the built-in board (checks on the Status Board tab). Custom URL: the Home page URL below",
                "default": "status",
                "type": "select",
                "variant": "dropdown",
                "select_values": {
                    "status": "Status board",
                    "url": "Custom URL (below)"
                }
            },
            {
                "name": "url",
                "label": "Home page URL",
                "tooltip": "Only used when Home page is set to Custom URL",""", 'schema home and browser tab')
    # Screen Rotation: the landscape image rotates in its own X config, which the kiosk overwrites from this setting
    src = sub(src, '"tooltip": "Rotate the screen 90deg CW or CCW, or upside-down",',
              '"tooltip": "Landscape image: choose Clockwise, or the screen turns portrait the next time a Screen setting is saved. Rotate the screen 90deg CW or CCW, or upside-down",',
              'schema rotation tooltip')
    # viewer setting at the end of the Screen tab (after Screen Rotation)
    src = sub(src, '''                    "UD": "Upside-Down"
                }
            },
''', '''                    "UD": "Upside-Down"
                }
            },
''' + VIEWER_PARAM, 'schema screen tab')
    # Browser DevTools menu link: hidden unless asked for (the host installer removes its port forward)
    src = sub(src, '''                    "step": 0.1
                }
            },
''', '''                    "step": 0.1
                }
            },
            {
                "name": "browser_cache_mb",
                "label": "Browser Cache (MB)",
                "tooltip": "Disk cache for pages, so switching between your sites doesn't download everything again. 0 turns it off (how the kiosk ships). Takes effect when the kiosk restarts (Maintenance: Restart Kiosk Service)",
                "default": 64,
                "type": "int",
                "variant": "slider",
                "validation": {
                    "min": 0,
                    "max": 128,
                    "step": 16
                }
            },
            {
                "name": "low_memory",
                "label": "Low memory mode",
                "tooltip": "For the Car Thing's 490 MB: Chromium doesn't keep the previous site in memory (Back reloads it), runs sites in at most two page processes, and uses its low-end device mode. Takes effect when the kiosk restarts",
                "default": True,
                "type": "bool"
            },
            {
                "name": "swap_mb",
                "label": "Compressed swap in RAM (MB)",
                "tooltip": "zram: memory pages the system can squeeze to about a third of their size instead of thrashing the storage. 0 turns it off. Takes effect after a reboot",
                "default": 256,
                "type": "int",
                "variant": "slider",
                "validation": {
                    "min": 0,
                    "max": 384,
                    "step": 64
                }
            },
            {
                "name": "buttons_to_page",
                "label": "Also send buttons to the page",
                "tooltip": "Off: the buttons and knob only control the kiosk. On: the page also gets them as keys (1-4, m, Enter, Escape, arrows), as the kiosk ships, which types digits into text boxes and can click links. Takes effect when the kiosk restarts (Maintenance: Restart Kiosk Service)",
                "default": False,
                "type": "bool"
            },
            {
                "name": "show_devtools_link",
                "label": "Show Browser DevTools link",
                "tooltip": "Adds the Browser DevTools page to the menu on the left. It only works if the host Pi still forwards port 9223 (host installer run with --keep-devtools)",
                "default": False,
                "type": "bool"
            },
            {
                "name": "update_check",
                "label": "Check for RackThing updates",
                "tooltip": "Twice a day the Car Thing asks GitHub for the newest RackThing release, and the config page says when there is one. Nothing about your setup is sent",
                "default": True,
                "type": "bool"
            },
''', 'schema devtools link')
    # Kiosk Sites tab right after Browser (the Home Assistant tabs are already last)
    src = sub(src, '''    {
        'label': 'VNC Server',''', SITE_CATEGORY + STATUS_CATEGORY + '''    {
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

PAGE_CSS = r'''/* RackThing config page: dark (default) and light */
/* The wordmark's font: Inter ExtraBold, only the letters of "RackThing" (the same as the boot logo).
   Inter: Copyright 2016-2023 The Inter Project Authors (https://github.com/rsms/inter), SIL Open Font License 1.1 */
@font-face { font-family: "RackThing Wordmark"; font-weight: 800; font-display: block;
  src: url(data:font/woff2;base64,d09GMk9UVE8AAAccAAwAAAAADIwAAAbPAAQAAAAAAAAAAAAAAAAAAAAAAAAAAAAADYoKGhYbgXIcKgZgAGQBNgIkAygEBgWICgcgG7ELUdQoTcoh+JEYE5nzhVH5jN9QKY62LSLb2RHPi/iv275/dxNmEGhgeSCFjccUWKj18/w2/7y4eo3xFWTJHKvSVRdWAINln0VFn4cH9/P/FeBqv1/9YlE8/bRfGoRmIRHyL+Wd8VgWs8ObSTcPhSFEQrJ6CZOk2iiZkBvPctaMrNzVCDXGTF9LX7P9Qy9QooS9JZdKLlviy61420fUNXKBYVOM3KFgRKpGHs2w63wlVKOYUD2y0ajJ0xBXbxQaaPNNymxqi9hok58EOf/bbNM/mCk7NhwCouhRHRwJ7nJRpcbaam/f+I8MZWUg3iVecPDFC9ucrmRXlEB+E+9pF+fgqcNQ/W+ybLRnL6pFUF3ymPm1AABllVdHPY001kQzLQUXKDSp7GJl2iiH1RHqO6205tWeHzSdXe4x5tAmoxTtVEjSH6OBoWok0Up/UKAxR1A7FLTGXxEwsv0IXzKuCKp85wMVQuojkU5zX2rLr1H6/6KgP5ktrGiUEtQEBVXBF/WR80h8yfJNuTJK0+vlHpu+k3YrxgL6rV2pM1qNjijQxi0E/fasFrfIod3Cxjn/o6ZoLw3mNp4MSZPN5+gp/aLv/IW+8GN6bNlp1PJaKRoJLpynQDkbhaUPcmlBj1GgDwXSGE6lHLwRJW9GrsfZenJbSdf7iKU3Lu//jNIy4COe7ok1JI4X2KDmUG49WLJnALephDxZWnYip1NJVigRpWX3HxpsrYgtd+FdiXfO7Pu5UF6e82rhruUS7QJZjarBQShN1T20zPiflim3yNB8Jo+VdiO1p+itNFXy3WPCw1kaNyiAknNiTQpBaieR2t+jQMqJ8idearSCgyTdPSHiaDx3pCjegZJ/IsfxEOQvEvkzQRW5g9I0z9+CeilKoNk17xnPac1Qr/kWsVGBvlAHP1uu+IJpr2ell0iDqAzSBYkZD4TlKn9BgdxOjERhudP7e6HfXB8lDx8p2QT9uYr4s1BPrkoTTZYtVAU/Pdz9Xa7lYhf8zDmqNuN8KDkcGxz1npd8qrmwXNnNdakFB9N+lLN93a2cE2uTgtRIegw671DIOjI86T5L5Katxa4gN67BwC9mmrbc43tBuyjDa6ZA+sgf6YcRRD8sn41+PrMVKev9+xSA0jVeq4VslpiZXdCPvezsljuDS1JVHnYly2+ugwzRLbmAROOtsHzmj0dVc0YU6y6mzN7LPRk/vVScXptJoUwm+mF5T4Fo7dXq0ijYfhvLd6pD2azf8PFdfC/xfZW7hVEWwSq1MEpi1ONaX1GaKvXYYdi8yUAg/dCS16B34s4rQav9NYVRGIW/rC9YGPmNIcKfFwXf9hcRg8XT4hEr15+GBrFn/My9eZMsl+PgbW48qBZuxdF1/bvH0lgIbebHLfv79zNocK2K3n4Vfd8QEFlgVnnbtNCgRaHBGBpCO4PpV4hNhFtBARAKAABApVAEWY8BCFZAGeraoFk7MJ293SlgogOAJ6hph8OZAhLUpuiCSMFDKgDpkZM5NMRsgcgL2Yi/V1AA/k8KLGraZAn4Eer/+nQTNk4u1s9XUgt2SKd1AQRI6xMUpSOCTuVxSq2mvGIhRfzZ55VO1kc/zQ4CiEW/AmChnae+btayLkFNEOli5vsHttmat4Xj2kiZjn9mYLXlKzWl7+Im2berU83VAETQhB3StcIwxNvNbbTTW1/xEqVItFs8sX9nW620wlJLLEpREu71dVD6qQM952p/pCYBAODF3XYKsM+655uU2Thio/wEQKOypYJJ1suHf/qSFp/gssGjltJINAP3SIA6fQ9U66c0GrmxyQquqgfJ/Si46oygFQgGYPZUbVcPgiblgSJSK1CZpICmlSHrdSoIFVyGAJFRIVC72EGScUMQe4ZgiOtdXDI0kCXew2BSrh5DmOAWBuHMLed6a7s7603rSpVmIKd4seK42ZVRSmkV2LVrcTp0YylwvIOTXStOqRI49GXp2vrDPnFSObkw3qa+AdyceqsjVZJ+2nCI1V+S3pzKiVIKDVUVKx6cJaeWV0ZpZSFUXuX8qtpoq/n6qpOUV9LRQUjZGfFSpbDD8odeqEu31xh0byntG+1xJJ6r1j4I9vMoWSsmuiOpYtgFYjKuj6qJtNGb+g9CtYeXStwuvlcslJvGpYro+QONJHOI3ktSADXg8b1CbSftcvOKqHdIxCRb9+Ugo8vjOpz9vf1q3fsb28bYzO5qKY2zYIKNzQZylFh8uztKCyyOnyWnn7/F0IMp/njAPsAJ5N1TFEfi03fV1rpuwq0K+zaRkXbpCxhfT24g15AUdSxiLG2Ht9RAM1x77y51TDRrSoX+nXMTAAA=) format("woff2"); }
:root {
  --bg: #0e1319; --bar: #121921; --card: #161d26; --raise: #1d2631; --field: #0e1319; --seg: #2b3746;
  --line: #2b3746; --line2: #222c38; --text: #e3e9ef; --muted: #8d9aa8; --soft: #a9b5c2;
  --accent: #3fb68b; --on-accent: #0b1a14; --ring: rgba(63, 182, 139, .28);
  --ok: #8fdcbc; --ok-bg: #13241d; --ok-bd: #24493a;
  --bad: #f2a3a3; --bad-bg: #2a1517; --bad-bd: #5b2a2e; --bad-dot: #e5534b;
  --warn: #f0b46a; --warn-bd: #8a6330; --track: #3a4656; --shadow: rgba(0, 0, 0, .35);
  color-scheme: dark;
}
html[data-crm-theme="light"] {
  --bg: #f3f5f8; --bar: #ffffff; --card: #ffffff; --raise: #eef1f5; --field: #f7f9fb; --seg: #ffffff;
  --line: #cfd6df; --line2: #e3e7ed; --text: #1d2430; --muted: #5b6676; --soft: #435064;
  --accent: #1f8a63; --on-accent: #ffffff; --ring: rgba(31, 138, 99, .25);
  --ok: #17704f; --ok-bg: #e5f5ed; --ok-bd: #a9d9c3;
  --bad: #b3261e; --bad-bg: #fcecea; --bad-bd: #efb7b3; --bad-dot: #d93a31;
  --warn: #8a5a00; --warn-bd: #d9a85a; --track: #b9c2ce; --shadow: rgba(20, 30, 40, .12);
  color-scheme: light;
}
* { box-sizing: border-box; }
html, body { margin: 0; }
body { background: var(--bg); color: var(--text); font: 14px/1.45 system-ui, -apple-system, "Segoe UI", Roboto, Arial, sans-serif;
  min-height: 100vh; display: flex; flex-direction: column; }
a { color: var(--accent); }
[hidden] { display: none !important; }
button, input, select { font: inherit; }
:focus-visible { outline: 2px solid var(--accent); outline-offset: 2px; }
#device_name, #config_status_label { display: none; }

/* top bar */
.top { display: flex; flex-wrap: wrap; align-items: center; gap: 10px 16px; padding: 10px 28px; background: var(--bar);
  border-bottom: 1px solid var(--line); }
.brand { display: flex; align-items: center; gap: 10px; color: var(--text); text-decoration: none; }
.brand b { font-family: "RackThing Wordmark", system-ui, sans-serif; font-weight: 800; font-size: 19px; letter-spacing: -0.02em; }
.brand b span { color: var(--accent); }
.host { color: var(--muted); }
.chips { display: flex; flex-wrap: wrap; gap: 8px; }
.chip { display: inline-flex; align-items: center; gap: 7px; height: 28px; padding: 0 11px; border-radius: 14px; border: 1px solid var(--line);
  background: var(--card); color: var(--soft); font-size: 13px; text-decoration: none; white-space: nowrap; }
.chip i { width: 8px; height: 8px; border-radius: 50%; background: var(--muted); }
.chip.ok { background: var(--ok-bg); border-color: var(--ok-bd); color: var(--ok); }
.chip.ok i { background: var(--accent); }
.chip.bad { background: var(--bad-bg); border-color: var(--bad-bd); color: var(--bad); }
.chip.bad i { background: var(--bad-dot); }
.chip.warn { border-color: var(--warn-bd); color: var(--warn); }
.chip.warn i { background: var(--warn); }
.grow { flex: 1; }
.toplink { color: var(--soft); text-decoration: none; }
.toplink:hover { color: var(--text); }

/* buttons */
.btn { display: inline-flex; align-items: center; justify-content: center; gap: 8px; min-height: 36px; padding: 0 14px; border-radius: 8px;
  border: 1px solid var(--line); background: var(--raise); color: var(--text); cursor: pointer; text-decoration: none; white-space: nowrap; }
.btn:hover { border-color: var(--accent); }
.btn.primary { background: var(--accent); border-color: var(--accent); color: var(--on-accent); font-weight: 650; }
.btn.primary:hover { filter: brightness(1.08); }
.btn.danger { background: var(--bad-bg); border-color: var(--bad-bd); color: var(--bad); }
.btn.danger:hover { border-color: var(--bad-dot); }
.btn.ghost { background: transparent; }

/* layout */
.wrap { flex: 1; width: 100%; max-width: 1640px; margin: 0 auto; padding: 24px 28px 32px; }
.layout { display: flex; flex-wrap: wrap; gap: 24px; align-items: flex-start; }
.side { flex: 0 1 clamp(380px, 42vw, 700px); display: flex; flex-direction: column; gap: 16px; min-width: 0; }
.settings { flex: 999 1 560px; min-width: 0; display: flex; flex-direction: column; gap: 16px; container-type: inline-size; }
.card { background: var(--card); border: 1px solid var(--line); border-radius: 14px; padding: 18px 20px; }
.card h2 { margin: 0; font-size: 16px; font-weight: 600; }
.ch { display: flex; flex-wrap: wrap; align-items: baseline; justify-content: space-between; gap: 4px 12px; }
.hint { color: var(--muted); font-size: 12px; }
.desc { margin: 6px 0 6px; color: var(--muted); font-size: 13px; }
.desc code, .help code { color: var(--soft); }
h1.title { margin: 0; font-size: 22px; font-weight: 650; letter-spacing: -.01em; }

/* tabs */
.tabs { display: flex; flex-wrap: wrap; gap: 4px; padding: 4px; background: var(--card); border: 1px solid var(--line); border-radius: 11px; width: 100%; }
.tabs button { flex: 1 1 auto; border: none; background: transparent; color: var(--soft); padding: 8px 10px; border-radius: 8px; cursor: pointer; white-space: nowrap; }
.sr { position: absolute; width: 1px; height: 1px; overflow: hidden; clip: rect(0 0 0 0); white-space: nowrap; }
.tabs button:hover { color: var(--text); background: var(--raise); }
.tabs button[aria-selected="true"] { background: var(--accent); color: var(--on-accent); font-weight: 600; }
.tabs .off { font-size: 11px; margin-left: 4px; opacity: .85; }
@container (max-width: 640px) { .tabs { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); } .tabs button { padding: 8px 6px; } }
@container (max-width: 330px) { .tabs { grid-template-columns: repeat(2, minmax(0, 1fr)); } }
.panel { display: flex; flex-direction: column; gap: 16px; }

/* one setting */
.row { display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 10px 20px; padding: 13px 0;
  border-bottom: 1px solid var(--line2); }
.row:last-child { border-bottom: none; padding-bottom: 2px; }
.rl { min-width: 0; flex: 1 1 240px; }
.rt { font-weight: 550; display: block; }
.help { color: var(--muted); font-size: 13px; margin-top: 3px; }
.rc { flex: 0 1 auto; display: flex; align-items: center; gap: 10px; flex-wrap: wrap; justify-content: flex-end; min-width: 0; }
.row.wide .rl { flex-basis: 100%; }
.row.wide .rc { flex: 1 1 100%; justify-content: stretch; }
.row.wide .rc > input, .row.wide .rc > .secret { flex: 1; width: 100%; }
.row.off .rl, .row.off .rc, .wheel.off { opacity: .62; }
input.txt, select.sel, .num input, input.time, .secret input {
  background: var(--field); color: var(--text); border: 1px solid var(--line); border-radius: 8px; height: 36px; padding: 0 10px; min-width: 0; }
input.txt:focus, select.sel:focus, .num input:focus, input.time:focus, .secret input:focus, .stepper:focus-within {
  outline: none; border-color: var(--accent); box-shadow: 0 0 0 3px var(--ring); }
input:invalid { border-color: var(--warn-bd); }
input::placeholder { color: var(--muted); opacity: .8; }
.num { display: flex; align-items: center; gap: 8px; }
.num input { width: 84px; text-align: right; }
.unit { color: var(--muted); }
input.time { width: 80px; text-align: center; }
.secret { display: flex; gap: 8px; }
.secret input { flex: 1; }

/* switch */
.sw { position: relative; display: inline-block; width: 44px; height: 24px; flex: none; }
.sw input { position: absolute; inset: 0; width: 100%; height: 100%; opacity: 0; margin: 0; cursor: pointer; z-index: 1; }
.sw span { position: absolute; inset: 0; border-radius: 12px; background: var(--track); transition: background .15s; }
.sw span::after { content: ""; position: absolute; top: 3px; left: 3px; width: 18px; height: 18px; border-radius: 50%; background: #fff; transition: transform .15s; }
.sw input:checked + span { background: var(--accent); }
.sw input:checked + span::after { transform: translateX(20px); }
.sw input:focus-visible + span { outline: 2px solid var(--accent); outline-offset: 2px; }

/* segmented choice */
.seg { display: inline-flex; flex-wrap: wrap; padding: 3px; border-radius: 9px; background: var(--field); border: 1px solid var(--line); }
.seg label { position: relative; }
.seg input { position: absolute; inset: 0; width: 100%; height: 100%; opacity: 0; margin: 0; cursor: pointer; }
.seg span { display: block; padding: 6px 12px; border-radius: 7px; color: var(--soft); font-size: 13px; white-space: nowrap; }
.seg label:hover span { color: var(--text); }
.seg input:checked + span { background: var(--seg); color: var(--text); font-weight: 600; box-shadow: 0 1px 2px var(--shadow); }
.seg input:focus-visible + span { outline: 2px solid var(--accent); outline-offset: 1px; }

/* big choice cards */
.choices { display: grid; grid-template-columns: repeat(auto-fit, minmax(200px, 1fr)); gap: 10px; width: 100%; }
.choice { position: relative; display: block; padding: 12px 14px; border-radius: 10px; border: 1px solid var(--line); background: var(--field); cursor: pointer; }
.choice input { position: absolute; opacity: 0; inset: 0; margin: 0; cursor: pointer; }
.choice .ct { display: block; font-weight: 600; }
.choice .cd { display: block; color: var(--muted); font-size: 13px; margin-top: 2px; }
.choice:has(input:checked) { border: 2px solid var(--accent); background: var(--ok-bg); padding: 11px 13px; }
.choice:has(input:checked) .cd { color: var(--ok); }
.choice:has(input:focus-visible) { outline: 2px solid var(--accent); outline-offset: 2px; }

/* slider, stepper */
.slide { display: flex; align-items: center; gap: 12px; }
.slide input[type="range"] { width: 220px; max-width: 100%; accent-color: var(--accent); }
.slide output { min-width: 64px; text-align: right; font-weight: 600; font-variant-numeric: tabular-nums; }
.stepper { display: inline-flex; align-items: center; border: 1px solid var(--line); border-radius: 8px; overflow: hidden; }
.stepper button { width: 34px; height: 34px; border: none; background: var(--raise); color: var(--text); font-size: 16px; cursor: pointer; }
.stepper button:hover { color: var(--accent); }
.stepper input { width: 44px; height: 34px; border: none; background: transparent; color: var(--text); text-align: center; font-weight: 600;
  -moz-appearance: textfield; appearance: textfield; }
.stepper input::-webkit-inner-spin-button, .stepper input::-webkit-outer-spin-button { -webkit-appearance: none; margin: 0; }
.stepper input:focus { outline: none; }

/* kiosk sites */
.siterow .rl { flex: 0 0 200px; display: flex; align-items: center; gap: 12px; }
.siterow .rc { flex: 1 1 280px; justify-content: flex-start; }
.siterow .rc > input { flex: 1; width: 100%; }
.glyph { flex: none; }
.wheel { padding: 12px 14px; border-radius: 10px; background: var(--field); border: 1px solid var(--line2); margin: 10px 0 4px; }
.wheel .wl { font-size: 13px; color: var(--muted); margin-bottom: 8px; }
.pills { display: flex; flex-wrap: wrap; gap: 6px; }
.pill { padding: 5px 10px; border-radius: 16px; background: var(--raise); border: 1px solid var(--line); font-size: 13px; }
.pill b { color: var(--accent); margin-right: 4px; }
.pill.extra { border-style: dashed; }
.pill .x { color: var(--muted); }
.grid2 { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 8px 12px; width: 100%; }
.grid2 input { width: 100%; }

/* status checks */
.chead, .crow { display: grid; grid-template-columns: 22px minmax(120px, 1.2fr) minmax(150px, 1.8fr) 56px minmax(100px, 140px) 34px;
  gap: 8px 10px; align-items: center; }
.chead { color: var(--muted); font-size: 12px; padding: 12px 0 6px; border-bottom: 1px solid var(--line2); margin-bottom: 4px; }
.crow { padding: 5px 0; }
.crow input.txt { width: 100%; }
.dot { width: 10px; height: 10px; border-radius: 50%; background: var(--track); justify-self: center; }
.dot.up { background: var(--accent); }
.dot.down { background: var(--bad-dot); }
.dot.bad { background: var(--warn); }
.ckind { justify-self: start; font-size: 12px; padding: 3px 8px; border-radius: 6px; background: var(--raise); border: 1px solid var(--line); color: var(--soft); }
.cres { font-size: 13px; color: var(--muted); white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.cres.up { color: var(--ok); }
.cres.down { color: var(--bad); }
.cres.bad { color: var(--warn); }
.cdel { width: 34px; height: 34px; border: none; border-radius: 8px; background: transparent; color: var(--muted); font-size: 18px; cursor: pointer; }
.cdel:hover { background: var(--raise); color: var(--text); }
.cprob { grid-column: 2 / -1; color: var(--warn); font-size: 13px; margin-top: -2px; }
.crow.bad .caddr { border-color: var(--warn-bd); }
.add { margin-top: 12px; width: 100%; height: 40px; border-radius: 9px; border: 1px dashed var(--line); background: transparent; color: var(--soft); cursor: pointer; }
.add:hover:not(:disabled) { border-color: var(--accent); color: var(--text); }
.add:disabled { cursor: default; opacity: .7; }

/* the Car Thing */
.device { position: relative; width: 100%; max-width: 660px; aspect-ratio: 440 / 250; margin: 6px auto 0; }
.device > * { position: absolute; }
.dbody { left: 2.273%; top: 9.6%; width: 90.909%; height: 85.2%; border-radius: 14px; background: linear-gradient(#343c46, #232930); border: 2px solid #47515d; }
.dscreen { left: 5.682%; top: 16.8%; width: 69.091%; height: 72%; border-radius: 6px; background: #000; overflow: hidden; }
.dv { border: none; padding: 0; margin: 0; background: none; cursor: pointer; }
.dv.key { top: 0; height: 10.4%; width: 7.045%; display: flex; flex-direction: column; align-items: center; justify-content: space-between;
  color: var(--muted); font-size: 11px; line-height: 1; }
.dv.key::after { content: ""; width: 100%; height: 36%; border-radius: 3px; background: #4a5562; }
.dv.key:hover::after, .dv.key:focus-visible::after { background: var(--accent); }
.dv.k1 { left: 11.136%; } .dv.k2 { left: 28.182%; } .dv.k3 { left: 45.227%; } .dv.k4 { left: 62.273%; }
.dv.k5 { left: 79.318%; width: 6.136%; }
.dv.k5::after { height: 18%; }  /* recessed: sits lower than Buttons 1-4 */
.dv.knob { left: 75.909%; top: 20.4%; width: 22.727%; height: 40%; border-radius: 50%;
  background: radial-gradient(circle at 40% 35%, #3a434e, #1b2128); border: 2px solid #55606c; box-shadow: 0 0 0 4px rgba(15, 22, 32, .55); }
.dv.back { left: 79.545%; top: 69.8%; width: 8.864%; height: 15.6%; border-radius: 50%; background: #1f252c; border: 2px solid #55606c; }
.dv.knob:hover, .dv.back:hover { border-color: var(--accent); }
.dv:active { filter: brightness(1.4); }
.pscreen { width: 100%; max-width: 400px; aspect-ratio: 3 / 5; margin: 6px auto 0; border-radius: 10px; background: #000; overflow: hidden; border: 1px solid var(--line); }
.devkeys { display: flex; flex-wrap: wrap; gap: 8px; justify-content: center; margin-top: 12px; }
.actions { display: flex; flex-wrap: wrap; gap: 8px; margin-top: 12px; }
.reboot { display: flex; align-items: center; justify-content: space-between; gap: 12px; margin-top: 14px; padding-top: 14px; border-top: 1px solid var(--line2); }
.loglinks { display: flex; flex-wrap: wrap; gap: 6px; margin-top: 12px; }
.loglinks a { padding: 6px 10px; border-radius: 7px; background: var(--raise); border: 1px solid var(--line); color: var(--soft); text-decoration: none; font-size: 13px; }
.loglinks a:hover, .loglinks a[aria-current="page"] { border-color: var(--accent); color: var(--text); }

/* save bar, toast, footer, overlay */
.savebar { position: sticky; bottom: 0; z-index: 20; background: var(--bar); border-top: 1px solid var(--line); box-shadow: 0 -8px 24px var(--shadow); }
.savebar .in { max-width: 1640px; margin: 0 auto; padding: 12px 28px; display: flex; flex-wrap: wrap; align-items: center; gap: 8px 12px; }
.savebar .sdot { width: 9px; height: 9px; border-radius: 50%; background: var(--warn); }
.savebar .what { color: var(--muted); font-size: 13px; }
.toast { position: fixed; left: 50%; bottom: 84px; transform: translateX(-50%); z-index: 30; padding: 10px 16px; border-radius: 10px;
  background: var(--text); color: var(--bg); font-weight: 600; box-shadow: 0 8px 24px var(--shadow); max-width: calc(100vw - 32px); }
.toast.bad { background: var(--bad-dot); color: #fff; }
.foot { color: var(--muted); font-size: 12px; text-align: center; padding: 6px 28px 16px; }
#page_overlay { position: fixed; inset: 0; display: none; z-index: 50; background: rgba(6, 9, 13, .92); }
#page_overlay_container { position: absolute; top: 50%; left: 50%; transform: translate(-50%, -50%); text-align: center; padding: 24px; width: min(520px, 90vw); }
#page_overlay_title { color: #fff; font-size: 22px; margin: 0 0 8px; }
#page_overlay_text { color: #c9d3dd; }

/* logs and devtools pages */
.loghead { display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 12px; margin-bottom: 14px; }
.loghead .loglinks { margin-top: 0; }
.loghead .toplink { font-size: 13px; display: inline-block; margin-bottom: 2px; }
.log_content { height: calc(100vh - 230px); min-height: 300px; overflow: auto; white-space: pre-wrap; word-break: break-word;
  background: #0b1016; color: #e3e9ef; border: 1px solid var(--line); border-radius: 12px; padding: 12px 14px;
  font: 13px/1.45 ui-monospace, SFMono-Regular, Menlo, Consolas, monospace; }
#browser_devtools { height: calc(100vh - 200px); border: 1px solid var(--line); border-radius: 12px; overflow: hidden; }
#browser_devtools iframe { width: 100%; height: 100%; border: 0; }

/* phones */
@media (max-width: 680px) {
  .top { padding: 10px 14px; }
  .wrap { padding: 16px 12px 24px; }
  .card { padding: 16px 14px; }
  .savebar .in { padding: 10px 14px; }
  .rc { justify-content: flex-start; }
  .slide input[type="range"] { width: 160px; }
  .siterow .rl { flex-basis: 100%; }
  .chead { display: none; }
  .crow { grid-template-columns: 22px minmax(0, 1fr) auto 34px; grid-template-areas: "dot name name del" ". addr addr addr" ". kind res res" ". prob prob prob";
    border-bottom: 1px solid var(--line2); padding: 8px 0; }
  .crow .dot { grid-area: dot; } .crow .cname { grid-area: name; } .crow .caddr { grid-area: addr; } .crow .ckind { grid-area: kind; }
  .crow .cres { grid-area: res; } .crow .cdel { grid-area: del; } .crow .cprob { grid-area: prob; }
  .grid2 { grid-template-columns: minmax(0, 1fr); }
  .toast { bottom: 110px; }
}
'''

PAGE_JS = r'''(function () {
  'use strict';
  function $(sel, root) { return (root || document).querySelector(sel); }
  function $$(sel, root) { return Array.prototype.slice.call((root || document).querySelectorAll(sel)); }
  var root = document.documentElement;
  var store = {
    get: function (k) { try { return window.localStorage.getItem(k); } catch (e) { return null; } },
    set: function (k, v) { try { window.localStorage.setItem(k, v); } catch (e) { /* private mode */ } }
  };
  var session = {
    get: function (k) { try { return window.sessionStorage.getItem(k); } catch (e) { return null; } },
    set: function (k, v) { try { window.sessionStorage.setItem(k, v); } catch (e) { /* private mode */ } }
  };

  // ---- top bar ----
  var themeBtn = $('#crm_theme_btn');
  function themeLabel() {
    var t = root.getAttribute('data-crm-theme') === 'light' ? 'light' : 'dark';
    themeBtn.textContent = t === 'light' ? 'Dark' : 'Light';
    themeBtn.setAttribute('aria-label', 'Switch to ' + (t === 'light' ? 'dark' : 'light') + ' mode');
  }
  if (themeBtn) {
    themeLabel();
    themeBtn.addEventListener('click', function () {
      var t = root.getAttribute('data-crm-theme') === 'light' ? 'dark' : 'light';
      root.setAttribute('data-crm-theme', t);
      store.set('crm_theme', t);
      themeLabel();
    });
  }
  var host = $('#crm_host');
  if (host) { host.textContent = '\u00b7 ' + window.location.hostname; }
  var hostLink = $('#crm_host_link');
  if (hostLink) { hostLink.href = window.location.protocol + '//' + window.location.hostname + ':9090/'; }
  var ver = $('#version_label');
  if (ver && typeof VERSION !== 'undefined') { ver.textContent = 'Kiosk ' + VERSION; }

  var toastTimer = null;
  function toast(text, bad) {
    var el = $('#crm_toast');
    if (!el) {
      el = document.createElement('div');
      el.id = 'crm_toast';
      el.setAttribute('role', 'status');
      document.body.appendChild(el);
    }
    el.className = 'toast' + (bad ? ' bad' : '');
    el.textContent = text;
    el.hidden = false;
    clearTimeout(toastTimer);
    toastTimer = setTimeout(function () { el.hidden = true; }, 4000);
  }

  // ---- status chips (every page) and check results (config page) ----
  var chips = $('#crm_chips');
  var lastStatus = null;
  function chip(kind, text, href) {
    var el = document.createElement(href ? 'a' : 'span');
    el.className = 'chip' + (kind ? ' ' + kind : '');
    if (href) { el.href = href; el.target = '_blank'; el.rel = 'noopener'; }
    var dot = document.createElement('i');
    el.appendChild(dot);
    el.appendChild(document.createTextNode(text));
    return el;
  }
  function drawChips(d) {
    if (!chips) { return; }
    chips.textContent = '';
    var checks = d.checks || [];
    var down = checks.filter(function (c) { return c.state === 'down'; });
    if (!d.total) {
      chips.appendChild(chip('', 'No checks yet'));
    } else if (down.length) {
      var names = down[0].name + (down.length > 1 ? ' and ' + (down.length - 1) + ' more' : '');
      chips.appendChild(chip('bad', d.up + ' of ' + d.total + ' up \u00b7 ' + names + ' down'));
    } else {
      chips.appendChild(chip(d.up === d.total ? 'ok' : '', d.up + ' of ' + d.total + ' up'));
    }
    var health = d.health || [];
    chips.appendChild(health.length ? chip('warn', health.join(' \u00b7 ')) : chip('ok', 'Display OK'));
    if (d.latest && d.repo) {
      chips.appendChild(chip('warn', 'Update: v' + d.latest, 'https://github.com/' + d.repo + '#install'));
    } else if (d.version) {
      chips.appendChild(chip('', 'v' + d.version));
    }
  }
  function loadStatus() {
    if (!window.fetch) { return; }
    fetch('/status.json', { cache: 'no-store' }).then(function (r) { return r.json(); }).then(function (d) {
      lastStatus = d;
      drawChips(d);
      drawResults();
    }).catch(function () { /* the kiosk is restarting */ });
  }
  loadStatus();
  setInterval(loadStatus, 10000);

  // ---- device actions ----
  $$('[data-maint]').forEach(function (btn) {
    btn.addEventListener('click', function () {
      var ask = btn.getAttribute('data-confirm');
      if (ask && !window.confirm(ask)) { return; }
      leaving = true;
      maint_action(btn.getAttribute('data-maint'));
    });
  });
  $$('[data-reload]').forEach(function (btn) {
    btn.addEventListener('click', function () {
      fetch('/maintenance?action=' + encodeURIComponent('Reload Page'), { cache: 'no-store' }).then(function (r) {
        toast(r.ok ? 'Reloading the page on the Car Thing' : 'Couldn\u2019t reload the page', !r.ok);
      }).catch(function () { toast('Couldn\u2019t reach the Car Thing', true); });
    });
  });

  // ---- settings form ----
  var form = $('#crm_form');
  var leaving = false;
  if (!form) { return; }

  // tabs
  var tabButtons = $$('.tabs [role="tab"]');
  function showTab(id) {
    var found = false;
    tabButtons.forEach(function (b) {
      var on = b.getAttribute('data-tab') === id;
      found = found || on;
      b.setAttribute('aria-selected', on ? 'true' : 'false');
      b.tabIndex = on ? 0 : -1;
    });
    if (!found) { return false; }
    $$('.panel', form).forEach(function (p) { p.hidden = p.getAttribute('data-tab') !== id; });
    session.set('crm_tab', id);
    return true;
  }
  tabButtons.forEach(function (b, i) {
    b.addEventListener('click', function () { showTab(b.getAttribute('data-tab')); });
    b.addEventListener('keydown', function (ev) {
      var step = ev.key === 'ArrowRight' ? 1 : ev.key === 'ArrowLeft' ? -1 : 0;
      if (!step) { return; }
      var next = tabButtons[(i + step + tabButtons.length) % tabButtons.length];
      showTab(next.getAttribute('data-tab'));
      next.focus();
      ev.preventDefault();
    });
  });
  var wanted = (window.location.hash || '').replace('#', '') || session.get('crm_tab');
  if (!wanted || !showTab(wanted)) { showTab(tabButtons.length ? tabButtons[0].getAttribute('data-tab') : ''); }

  // a field's current value, by name
  function valueOf(name) {
    var els = form.elements[name];
    if (!els) { return null; }
    if (els.length !== undefined && !els.tagName) {
      for (var i = 0; i < els.length; i++) { if (els[i].checked) { return els[i].value; } }
      return '';
    }
    if (els.type === 'checkbox') { return els.checked ? 'on' : ''; }
    return els.value;
  }

  // dim settings that only apply in another mode
  function syncDeps() {
    $$('[data-dep]').forEach(function (el) {
      var dep = el.getAttribute('data-dep');
      var m = dep.match(/^([\w]+)(!=|=)?(.*)$/);
      if (!m) { return; }
      var v = valueOf(m[1]);
      var on;
      if (!m[2]) { on = v === 'on'; } else {
        var hit = m[3].split('|').indexOf(v) >= 0;
        on = m[2] === '=' ? hit : !hit;
      }
      el.classList.toggle('off', !on);
    });
  }

  // slider readouts
  function fmt(input) {
    var v = parseFloat(input.value);
    var kind = input.getAttribute('data-fmt');
    if (kind === 'pct') { return v <= 0 ? 'Off' : Math.round(v / 255 * 100) + '%'; }
    if (kind === 'x') { return v.toFixed(1) + '\u00d7'; }
    return String(v) + (input.getAttribute('data-unit') ? ' ' + input.getAttribute('data-unit') : '');
  }
  function syncOutputs() {
    $$('input[type="range"][data-fmt]', form).forEach(function (input) {
      var out = input.parentNode.querySelector('output');
      if (out) { out.textContent = fmt(input); }
    });
  }
  $$('.stepper', form).forEach(function (box) {
    var input = box.querySelector('input');
    $$('button', box).forEach(function (b) {
      b.addEventListener('click', function () {
        if (b.getAttribute('data-step') === '1') { input.stepUp(); } else { input.stepDown(); }
        input.dispatchEvent(new Event('input', { bubbles: true }));
      });
    });
  });
  $$('.reveal', form).forEach(function (b) {
    b.addEventListener('click', function () {
      var input = document.getElementById(b.getAttribute('aria-controls'));
      var show = input.type === 'password';
      input.type = show ? 'text' : 'password';
      b.textContent = show ? 'Hide' : 'Show';
    });
  });

  // ---- status checks ----
  var checkBox = $('#crm_checks');
  var addBtn = $('#crm_add_check');
  function checkKind(addr) {
    if (/^https?:\/\//i.test(addr)) { return 'Web'; }
    if (/^\[.+\]:\d+$/.test(addr) || (addr.split(':').length === 2)) { return 'Port'; }
    return 'Ping';
  }
  function checkProblem(name, addr) {
    if (!addr) { return name ? 'Add an address, or remove the check' : ''; }
    if (/^https?:\/\//i.test(addr)) { return /\s/.test(addr) ? 'No spaces in the address' : ''; }
    var guess = addr.match(/^(https?)\/\/?(.+)$/i) || addr.match(/^(https?):\/?([^/].*)$/i);
    if (guess) { return 'The address needs ' + guess[1].toLowerCase() + '://. Did you mean ' + guess[1].toLowerCase() + '://' + guess[2] + '?'; }
    if (/\s/.test(addr)) { return 'No spaces in the address'; }
    var host = addr, port = null, m = addr.match(/^\[(.+)\]:(.*)$/);
    if (m) { host = m[1]; port = m[2]; } else if (addr.split(':').length === 2) { host = addr.split(':')[0]; port = addr.split(':')[1]; }
    if (port !== null && !(/^\d+$/.test(port) && +port > 0 && +port < 65536)) { return 'The port must be a number from 1 to 65535'; }
    host = host.replace(/^\[|\]$/g, '');
    if (!host || host.charAt(0) === '-' || !/^[A-Za-z0-9.\-_:]+$/.test(host)) { return 'Use an IP address, a hostname, host:port, or an http:// or https:// address'; }
    return '';
  }
  function composeRow(row, write) {
    var nameBox = row.querySelector('.cname'), addrBox = row.querySelector('.caddr');
    var name = nameBox.value.replace(/=/g, '').trim();
    var addr = addrBox.value.trim();
    var hidden = row.querySelector('input[name]');
    var edited = nameBox.value !== nameBox.defaultValue || addrBox.value !== addrBox.defaultValue;
    if (write) {
      // an untouched row keeps its saved text exactly, so it never counts as a change
      hidden.value = edited ? (addr ? (name ? name + ' = ' + addr : addr) : (name ? name + ' =' : '')) : hidden.defaultValue;
    }
    var problem = checkProblem(name, addr);
    var prob = row.querySelector('.cprob');
    prob.textContent = problem ? (name || 'This check') + ' is skipped: ' + problem : '';
    prob.hidden = !problem;
    row.classList.toggle('bad', !!problem);
    row.querySelector('.ckind').textContent = !addr ? '\u2014' : problem ? '?' : checkKind(addr);
  }
  function drawResults() {
    if (!checkBox) { return; }
    var byN = {};
    ((lastStatus && lastStatus.checks) || []).forEach(function (c) { if (c.n) { byN[c.n] = c; } });
    $$('.crow', checkBox).forEach(function (row) {
      var hidden = row.querySelector('input[name]');
      var res = row.querySelector('.cres'), dot = row.querySelector('.dot');
      var state = '', text = '';
      if (row.classList.contains('bad')) { state = 'bad'; text = 'Skipped'; }
      else if (!hidden.value.trim()) { text = ''; }
      else if (hidden.value !== hidden.defaultValue) { text = 'Not saved yet'; }
      else if (byN[row.getAttribute('data-n')]) {
        var c = byN[row.getAttribute('data-n')];
        state = c.state === 'pending' ? '' : c.state;
        text = c.state === 'down' && c.for_s >= 60 ? c.detail + ' \u00b7 ' + Math.round(c.for_s / 60) + ' min' : c.detail;
      } else if (lastStatus) { text = 'Checking\u2026'; }
      res.className = 'cres' + (state ? ' ' + state : '');
      res.textContent = text;
      res.title = text;
      dot.className = 'dot' + (state ? ' ' + state : '');
    });
  }
  function syncCheckRows(fromValues) {
    if (!checkBox) { return; }
    var rows = $$('.crow', checkBox);
    if (fromValues) {
      rows.forEach(function (row) { row.hidden = !row.querySelector('input[name]').value.trim(); });
      if (!rows.some(function (r) { return !r.hidden; }) && rows.length) { rows[0].hidden = false; }
    }
    rows.forEach(function (row) { composeRow(row, false); });
    var used = rows.filter(function (r) { return r.querySelector('input[name]').value.trim(); }).length;
    var count = $('#crm_check_count');
    if (count) { count.textContent = used + ' of ' + rows.length + ' used'; }
    var free = rows.filter(function (r) { return r.hidden; }).length;
    if (addBtn) {
      addBtn.disabled = !free;
      addBtn.textContent = free ? '+ Add check' : 'All ' + rows.length + ' checks used';
    }
    drawResults();
  }
  if (checkBox) {
    checkBox.addEventListener('input', function (ev) {
      var row = ev.target.closest('.crow');
      if (row) { composeRow(row, true); }
    });
    checkBox.addEventListener('click', function (ev) {
      var del = ev.target.closest('.cdel');
      if (!del) { return; }
      var row = del.closest('.crow');
      row.querySelector('.cname').value = '';
      row.querySelector('.caddr').value = '';
      composeRow(row, true);
      row.querySelector('input[name]').value = '';
      var visible = $$('.crow', checkBox).filter(function (r) { return !r.hidden; });
      if (visible.length > 1) { row.hidden = true; }
      changed();
    });
  }
  if (addBtn) {
    addBtn.addEventListener('click', function () {
      var row = $$('.crow', checkBox).filter(function (r) { return r.hidden; })[0];
      if (!row) { return; }
      row.hidden = false;
      row.querySelector('.cname').focus();
      changed();
    });
  }

  // ---- knob wheel preview ----
  var wheel = $('#crm_wheel');
  function siteLabel(url) {
    if (url === 'status') { return 'Status board'; }
    var m = url.match(/^[a-z]+:\/\/([^/:?#]+)/i);
    return m ? m[1] : url;
  }
  function syncWheel() {
    if (!wheel) { return; }
    var home = valueOf('home_page') === 'url' ? (valueOf('url') || '').trim() : 'status';
    var norm = function (u) { return u.replace(/\/+$/, '').toLowerCase(); };
    var seen = {}, items = [];
    seen[norm(home)] = true;
    [1, 2, 3, 4].forEach(function (n) { items.push({ url: (valueOf('site_button_' + n) || '').trim(), n: n }); });
    [1, 2, 3, 4].forEach(function (n) { items.push({ url: (valueOf('wheel_site_' + n) || '').trim(), n: 0 }); });
    wheel.textContent = '';
    var shown = 0;
    items.forEach(function (it) {
      if (!it.url || seen[norm(it.url)] || shown >= 8) { return; }
      seen[norm(it.url)] = true;
      shown++;
      var pill = document.createElement('span');
      pill.className = 'pill' + (it.n ? '' : ' extra');
      if (it.n) { var b = document.createElement('b'); b.textContent = it.n; pill.appendChild(b); }
      pill.appendChild(document.createTextNode(siteLabel(it.url)));
      if (!it.n) { var x = document.createElement('span'); x.className = 'x'; x.textContent = ' \u00b7 wheel only'; pill.appendChild(x); }
      pill.title = it.url;
      wheel.appendChild(pill);
    });
    if (!shown) {
      var none = document.createElement('span');
      none.className = 'hint';
      none.textContent = 'No sites yet: add some above or below.';
      wheel.appendChild(none);
    }
  }

  // ---- unsaved changes ----
  function isChanged(el) {
    if (el.type === 'checkbox' || el.type === 'radio') { return el.checked !== el.defaultChecked; }
    if (el.tagName === 'SELECT') {
      return Array.prototype.some.call(el.options, function (o) { return o.selected !== o.defaultSelected; });
    }
    return el.value !== el.defaultValue;
  }
  function changedFields() {
    var out = [], seen = {};
    $$('[name]', form).forEach(function (el) {
      if (seen[el.name] || !isChanged(el)) { return; }
      seen[el.name] = true;
      out.push(el);
    });
    return out;
  }
  var bar = $('#crm_savebar');
  function changed() {
    syncDeps();
    syncOutputs();
    syncWheel();
    var list = changedFields();
    if (bar) {
      bar.hidden = !list.length;
      $('#crm_dirty_count').textContent = list.length === 1 ? '1 unsaved change' : list.length + ' unsaved changes';
      var groups = [], byTab = {}, total = 0;
      list.forEach(function (el) {
        var panel = el.closest('.panel'), item = el.closest('[data-label]');
        var tab = panel ? panel.getAttribute('data-title') : '';
        var label = item ? item.getAttribute('data-label') : el.name;
        if (!byTab[tab]) { byTab[tab] = []; groups.push(tab); }
        if (byTab[tab].indexOf(label) < 0) { byTab[tab].push(label); total++; }
      });
      var shown = 0, parts = [];
      groups.forEach(function (tab) {
        var labels = byTab[tab].slice(0, Math.max(0, 4 - shown));
        shown += labels.length;
        if (labels.length) { parts.push((tab ? tab + ': ' : '') + labels.join(', ')); }
      });
      $('#crm_dirty_what').textContent = parts.join(' \u00b7 ') + (total > shown ? ' and ' + (total - shown) + ' more' : '');
    }
    drawResults();
  }
  form.addEventListener('input', changed);
  form.addEventListener('change', changed);

  var discard = $('#crm_discard');
  if (discard) {
    discard.addEventListener('click', function () {
      form.reset();
      setTimeout(function () {
        $$('.reveal', form).forEach(function (b) { document.getElementById(b.getAttribute('aria-controls')).type = 'password'; b.textContent = 'Show'; });
        syncCheckRows(true);
        changed();
      }, 0);
    });
  }

  form.addEventListener('submit', function (ev) {
    ev.preventDefault();
    if (checkBox) { $$('.crow', checkBox).forEach(function (row) { composeRow(row, true); }); }
    var bad = $$('[name]', form).filter(function (el) { return el.willValidate && !el.checkValidity(); })[0];
    if (bad) {
      var panel = bad.closest('.panel');
      if (panel) { showTab(panel.getAttribute('data-tab')); }
      bad.reportValidity();
      return;
    }
    var active = tabButtons.filter(function (b) { return b.getAttribute('aria-selected') === 'true'; })[0];
    if (active) { session.set('crm_tab', active.getAttribute('data-tab')); }
    leaving = true;
    $('#crm_save').disabled = true;
    $('#crm_save').textContent = 'Saving\u2026';
    HTMLFormElement.prototype.submit.call(form);
  });
  window.addEventListener('beforeunload', function (ev) {
    if (leaving || !changedFields().length) { return; }
    ev.preventDefault();
    ev.returnValue = '';
  });

  // saved? say so, then tidy the address
  var result = (window.location.search.match(/[?&]result=([^&]+)/) || [])[1];
  if (result) {
    toast(result === 'success' ? 'Settings saved' : 'Save failed: nothing was changed', result !== 'success');
    if (window.history && window.history.replaceState) { window.history.replaceState(null, '', window.location.pathname); }
  }

  syncCheckRows(true);
  changed();
})();
'''

PAGE_METHODS = r'''    # #### RackThing config page

    # tabs -> cards -> fields. '@name' entries are drawn by their own helper. Any schema field not placed
    # here lands in an "Other settings" card, so a save never drops a setting the page didn't draw
    CRM_TABS = [
        ('home', 'Home & Browser', [
            ('Home page', 'What the kiosk starts on, what Button 5 opens, and where it goes back to when nobody has used it for a while. It is left off the knob wheel.',
             ['home_page', 'url']),
            ('Browser', '', ['browser_scale', 'browser_cache_mb', 'swap_mb', 'low_memory', 'buttons_to_page', 'show_devtools_link', 'update_check']),
        ]),
        ('sites', 'Kiosk Sites', [
            ('Buttons', 'What each button on top of the Car Thing opens. Use a full address (http:// or https://), or type <code>status</code> for the status board. An empty button runs its Home Assistant scene instead.',
             ['site_button_1', 'site_button_2', 'site_button_3', 'site_button_4', 'button5_action', 'site_button_5']),
            ('Knob and back button', '', ['knob_action', '@wheel', '@wheel_sites', 'esc_action']),
            ('Going home', '', ['home_return_minutes']),
        ]),
        ('status', 'Status Board', [
            ('Checks', 'Each check is a tile on the status board. Type an IP address or hostname to ping it, add <code>:port</code> to test a port, or a full <code>http://</code> address to load a page.',
             ['@checks']),
            ('Alerts and timing', '', ['alert_banner', 'alert_after', 'alert_wake_night', 'health_warnings', 'status_interval']),
        ]),
        ('screen', 'Screen', [
            ('Screen', '', ['screen_brightness', 'screen_rotate', 'screen_sleep_allow', 'screen_sleep_time']),
            ('Night schedule', 'Dims the screen or turns the backlight off overnight. Any button brightens it again for 2 minutes.',
             ['night_mode', '@night_times', 'night_brightness']),
            ('This config page', '', ['viewer_orientation', 'ui_theme']),
        ]),
        ('vnc', 'VNC', [
            ('VNC server', 'The live screen on this page comes from the Car Thing\'s VNC server.', ['vnc_password']),
        ]),
        ('ha', 'Home Assistant', [
            ('Connection', 'Optional. With a token set, the knob controls the light below and empty buttons run the scenes below.', ['ha_server', 'ha_token']),
            ('Knob', '', ['room_light', 'level_increment', 'esc_scene']),
            ('Buttons', 'Used by a button that has no site on the Kiosk Sites tab.', ['room_scene_1', 'room_scene_2', 'room_scene_3', 'room_scene_4', 'room_scene_5']),
        ]),
    ]
    # label, help (None keeps the schema tooltip as help)
    CRM_TEXT = {
        'home_page': ('Home page', ''),
        'url': ('Home page address', 'Used when the home page is "A web address"'),
        'browser_scale': ('Browser scale', 'Zoom for every page. Below 0.5 pages draw badly.'),
        'browser_cache_mb': ('Browser cache', 'Disk cache, so switching between your sites doesn\'t download everything again. Takes effect after Restart kiosk.'),
        'swap_mb': ('Compressed swap in RAM', 'zram: memory the system can squeeze to about a third of its size. Takes effect after a reboot.'),
        'low_memory': ('Low memory mode', 'For the Car Thing\'s 490 MB: Chromium doesn\'t keep the previous site in memory. Takes effect after Restart kiosk.'),
        'buttons_to_page': ('Also send buttons to the page', 'Off: the buttons and knob only control the kiosk. On: the page gets them as key presses too. Takes effect after Restart kiosk.'),
        'show_devtools_link': ('Show the Browser DevTools link', 'Adds a DevTools page under Logs. Needs the host installed with --keep-devtools.'),
        'update_check': ('Check for RackThing updates', 'Twice a day, asks GitHub for the newest release and shows a note at the top. Nothing about your setup is sent.'),
        'site_button_1': ('Button 1', 'Top edge, far left'),
        'site_button_2': ('Button 2', 'Top edge, second'),
        'site_button_3': ('Button 3', 'Top edge, third'),
        'site_button_4': ('Button 4', 'Top edge, fourth'),
        'button5_action': ('Button 5', 'Top edge, by the knob'),
        'site_button_5': ('Button 5 site', 'Used when Button 5 is set to "A site"'),
        'knob_action': ('Turning the knob', 'Turn to show the wheel of sites, press to open one. Ignored while Home Assistant is set up (the knob controls its light).'),
        'esc_action': ('Back button', 'Next to the knob. It also closes the wheel and dismisses an alert.'),
        'home_return_minutes': ('Return to the home page after', 'When nobody has used the Car Thing for this long. 0 means never.'),
        'alert_banner': ('Alert banner', 'Red banner on the Car Thing when a check fails. The back button dismisses it.'),
        'alert_after': ('Alert after', 'Failed checks in a row before the banner shows, so one dropped ping doesn\'t alert.'),
        'alert_wake_night': ('Alerts wake the screen at night', 'During the night schedule, an alert brings the screen back to normal brightness.'),
        'health_warnings': ('Display health warnings', 'Warn on screen when the Car Thing runs low on memory, and reload a page that stops responding.'),
        'status_interval': ('Check every', 'How often each check runs, 15 to 300 seconds.'),
        'screen_brightness': ('Brightness', '0% turns the backlight off.'),
        'screen_rotate': ('Rotation', 'Clockwise gives a landscape picture in the rack mount.'),
        'screen_sleep_allow': ('Let the screen sleep', 'Off keeps it on all the time, which suits a rack display.'),
        'screen_sleep_time': ('Sleep after', 'Used when "Let the screen sleep" is on.'),
        'night_mode': ('At night', ''),
        'night_brightness': ('Night brightness', 'Used with Dim.'),
        'viewer_orientation': ('Live screen shape', 'Auto follows Rotation.'),
        'ui_theme': ('Default theme', 'The Light/Dark button at the top changes it just for your browser.'),
        'vnc_password': ('VNC password', 'Change it if other people can reach your network.'),
        'ha_server': ('Address', 'Including the port, like http://homeassistant.lan:8123'),
        'ha_token': ('Long-lived access token', 'From your Home Assistant profile, under Security.'),
        'room_light': ('Light', 'The light entity the knob dims, like light.office'),
        'level_increment': ('Step per click', 'How much each knob click changes the brightness.'),
        'esc_scene': ('Back button scene', 'Scene, automation or script, used when the back button is set to "Home Assistant scene".'),
        'room_scene_1': ('Button 1', ''), 'room_scene_2': ('Button 2', ''), 'room_scene_3': ('Button 3', ''),
        'room_scene_4': ('Button 4', ''), 'room_scene_5': ('Button 5', ''),
    }
    CRM_CHOICES = {
        'home_page': {'status': ('Status board', 'The built-in board of your checks'), 'url': ('A web address', 'Homepage, Grafana, Home Assistant\u2026')},
        'button5_action': {'home': 'Home page', 'site': 'A site'},
        'knob_action': {'wheel': 'Site wheel', 'none': 'Nothing'},
        'esc_action': {'browser': 'Browser back', 'ha': 'Home Assistant scene'},
        'screen_rotate': {'None': 'None', 'CW': 'Clockwise', 'CCW': 'Counter-clockwise', 'UD': 'Upside down'},
        'night_mode': {'none': 'Off', 'dim': 'Dim', 'dark': 'Backlight off'},
        'viewer_orientation': {'auto': 'Auto', 'landscape': 'Landscape', 'portrait': 'Portrait'},
        'ui_theme': {'dark': 'Dark', 'light': 'Light'},
    }
    CRM_KIND = {'home_page': 'cards', 'viewer_orientation': 'dropdown', 'alert_after': 'stepper',
                'status_interval': 'number', 'home_return_minutes': 'number', 'screen_sleep_time': 'number',
                'vnc_password': 'secret', 'ha_token': 'secret'}
    CRM_UNIT = {'browser_cache_mb': 'MB', 'swap_mb': 'MB', 'status_interval': 'seconds', 'home_return_minutes': 'minutes',
                'screen_sleep_time': 'minutes', 'alert_after': 'in a row'}
    CRM_FMT = {'screen_brightness': 'pct', 'night_brightness': 'pct', 'browser_scale': 'x'}
    CRM_WIDE = {'url', 'site_button_5', 'ha_server', 'ha_token', 'vnc_password'}
    # shown dimmed unless: name=value|value, name!=value, or name (a switch that is on)
    CRM_DEP = {'url': 'home_page=url', 'site_button_5': 'button5_action=site', 'screen_sleep_time': 'screen_sleep_allow',
               '@night_times': 'night_mode!=none', 'night_brightness': 'night_mode=dim', '@wheel': 'knob_action=wheel',
               '@wheel_sites': 'knob_action=wheel', 'alert_after': 'alert_banner', 'alert_wake_night': 'alert_banner',
               'esc_scene': 'esc_action=ha'}
    CRM_LOGS = ['Kiosk', 'Browser Process', 'Backlight', 'USBGadget', 'VNC', 'Websockify', 'Running Processes']
    CRM_LOG_NAMES = {'Browser Process': 'Browser', 'USBGadget': 'USB gadget', 'Running Processes': 'Processes'}

    @staticmethod
    def crm_e(value) -> str:
        return html.escape(str(value), quote=True)

    def crm_cfg(self, key: str, default=None):
        try:
            return self.config.get(key)
        except KeyError:
            return default

    def crm_theme_default(self) -> str:
        return 'light' if self.crm_cfg('ui_theme', 'dark') == 'light' else 'dark'

    def crm_schema(self) -> dict:
        from config_schema import CONFIG_SCHEMA  # pylint: disable=import-outside-toplevel
        params, order = {}, []
        for category in CONFIG_SCHEMA:
            for param in category['parameters']:
                params[param['name']] = dict(param, category=category['label'])
                order.append(param['name'])
        return {'params': params, 'order': order}

    def crm_value(self, param: dict):
        value = self.crm_cfg(param['name'], param.get('default'))
        return param.get('default') if value is None else value

    @staticmethod
    def crm_fmt(fmt: str, unit: str, value) -> str:
        try:
            number = float(value)
        except (TypeError, ValueError):
            return str(value)
        if fmt == 'pct':
            return 'Off' if number <= 0 else f'{round(number / 255 * 100)}%'
        if fmt == 'x':
            return f'{number:.1f}\u00d7'
        shown = str(int(number)) if number == int(number) else str(number)
        return f'{shown} {unit}'.strip()

    def crm_dep_attr(self, key: str) -> str:
        dep = self.CRM_DEP.get(key)
        return f' data-dep="{self.crm_e(dep)}"' if dep else ''

    def crm_text(self, param: dict) -> tuple:
        label, help_text = self.CRM_TEXT.get(param['name'], (None, None))
        if label is None:
            label = param.get('label', param['name'])
        if help_text is None:
            help_text = param.get('tooltip', '')
        return label, help_text

    def crm_control(self, param: dict) -> str:
        e = self.crm_e
        name, ptype = param['name'], param.get('type')
        fid = f'f_{name}'
        value = self.crm_value(param)
        kind = self.CRM_KIND.get(name, '')
        if ptype == 'bool':
            checked = ' checked' if value else ''
            return f'<label class="sw"><input type="checkbox" role="switch" id="{fid}" name="{e(name)}"{checked}><span></span></label>'
        if ptype == 'select':
            options = param.get('select_values', {})
            shown = self.CRM_CHOICES.get(name, {})
            current = str(value)
            if current not in options:  # a value from an older version: fall back so the save still has one
                current = str(param.get('default')) if str(param.get('default')) in options else next(iter(options), '')
            if kind == 'cards':
                out = ['<div class="choices" role="radiogroup">']
                for key in options:
                    title, desc = shown.get(key, (options[key], ''))
                    checked = ' checked' if key == current else ''
                    out.append(f'<label class="choice"><input type="radio" name="{e(name)}" value="{e(key)}"{checked}>'
                               f'<span class="ct">{e(title)}</span><span class="cd">{e(desc)}</span></label>')
                return ''.join(out) + '</div>'
            if kind == 'dropdown' or len(options) > 4:
                out = [f'<select class="sel" id="{fid}" name="{e(name)}">']
                for key, text_value in options.items():
                    selected = ' selected' if key == current else ''
                    out.append(f'<option value="{e(key)}"{selected}>{e(shown.get(key, text_value))}</option>')
                return ''.join(out) + '</select>'
            out = [f'<div class="seg" role="radiogroup" aria-labelledby="l_{name}">']
            for key, text_value in options.items():
                checked = ' checked' if key == current else ''
                out.append(f'<label><input type="radio" name="{e(name)}" value="{e(key)}"{checked}><span>{e(shown.get(key, text_value))}</span></label>')
            return ''.join(out) + '</div>'
        if ptype in ('int', 'float'):
            rules = param.get('validation', {})
            lo, hi, step = rules.get('min'), rules.get('max'), rules.get('step', 1)
            try:
                number = float(value)
            except (TypeError, ValueError):
                number = float(param.get('default') or 0)
            if lo is not None:
                number = max(float(lo), number)
            if hi is not None:
                number = min(float(hi), number)
            shown_value = str(int(number)) if ptype == 'int' else f'{number:g}'  # as the browser writes it, so it isn't a change
            try:  # a saved value off the slider's grid would be moved (range) or refused (number): keep it as saved
                if lo is not None and abs(((number - float(lo)) / float(step)) - round((number - float(lo)) / float(step))) > 1e-9:
                    step = 1 if ptype == 'int' else 'any'
            except (TypeError, ValueError, ZeroDivisionError):
                step = 1 if ptype == 'int' else 'any'
            limits = (f' min="{e(lo)}"' if lo is not None else '') + (f' max="{e(hi)}"' if hi is not None else '')
            unit = self.CRM_UNIT.get(name, '')
            if kind == 'stepper':
                return (f'<div class="stepper"><button type="button" data-step="-1" aria-label="Less">\u2212</button>'
                        f'<input type="number" id="{fid}" name="{e(name)}" value="{e(shown_value)}"{limits} step="{e(step)}">'
                        f'<button type="button" data-step="1" aria-label="More">+</button></div><span class="unit">{e(unit)}</span>')
            if kind == 'number' or param.get('variant') != 'slider':
                return (f'<div class="num"><input type="number" id="{fid}" name="{e(name)}" value="{e(shown_value)}"{limits} step="{e(step)}">'
                        f'<span class="unit">{e(unit)}</span></div>')
            fmt = self.CRM_FMT.get(name, 'unit')
            return (f'<div class="slide"><input type="range" id="{fid}" name="{e(name)}" value="{e(shown_value)}"{limits} step="{e(step)}"'
                    f' data-fmt="{fmt}" data-unit="{e(unit)}"><output for="{fid}">{e(self.crm_fmt(fmt, unit, number))}</output></div>')
        text_value = '' if value is None else str(value)
        if kind == 'secret':
            return (f'<div class="secret"><input type="password" id="{fid}" name="{e(name)}" value="{e(text_value)}" autocomplete="off" spellcheck="false">'
                    f'<button type="button" class="btn reveal" aria-controls="{fid}">Show</button></div>')
        placeholder = 'http://\u2026' if name.startswith(('site_button_', 'wheel_site_')) or name == 'url' else ''
        return (f'<input type="text" class="txt" id="{fid}" name="{e(name)}" value="{e(text_value)}" spellcheck="false"'
                + (f' placeholder="{placeholder}"' if placeholder else '') + '>')

    def crm_row(self, param: dict) -> str:
        e = self.crm_e
        name = param['name']
        label, help_text = self.crm_text(param)
        control = self.crm_control(param)
        label_for = '' if param.get('type') == 'select' and self.CRM_KIND.get(name) != 'dropdown' else f' for="f_{name}"'
        help_html = f'<div class="help">{e(help_text)}</div>' if help_text else ''
        if name.startswith('site_button_') and name != 'site_button_5' or name == 'button5_action':
            number = '5' if name == 'button5_action' else name[-1]
            return (f'<div class="row siterow" data-label="{e(label)}"{self.crm_dep_attr(name)}><div class="rl">{self.crm_glyph(number)}'
                    f'<div><label class="rt" id="l_{name}"{label_for}>{e(label)}</label>{help_html}</div></div><div class="rc">{control}</div></div>')
        if self.CRM_KIND.get(name) == 'cards':  # big choices: full width, the card title names them
            control = control.replace('role="radiogroup">', f'role="radiogroup" aria-label="{e(label)}">', 1)
            return f'<div class="row wide" data-label="{e(label)}"{self.crm_dep_attr(name)}><div class="rc">{control}</div></div>'
        wide = ' wide' if name in self.CRM_WIDE else ''
        return (f'<div class="row{wide}" data-label="{e(label)}"{self.crm_dep_attr(name)}><div class="rl">'
                f'<label class="rt" id="l_{name}"{label_for}>{e(label)}</label>{help_html}</div><div class="rc">{control}</div></div>')

    @staticmethod
    def crm_glyph(number: str) -> str:
        on, off = 'var(--accent)', '#4a5562'
        keys = [(6, 5), (13.5, 5), (21, 5), (28.5, 5), (36, 4.4)]
        bars = ''.join(f'<rect x="{x}" y="{4.5 if i == 4 else 3}" width="{w}" height="{1.5 if i == 4 else 3}" rx="{0.75 if i == 4 else 1}" fill="{on if str(i + 1) == number else off}"/>' for i, (x, w) in enumerate(keys))
        return ('<svg class="glyph" width="52" height="30" viewBox="0 0 52 30" aria-hidden="true">'
                '<rect x="2" y="7" width="40" height="21" rx="3" fill="#2a323c" stroke="#47515d"/>'
                '<rect x="4" y="9" width="28" height="17" rx="1.5" fill="#0a0f14"/>'
                '<circle cx="43" cy="14" r="7" fill="#1b2128" stroke="#55606c"/>' + bars + '</svg>')

    def crm_special(self, key: str, schema: dict, used: set) -> str:
        e = self.crm_e
        params = schema['params']
        if key == '@wheel':
            return (f'<div class="wheel"{self.crm_dep_attr(key)}><div class="wl">The wheel, in order (the home page is left off)</div>'
                    '<div class="pills" id="crm_wheel"></div></div>')
        if key == '@wheel_sites':
            names = [f'wheel_site_{n}' for n in range(1, 5) if f'wheel_site_{n}' in params]
            used.update(names)
            inputs = ''.join(self.crm_control(params[n]).replace('<input ', f'<input aria-label="Wheel-only site {n[-1]}" ', 1) for n in names)
            return (f'<div class="row wide" data-label="Wheel-only sites"{self.crm_dep_attr(key)}><div class="rl"><span class="rt">Wheel-only sites</span>'
                    '<div class="help">Extra sites for the wheel that aren\'t on a button. The wheel shows up to 8.</div></div>'
                    f'<div class="rc"><div class="grid2">{inputs}</div></div></div>')
        if key == '@night_times':
            names = [n for n in ('night_start', 'night_end') if n in params]
            used.update(names)
            boxes = []
            for n in names:
                value = str(self.crm_value(params[n]) or '')
                label = 'Night starts' if n == 'night_start' else 'Night ends'
                boxes.append(f'<input type="text" class="time" id="f_{n}" name="{n}" value="{e(value)}" aria-label="{label}" inputmode="numeric"'
                             ' maxlength="5" pattern="([01]?[0-9]|2[0-3]):[0-5][0-9]" placeholder="22:00" title="24-hour time, like 22:00">')
            return (f'<div class="row" data-label="Night times"{self.crm_dep_attr(key)}><div class="rl"><span class="rt">From</span>'
                    '<div class="help">24-hour time</div></div><div class="rc">' + '<span class="unit">to</span>'.join(boxes) + '</div></div>')
        if key == '@checks':
            return self.crm_checks(schema, used)
        return ''

    def crm_checks(self, schema: dict, used: set) -> str:
        e = self.crm_e
        names = [n for n in schema['order'] if n.startswith('status_check_')]
        used.update(names)
        rows = []
        for i, name in enumerate(names, 1):
            raw = str(self.crm_value(schema['params'][name]) or '').strip()
            label, sep, target = raw.partition('=')
            label, target = (label.strip(), target.strip()) if sep else ('', raw)
            hidden = '' if raw else ' hidden'
            rows.append(
                f'<div class="crow" data-n="{i}" data-label="Check {i}"{hidden}><span class="dot" aria-hidden="true"></span>'
                f'<input type="text" class="txt cname" value="{e(label)}" maxlength="40" placeholder="Name" aria-label="Check {i} name" spellcheck="false">'
                f'<input type="text" class="txt caddr" value="{e(target)}" placeholder="IP, hostname, host:port or http://\u2026" aria-label="Check {i} address" spellcheck="false">'
                '<span class="ckind">\u2014</span><span class="cres"></span>'
                f'<button type="button" class="cdel" aria-label="Remove check {i}">\u00d7</button>'
                f'<input type="text" name="{e(name)}" value="{e(raw)}" hidden><div class="cprob" hidden></div></div>')
        return ('<div class="chead" aria-hidden="true"><span></span><span>Name</span><span>Address</span><span>Type</span><span>Last result</span><span></span></div>'
                f'<div id="crm_checks" data-max="{len(names)}">' + ''.join(rows) + '</div>'
                '<button type="button" class="add" id="crm_add_check">+ Add check</button>')

    def crm_form(self) -> tuple:
        """The settings tabs and their panels, from the schema"""
        e = self.crm_e
        schema = self.crm_schema()
        params, used = schema['params'], set()
        tabs = [list(t) for t in self.CRM_TABS]
        for tab in tabs:
            tab[2] = [list(card) for card in tab[2]]
        placed = {f for tab in tabs for card in tab[2] for f in card[2] if not f.startswith('@')}
        placed |= {f'wheel_site_{n}' for n in range(1, 5)} | {'night_start', 'night_end'}
        placed |= {n for n in params if n.startswith('status_check_')}
        leftovers = [n for n in schema['order'] if n not in placed]
        if leftovers:
            tabs[-1][2].append(['Other settings', '', leftovers])
        has_ha = bool(str(self.crm_cfg('ha_token', '') or '').strip())
        nav, panels = [], []
        for index, (tab_id, title, cards) in enumerate(tabs):
            off = '<span class="off">off</span>' if tab_id == 'ha' and not has_ha else ''
            selected = 'true' if index == 0 else 'false'
            nav.append(f'<button type="button" role="tab" id="t_{tab_id}" data-tab="{tab_id}" aria-controls="p_{tab_id}" aria-selected="{selected}">{e(title)}{off}</button>')
            body = []
            for card_title, desc, fields in cards:
                rows = []
                for field in fields:
                    if field.startswith('@'):
                        rows.append(self.crm_special(field, schema, used))
                    elif field in params and field not in used:
                        used.add(field)
                        rows.append(self.crm_row(params[field]))
                if not any(rows):
                    continue
                count = '<span class="hint" id="crm_check_count"></span>' if '@checks' in fields else ''
                desc_html = f'<p class="desc">{desc}</p>' if desc else ''
                body.append(f'<section class="card"><div class="ch"><h2>{e(card_title)}</h2>{count}</div>{desc_html}{"".join(rows)}</section>')
            hidden = '' if index == 0 else ' hidden'
            panels.append(f'<div class="panel" role="tabpanel" id="p_{tab_id}" data-tab="{tab_id}" data-title="{e(title)}" aria-labelledby="t_{tab_id}"{hidden}>{"".join(body)}</div>')
        # anything still not drawn (shouldn't happen) is kept as-is so a save doesn't reset it
        for name in schema['order']:
            if name not in used:
                value = self.crm_value(params[name])
                if params[name].get('type') == 'bool':
                    if value:
                        panels.append(f'<input type="hidden" name="{e(name)}" value="on">')
                else:
                    panels.append(f'<input type="hidden" name="{e(name)}" value="{e(value)}">')
        return '<nav class="tabs" role="tablist" aria-label="Settings">' + ''.join(nav) + '</nav>', ''.join(panels)

    def crm_device(self) -> str:
        """The Car Thing: live screen with its buttons, then device actions and logs"""
        e = self.crm_e
        orientation = self.crm_cfg('viewer_orientation', 'auto')
        landscape = orientation == 'landscape' or (orientation == 'auto' and self.crm_cfg('screen_rotate', 'None') in ('CW', 'CCW'))
        sites = {n: str(self.crm_cfg(f'site_button_{n}', '') or '') for n in '12345'}
        if str(self.crm_cfg('button5_action', 'home')) != 'site':
            sites['5'] = 'Home page'
        keys = [('1', '1'), ('2', '2'), ('3', '3'), ('4', '4'), ('5', 'm')]
        if landscape:
            buttons = ''.join(f'<button type="button" class="dv key k{n}" onclick="simulate_key(\'{key}\')" title="{e(sites[n] or "No site set")}"'
                              f' aria-label="Button {n}">{n}</button>' for n, key in keys)
            screen = ('<div class="device"><div class="dbody"></div><div class="dscreen" id="vnc_client_screen"></div>' + buttons +
                      '<button type="button" class="dv knob" onclick="simulate_key(\'ENTER\')" title="Press the knob" aria-label="Press the knob"></button>'
                      '<button type="button" class="dv back" onclick="simulate_key(\'ESC\')" title="Back button" aria-label="Back button"></button></div>')
            hint = 'Click a button to press it'
            numbers = ''
        else:
            screen = '<div class="pscreen" id="vnc_client_screen"></div>'
            hint = ''
            numbers = ''.join(f'<button type="button" class="btn" onclick="simulate_key(\'{key}\')" title="{e(sites[n] or "No site set")}">{n}</button>' for n, key in keys)
        keys_row = (numbers +
                    '<button type="button" class="btn" onclick="simulate_key(\'LEFT\')" aria-label="Turn the knob left">\u21ba Left</button>'
                    '<button type="button" class="btn" onclick="simulate_key(\'ENTER\')">Press knob</button>'
                    '<button type="button" class="btn" onclick="simulate_key(\'RIGHT\')" aria-label="Turn the knob right">Right \u21bb</button>'
                    '<button type="button" class="btn" onclick="simulate_key(\'ESC\')">Back</button>')
        live = (f'<section class="card"><div class="ch"><h2>Live screen</h2><span class="hint">{hint}</span></div>{screen}'
                f'<div class="devkeys">{keys_row}</div></section>')
        actions = ('<section class="card"><h2>Device</h2><div class="actions">'
                   '<button type="button" class="btn" data-reload>Reload page</button>'
                   '<button type="button" class="btn" data-maint="Restart Kiosk Service">Restart kiosk</button>'
                   '<button type="button" class="btn" data-maint="Clear Browser Data" data-confirm="Clear the browser\'s cookies and cache? Sites that need a sign-in will ask again.">Clear browser data</button>'
                   '<a class="btn" id="crm_host_link" href="#" target="_blank" rel="noopener">Host maintenance \u2197</a></div>'
                   '<div class="reboot"><div><div class="rt">Reboot the Car Thing</div><div class="help">Asks first. Back in about a minute.</div></div>'
                   '<button type="button" class="btn danger" data-maint="Reboot Superbird" data-confirm="Reboot the Car Thing now? It is back in about a minute.">Reboot\u2026</button></div></section>')
        return live + actions + f'<section class="card"><h2>Logs</h2>{self.render_pagelinks()}</section>'

    def render_pagelinks(self, current: str = '') -> str:
        """Links to each log (and the DevTools page when it's turned on)"""
        links = []
        for svc in self.CRM_LOGS:
            here = ' aria-current="page"' if svc == current else ''
            links.append(f'<a href="/logs?{urlencode({"service": svc})}"{here}>{html.escape(self.CRM_LOG_NAMES.get(svc, svc))}</a>')
        if self.crm_cfg('show_devtools_link', False):
            here = ' aria-current="page"' if current == '/devtools' else ''
            links.append(f'<a href="/devtools"{here}>Browser DevTools</a>')
        return '<div class="loglinks">' + ''.join(links) + '</div>'

    def render_full_page(self, body_content: str, entrypoint: str = '') -> str:
        """The page frame: top bar, content, footer, the stock overlay and scripts"""
        if entrypoint == '':
            entrypoint = 'console.log("No entrypoint specified");'
        theme = self.crm_theme_default()
        head = ('<!DOCTYPE html><html lang="en"><head><meta charset="utf-8">'
                '<meta name="viewport" content="width=device-width,initial-scale=1"><title>RackThing</title>'
                '<link rel="icon" href="/favicon.ico"><link rel="stylesheet" href="/style.css" type="text/css">'
                '<script>(function(){var t="' + theme + '";try{var s=localStorage.getItem("crm_theme");if(s==="dark"||s==="light"){t=s;}}catch(e){}'
                'document.documentElement.setAttribute("data-crm-theme",t);})();</script></head><body>')
        top = ('<header class="top"><a class="brand" href="/">'
               '<svg width="34" height="22" viewBox="0 0 34 22" aria-hidden="true"><rect x="1" y="3" width="28" height="17" rx="3" fill="#2a323c" stroke="#47515d"/>'
               '<rect x="3" y="5" width="20" height="13" rx="1.5" fill="#0a0f14"/><circle cx="5.5" cy="8" r="1.4" fill="#3fb68b"/>'
               '<circle cx="9" cy="8" r="1.4" fill="#3fb68b"/><circle cx="28" cy="8" r="5" fill="#1b2128" stroke="#55606c"/></svg>'
               '<b>Rack<span>Thing</span></b></a><span class="host" id="crm_host"></span><div class="chips" id="crm_chips" aria-live="polite"></div>'
               '<div class="grow"></div><a class="toplink" href="/status" target="_blank" rel="noopener">Status board \u2197</a>'
               '<button type="button" class="btn" id="crm_theme_btn">Light</button></header><h1 id="device_name">Device:</h1>')
        foot = (f'<footer class="foot">RackThing {html.escape(RACKTHING_VERSION)} \u00b7 <span id="version_label">Version: unknown</span></footer>'
                '<div id="page_overlay"><div id="page_overlay_container"><h1 id="page_overlay_title">Loading...</h1>'
                '<label id="page_overlay_text">Please be patient</label></div></div>'
                '<script src="/script.js"></script><script>' + entrypoint + '</script><script>' + CRM_JS + '</script></body></html>')
        return head + top + '<main class="wrap">' + body_content + '</main>' + foot
'''

PAGE_HANDLERS = r'''    # /
    def get_web_home(self, _request: web.Request) -> web.Response:
        """Render and return the home page: the Car Thing on the left, settings on the right"""
        nav, panels = self.crm_form()
        body = ('<div class="layout"><aside class="side" aria-label="Car Thing">' + self.crm_device() + '</aside>'
                '<section class="settings"><h1 class="sr">Settings</h1>' + nav +
                '<form id="crm_form" action="/setconfig" method="post" autocomplete="off" novalidate>' + panels + '</form>'
                '<label id="config_status_label">Status: Ready</label></section></div>')
        savebar = ('<div class="savebar" id="crm_savebar" hidden><div class="in"><span class="sdot" aria-hidden="true"></span>'
                   '<strong id="crm_dirty_count">Unsaved changes</strong><span class="what" id="crm_dirty_what"></span><span class="grow"></span>'
                   '<button type="button" class="btn ghost" id="crm_discard">Discard</button>'
                   '<button type="submit" form="crm_form" class="btn primary" id="crm_save">Save changes</button></div></div>')
        content = self.render_full_page(body + self.get_content_novncscript(), entrypoint='config_entrypoint();')
        content = content.replace('</main>', '</main>' + savebar, 1)
        return web.Response(text=content, status=200, content_type='text/html')

    # /logs
    def get_web_logs(self, request: web.Request) -> web.Response:
        """Render and return the logs page"""
        if 'service' not in request.rel_url.query:
            return web.Response(status=400, reason='Missing required url parameter: service')
        service = request.rel_url.query['service']
        log_content = self.colorize_content(html.escape(self.get_content_log(service), quote=False)).lstrip('\n')
        name = self.CRM_LOG_NAMES.get(service, service)
        body = (f'<div class="loghead"><div><a class="toplink" href="/">\u2190 Settings</a><h1 class="title">Logs: {html.escape(name)}</h1></div>{self.render_pagelinks(service)}</div>'
                f'<div class="log_content" id="log_content">{log_content}</div>')
        content = self.render_full_page(body, entrypoint='logs_entrypoint();')
        return web.Response(text=content, status=200, content_type='text/html')

    # /devtools
    def get_web_devtools(self, _request: web.Request) -> web.Response:
        """Get the chromium devtools page"""
        body = (f'<div class="loghead"><div><a class="toplink" href="/">\u2190 Settings</a><h1 class="title">Browser DevTools</h1></div>{self.render_pagelinks("/devtools")}</div>'
                '<div id="browser_devtools"></div>')
        content = self.render_full_page(body, entrypoint='devtools_entrypoint();')
        return web.Response(text=content, status=200, content_type='text/html')
'''


def replace_region(src: str, start: str, end: str, new: str, what: str) -> str:
    """Replace from the start text up to (not including) the end text, each found exactly once"""
    if src.count(start) != 1 or src.count(end) != 1 or src.index(start) > src.index(end):
        raise PatchError(f'{what}: expected text not found')
    i, j = src.index(start), src.index(end)
    return src[:i] + new + src[j:]


def patch_page_renderer(src: str) -> str:
    """RackThing's config page: drawn here from the schema (same field names, same /setconfig save)"""
    src = sub(src, '"""\nWebserver Page Renderer\n"""\n', f'"""\nWebserver Page Renderer\n"""\n{MARKER}\n', 'renderer header')
    src = sub(src, "import os\n", "import os\nimport html\n", 'renderer import')
    src = sub(src, "from mod_common import get_version\n",
              "from mod_common import get_version\n\n"
              f"RACKTHING_VERSION = '{VERSION}'\n"
              'CRM_CSS = r"""' + PAGE_CSS + '"""\n\n'
              'CRM_JS = r"""' + PAGE_JS + '"""\n', 'renderer page assets')
    # the stock menu and page frame -> ours
    src = replace_region(src, "    # #### Rendering helpers\n", "    # #### Request handlers\n",
                         "    # #### Rendering helpers\n\n" + PAGE_METHODS + "\n", 'renderer page frame')
    # the stock style sheet is for the stock layout: serve ours
    src = replace_region(src, "    # /style.css\n", "    # /favicon.ico\n", """    # /style.css
    def get_web_css(self, _request: web.Request) -> web.Response:
        \"\"\"RackThing: the config page style sheet (dark and light)\"\"\"
        return web.Response(text=CRM_CSS, status=200, content_type='text/css')

""", 'renderer css')
    # home, logs and DevTools pages
    start = "    # /\n    def get_web_home(self, _request: web.Request) -> web.Response:\n"
    end = "        content = self.render_full_page(body_content, entrypoint='devtools_entrypoint();')\n        return web.Response(text=content, status=200, content_type='text/html')\n"
    if src.count(start) != 1 or not src.endswith(end):
        raise PatchError('renderer pages: expected text not found')
    return src[:src.index(start)] + PAGE_HANDLERS


# ---------------------------------------------------------------------------------------------
# mod_buttons.py
# ---------------------------------------------------------------------------------------------

BUTTON_METHODS = r'''
    # ---- RackThing: site buttons and browser control ----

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
        """The kiosk's own tab: the one we last navigated, else the oldest showing the current site, else the oldest"""
        for tab in tabs:
            if self.kiosk_id and tab.get('id') == self.kiosk_id:
                return tab
        home = self.current_home or ''
        for tab in reversed(tabs):  # DevTools lists the newest tab first
            if home and tab.get('url', '').startswith(home):
                return tab
        return tabs[-1]

    def cdp(self, tab: dict, method: str, params: dict, wait: float = 0):
        """Send one Chrome DevTools Protocol command over a bare websocket (standard library only).
        wait: seconds to wait for Chromium to finish the command (0 = send and move on)"""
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
            elif len(payload) < 65536:
                header.append(0x80 | 126)
                header += struct.pack('>H', len(payload))
            else:
                header.append(0x80 | 127)
                header += struct.pack('>Q', len(payload))
            sock.sendall(bytes(header) + mask + bytes(b ^ mask[i % 4] for i, b in enumerate(payload)))
            if wait > 0:
                return self.cdp_reply(sock, resp.split(b'\r\n\r\n', 1)[1], wait)
            sock.settimeout(1)  # the command is sent; don't hold up the buttons waiting for the reply
            try:
                sock.recv(4096)
            except socket.timeout:
                pass
            return None
        finally:
            sock.close()

    @staticmethod
    def cdp_reply(sock, buf: bytes, wait: float):
        """Read websocket frames until the reply to command id 1 arrives, or give up after wait seconds"""
        deadline = time.monotonic() + wait

        def need(n: int) -> bytes:
            nonlocal buf
            while len(buf) < n:
                left = deadline - time.monotonic()
                if left <= 0:
                    raise socket.timeout('no reply from DevTools')
                sock.settimeout(left)
                chunk = sock.recv(65536)
                if not chunk:
                    raise ConnectionError('DevTools closed the connection')
                buf += chunk
            out, buf = buf[:n], buf[n:]
            return out

        while True:
            b1, b2 = need(2)
            length = b2 & 0x7f
            if length == 126:
                length = struct.unpack('>H', need(2))[0]
            elif length == 127:
                length = struct.unpack('>Q', need(8))[0]
            data = need(length)
            if b1 & 0x0f != 1:
                continue  # not a text frame
            try:
                message = json.loads(data)
            except ValueError:
                continue
            if message.get('id') == 1:
                return message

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
            self.kiosk_id = kiosk['id']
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

    # ---- RackThing: rack display features (home button, knob wheel, home return, night schedule) ----

    def home_site(self) -> str:
        """The home page, which the kiosk starts on: the status board, unless Home & Browser -> Home page is Custom URL"""
        if self.cfg('home_page', 'status') == 'url':
            return str(self.cfg('url', '') or '').strip()
        return self.STATUS_URL

    def go_home(self):
        home = self.home_site()
        if home.startswith(('http://', 'https://')):
            self.open_site(home)

    # ---- knob site wheel ----

    WHEEL_MAX = 8
    WHEEL_TIMEOUT = 5.0  # seconds without knob input before the wheel closes on its own

    def wheel_urls(self) -> list:
        """Buttons 1-4 sites, then the wheel-only sites; no repeats, not the home page (Button 5), at most 8"""
        urls = []
        seen = {self.home_site().rstrip('/')}  # a trailing slash doesn't make a different site
        keys = [f'site_button_{n}' for n in '1234'] + [f'wheel_site_{n}' for n in '1234']
        for key in keys:
            url = self.site_url(self.cfg(key, ''))
            if url.startswith(('http://', 'https://')) and url.rstrip('/') not in seen:
                seen.add(url.rstrip('/'))
                urls.append(url)
        return urls[:self.WHEEL_MAX]

    def site_info_path(self) -> str:
        config_file = getattr(self.config, 'config_file', None)
        folder = os.path.dirname(str(config_file)) if config_file else '/etc/kiosk'
        return os.path.join(folder, 'crm_sites.json')

    def load_site_info(self) -> dict:
        try:
            with open(self.site_info_path(), 'rt', encoding='utf-8') as f:
                data = json.load(f)
            return data if isinstance(data, dict) else {}
        except (OSError, ValueError):
            return {}

    def learn_site(self, tab: dict):
        """Remember the page title and icon of a wheel site when it's on screen, for the wheel labels"""
        url = str(tab.get('url', ''))
        match = ''
        for site in self.wheel_urls():
            base = site.rstrip('/')
            if url.startswith(base) and len(base) > len(match):
                match = site
        if not match:
            return
        title = str(tab.get('title', '') or '').strip()
        icon = str(tab.get('faviconUrl', '') or '').strip()
        if not title or title == url or title.startswith(('http://', 'https://')):
            title = ''
        if not icon.startswith(('http://', 'https://', 'data:image/')) or len(icon) > 20000:
            icon = ''
        old = self.crm_sites.get(match, {})
        new = {'title': title[:60] or old.get('title', ''), 'icon': icon or old.get('icon', '')}
        if new != old:
            self.crm_sites[match] = new
            try:
                with open(self.site_info_path(), 'wt', encoding='utf-8') as f:
                    json.dump(self.crm_sites, f)
            except OSError as ex:
                self.log.debug(f'Could not save site names: {ex}')

    def wheel_entry(self, url: str) -> dict:
        info = self.crm_sites.get(url, {})
        if url == self.STATUS_URL:
            info = {'title': 'Status board', 'icon': ''}
        name = info.get('title') or urllib.parse.urlsplit(url).hostname or url
        return {'name': name, 'icon': info.get('icon', '')}

    def wheel_draw(self):
        """Queue the wheel picture for the drawing worker (the newest picture wins)"""
        state = None
        if self.crm_wheel_open:
            state = {
                'sites': [self.wheel_entry(u) for u in self.crm_wheel_urls],
                'sel': self.crm_wheel_index,
                'hint': 'press knob to go  \u00b7  back to cancel',
            }
        with self.crm_wheel_cv:
            self.crm_wheel_pending = ('draw', state)
            self.crm_wheel_cv.notify()

    def wheel_worker(self):
        """Draws the wheel on the screen, off the button thread, so a slow page never holds up the buttons"""
        stop = self.crm_stop
        while stop is not None and not stop.is_set():
            with self.crm_wheel_cv:
                while self.crm_wheel_pending is None and not stop.is_set():
                    self.crm_wheel_cv.wait(1)
                job, self.crm_wheel_pending = self.crm_wheel_pending, None
            if job is None:
                continue
            state = job[1]
            try:
                tabs = self.page_tabs()
                expression = WHEEL_JS.replace('__STATE__', json.dumps(state))
                if state is not None:
                    # wait until the screen has actually painted this frame before taking the next one, so a
                    # fast spin can't queue up frames that play out after the knob has stopped
                    self.cdp(tabs[0], 'Runtime.evaluate', {'expression': WHEEL_FRAME.replace('__DRAW__', expression),
                                                           'awaitPromise': True}, wait=2)
                else:
                    for tab in tabs:  # hide on every tab
                        self.cdp(tab, 'Runtime.evaluate', {'expression': expression})
            except Exception as ex:
                self.log.debug(f'Wheel drawing skipped: {ex}')

    def wheel_open(self):
        urls = self.wheel_urls()
        if not urls:
            return False
        self.crm_wheel_urls = urls
        self.crm_wheel_index = urls.index(self.current_home) if self.current_home in urls else 0
        self.crm_wheel_open = True
        return True

    def wheel_close(self):
        if self.crm_wheel_open:
            self.crm_wheel_open = False
            self.crm_wheel_gen += 1
            self.wheel_draw()

    def wheel_keep_open(self):
        """Close the wheel by itself after a few seconds without knob input"""
        self.crm_wheel_gen += 1
        gen = self.crm_wheel_gen
        timer = threading.Timer(self.WHEEL_TIMEOUT, self.wheel_timeout, args=(gen,))
        timer.daemon = True
        timer.start()

    def wheel_timeout(self, gen: int):
        with self.crm_lock:
            if self.crm_wheel_open and gen == self.crm_wheel_gen:
                self.wheel_close()

    def wheel_turn(self, step: int):
        if not self.crm_wheel_open:
            if not self.wheel_open():
                return
        else:
            self.crm_wheel_index = (self.crm_wheel_index + step) % len(self.crm_wheel_urls)
        self.wheel_keep_open()
        self.wheel_draw()

    def wheel_press(self):
        if not self.crm_wheel_open:
            if self.wheel_open():
                self.wheel_keep_open()
                self.wheel_draw()
            return
        url = self.crm_wheel_urls[self.crm_wheel_index]
        self.wheel_close()
        if url != self.current_home:
            self.open_site(url)

    @staticmethod
    def parse_hhmm(value) -> int:
        """'22:30' -> minutes after midnight; -1 if not a valid time"""
        try:
            hours, minutes = str(value).strip().split(':')
            hours, minutes = int(hours), int(minutes)
        except ValueError:
            return -1
        if 0 <= hours < 24 and 0 <= minutes < 60:
            return hours * 60 + minutes
        return -1

    def is_night(self, now: float) -> bool:
        if self.cfg('night_mode', 'none') not in ('dim', 'dark'):
            return False
        start = self.parse_hhmm(self.cfg('night_start', '22:00'))
        end = self.parse_hhmm(self.cfg('night_end', '07:00'))
        if start < 0 or end < 0 or start == end:
            if not self.crm_warned_night:
                self.log.warning('Night schedule: start and end must be different times like 22:00 and 07:00')
                self.crm_warned_night = True
            return False
        local = time.localtime(now)
        minute = local.tm_hour * 60 + local.tm_min
        if start < end:
            return start <= minute < end
        return minute >= start or minute < end

    @staticmethod
    def backlight_value(brightness) -> int:
        """Config-page brightness (0 off, 1-255 dim to bright) -> backlight value (0 off, 255 dim, 1 bright)"""
        try:
            brightness = int(brightness)
        except (TypeError, ValueError):
            brightness = 128
        if brightness <= 0:
            return 0
        return max(1, min(255, 256 - brightness))

    def set_backlight(self, value: int):
        """Write the backlight service's setting and restart it, only if it changed"""
        path = str(getattr(self.config, 'config_script_file', '/etc/kiosk/config.sh'))
        line = f'BRIGHTNESS="{value}"\n'
        try:
            with open(path, 'rt', encoding='utf-8') as f:
                if f.read() == line:
                    return
        except OSError:
            pass
        try:
            with open(path, 'wt', encoding='utf-8') as f:
                f.write(line)
            subprocess.run(['systemctl', 'restart', 'backlight'], check=False, timeout=20)
        except Exception as ex:
            self.log.warning(f'Could not set the backlight: {ex}')

    def crm_tick(self, now: float = None):
        """Runs every few seconds: night schedule and returning to the home site"""
        with self.crm_lock:
            if now is None:
                self.crm_tick_locked(time.time(), time.monotonic())
            else:
                self.crm_tick_locked(now, now)  # tests pass one made-up time for both clocks

    def crm_tick_locked(self, now: float, mono: float):
        """now: the wall clock, for the night schedule; mono: a clock that never jumps, for the idle timer
        (the Car Thing boots with an old date, and the jump when it syncs would count as hours of no activity)"""
        # the status board didn't load (at boot Chromium can be faster than the kiosk's web server): try again
        try:
            self.board_retry()
        except Exception as ex:
            self.log.debug(f'Status board check skipped: {ex}')
        # alert banner and display health note (redrawn every tick, so they survive page changes)
        try:
            self.overlay_update()
        except Exception as ex:
            self.log.debug(f'Alert banner skipped: {ex}')
        # night schedule (an alert keeps the screen awake until it is dismissed or fixed)
        night = self.is_night(now) and now >= self.crm_wake_until and not self.alert_wakes()
        if night != self.crm_night or self.crm_night is None:
            if night:
                level = 0 if self.cfg('night_mode', 'none') == 'dark' else self.backlight_value(self.cfg('night_brightness', 30))
                self.log.info('Night schedule: ' + ('backlight off' if level == 0 else 'dimming'))
            else:
                level = self.backlight_value(self.cfg('screen_brightness', 128))
                if self.crm_night:
                    self.log.info('Night schedule: back to normal brightness')
            schedule_on = self.cfg('night_mode', 'none') in ('dim', 'dark')
            if night or self.crm_night or (self.crm_night is None and schedule_on):
                self.set_backlight(level)  # no-op if unchanged; never touched while the schedule is off
            self.crm_night = night
        elif night:
            # the config page rewrites the setting when brightness is saved; keep the night level
            level = 0 if self.cfg('night_mode', 'none') == 'dark' else self.backlight_value(self.cfg('night_brightness', 30))
            self.set_backlight(level)
        # return to the home site after a while with no button presses and no page changes
        minutes = 0
        try:
            minutes = int(self.cfg('home_return_minutes', 0) or 0)
        except (TypeError, ValueError):
            pass
        wheel = self.cfg('knob_action', 'wheel') in ('wheel', 'cycle')
        if minutes <= 0 and not wheel:
            return
        try:
            tabs = self.page_tabs()
        except Exception:
            return  # browser not up yet
        if not tabs:
            return
        if wheel:
            for tab in tabs:
                self.learn_site(tab)
        if minutes <= 0:
            return
        url = self.kiosk_tab(tabs).get('url', '')
        state = (url, len(tabs))
        if state != self.crm_last_state:  # page changed (touch, link, button): that's activity
            self.crm_last_state = state
            self.crm_last_activity = mono
            return
        home = self.home_site()
        if not home or (len(tabs) == 1 and url.startswith(home.rstrip('/'))):
            self.crm_last_activity = mono
            return
        if mono - self.crm_last_activity >= minutes * 60:
            self.log.info(f'No activity for {minutes} min, back to {home}')
            self.open_site(home)
            self.crm_last_activity = mono

    def crm_loop(self):
        stop = self.crm_stop
        while stop is not None and not stop.wait(5):
            try:
                self.crm_tick()
            except Exception as ex:
                self.log.warning(f'Rack display timer: {ex}')

    def crm_activity(self):
        """A button was pressed: counts as activity, and wakes a dimmed screen for 2 minutes"""
        now = time.time()
        self.crm_last_activity = time.monotonic()
        if self.is_night(now):
            self.crm_wake_until = now + 120
            try:
                self.crm_tick()
            except Exception as ex:
                self.log.warning(f'Rack display timer: {ex}')

    def preset_button(self, number: str):
        """Top button: its site if one is set, otherwise the Home Assistant scene. Button 5 can be Home"""
        if number == '5' and self.cfg('button5_action', 'home') == 'home':
            self.go_home()
            return
        site = self.site_url(self.cfg(f'site_button_{number}', ''))
        scene = str(self.cfg(f'room_scene_{number}', '')).strip()
        if not site and scene.startswith(('http://', 'https://')):
            site = scene  # URL left in the HA box (RackThing 0.1 setups)
        if site:
            if site.startswith(('http://', 'https://')):
                self.open_site(site)
            else:
                self.log.warning(f'Button {number}: site must start with http:// or https:// (or be status), got {site!r}')
        elif scene:
            self.call_scene(scene)

    # ---- RackThing: status board, alert banner and display health ----

    STATUS_MAX = 12
    STATUS_URL = 'http://localhost/status'
    MEM_LOW_MB = 40

    STATUS_TITLE = 'Rack status'

    def board_retry(self):
        """If the kiosk tab is on the status board but the page isn't there (title missing) for two ticks, load it again"""
        tabs = self.page_tabs()
        if not tabs:
            return
        tab = self.kiosk_tab(tabs)
        if str(tab.get('url', '')).startswith(self.STATUS_URL) and tab.get('title') != self.STATUS_TITLE:
            self.crm_board_miss += 1
            if self.crm_board_miss >= 2:
                self.crm_board_miss = 0
                self.log.info('Status board did not load, loading it again')
                self.cdp(tab, 'Page.navigate', {'url': self.STATUS_URL})
        else:
            self.crm_board_miss = 0

    def site_url(self, value) -> str:
        """A site box's value as a URL: the word status means the built-in status board"""
        value = str(value or '').strip()
        return self.STATUS_URL if value.lower() == 'status' else value

    @staticmethod
    def parse_check(text):
        """'Name = target' -> dict, or None if empty or unusable. An http:// or https:// target checks the page,
        host:port checks that the port is open, and anything else (an IP address or hostname) is pinged"""
        text = str(text or '').strip()
        if not text:
            return None
        name, sep, target = text.partition('=')
        name, target = name.strip(), target.strip()
        if not sep:
            name, target = text, text
        if not target:
            return None
        name = (name or target)[:40]
        if target.lower().startswith(('http://', 'https://')):
            return {'name': name, 'kind': 'http', 'target': target, 'host': '', 'port': 0}
        host, port_text = target, ''
        if target.startswith('[') and ']:' in target:  # [IPv6]:port
            host, _, port_text = target[1:].partition(']:')
        elif target.count(':') == 1:  # host:port (a bare IPv6 address has more colons and is pinged)
            host, _, port_text = target.partition(':')
        port = 0
        if port_text:
            if not port_text.isdigit() or not 0 < int(port_text) < 65536:
                return None
            port = int(port_text)
        host = host.strip('[]')
        if not host or host.startswith('-') or not all(c.isalnum() or c in '.-_:' for c in host):
            return None  # only hostnames and IP addresses, so nothing odd reaches ping
        return {'name': name, 'kind': 'port' if port else 'ping', 'target': target, 'host': host, 'port': port}

    @staticmethod
    def check_problem(text):
        """Why a check box can't be used, in plain words (None if it's fine or empty)"""
        text = str(text or '').strip()
        if not text or Buttons.parse_check(text) is not None:
            return None
        name, sep, target = text.partition('=')
        target = target.strip() if sep else text
        if not target:
            return 'nothing after ='
        if ' ' in target:
            return 'no spaces in the address'
        port = target.rsplit(':', 1)[1] if target.count(':') == 1 or ']:' in target else None
        if port is not None and not (port.isdigit() and 0 < int(port) < 65536):
            return 'the port must be a number from 1 to 65535'
        return 'use an IP address, a hostname, host:port, or an http:// or https:// address'

    def check_problems(self) -> list:
        out = []
        for n in range(1, self.STATUS_MAX + 1):
            text = str(self.cfg(f'status_check_{n}', '') or '').strip()
            reason = self.check_problem(text)
            if reason:
                out.append({'n': n, 'text': text[:80], 'reason': reason})
        return out

    @staticmethod
    def version_tuple(value):
        match = re.match(r'v?(\d+)\.(\d+)\.(\d+)', str(value or '').strip())
        return tuple(int(x) for x in match.groups()) if match else None

    def update_check(self):
        """Ask GitHub for the newest release; remember it only if it's newer than this one"""
        req = urllib.request.Request(self.crm_release_url, headers={'User-Agent': 'RackThing', 'Accept': 'application/vnd.github+json'})
        with urllib.request.urlopen(req, timeout=10) as resp:
            tag = str(json.load(resp).get('tag_name', ''))
        latest, mine = self.version_tuple(tag), self.version_tuple(RACKTHING_VERSION)
        newer = tag.strip().lstrip('v') if latest and mine and latest > mine else None
        if newer and newer != self.crm_latest:
            self.log.info(f'RackThing {newer} is available (this is {RACKTHING_VERSION})')
        self.crm_latest = newer

    def update_worker(self):
        stop = self.crm_stop
        if stop is None or stop.wait(60):  # let the kiosk settle after starting
            return
        while not stop.is_set():
            if self.cfg('update_check', True):
                try:
                    self.update_check()
                except Exception as ex:
                    self.log.debug(f'Update check skipped: {ex}')
            else:
                self.crm_latest = None
            stop.wait(12 * 3600)

    def status_boxes(self) -> list:
        """(box number, check) for every usable Status Board box"""
        out = []
        for n in range(1, self.STATUS_MAX + 1):
            check = self.parse_check(self.cfg(f'status_check_{n}', ''))
            if check is not None:
                out.append((n, check))
        return out

    def status_checks(self) -> list:
        return [check for _n, check in self.status_boxes()]

    def reload_page(self):
        """Reload whatever page the kiosk is showing (config page: Reload page)"""
        self.cdp(self.kiosk_tab(self.page_tabs()), 'Page.reload', {'ignoreCache': True})

    @staticmethod
    def check_key(check: dict) -> str:
        return check['name'] + '\n' + check['target']

    def run_check(self, check: dict) -> tuple:
        """(up, detail) for one check"""
        start = time.monotonic()
        kind = check['kind']
        try:
            if kind == 'http':
                ctx = ssl.create_default_context()
                ctx.check_hostname = False
                ctx.verify_mode = ssl.CERT_NONE  # homelab certificates are often self-signed (the kiosk ignores them too)
                req = urllib.request.Request(check['target'], headers={'User-Agent': 'RackThing status board'})
                try:
                    with urllib.request.urlopen(req, timeout=5, context=ctx) as resp:
                        code = resp.status
                except urllib.error.HTTPError as ex:
                    code = ex.code  # 401 or 403 still means the service is up
                if code >= 500:
                    return False, f'HTTP {code}'
                return True, f'HTTP \u00b7 {round((time.monotonic() - start) * 1000)} ms'
            if kind == 'port':
                try:
                    with socket.create_connection((check['host'], check['port']), timeout=3):
                        pass
                except OSError:
                    return False, f"port {check['port']} closed"
                return True, f"port {check['port']} \u00b7 open"
            out = subprocess.run(['ping', '-c', '1', '-W', '2', check['host']],
                                 capture_output=True, text=True, timeout=5, check=False)
            if out.returncode != 0:
                return False, 'no reply'
            match = re.search(r'time[=<]([0-9.]+)', out.stdout)
            ms = float(match.group(1)) if match else None
            return True, 'ping \u00b7 ' + ('?' if ms is None else ('<1' if ms < 1 else str(round(ms)))) + ' ms'
        except FileNotFoundError:
            return False, 'ping not installed'
        except subprocess.TimeoutExpired:
            return False, 'no reply'
        except (OSError, ValueError) as ex:
            reason = getattr(ex, 'reason', None) or ex
            if 'timed out' in str(reason):
                return False, 'timed out'
            return False, 'no response'

    def status_worker(self):
        """Runs the status board checks in the background, so they never hold up the buttons"""
        stop = self.crm_stop
        while stop is not None and not stop.is_set():
            checks = self.status_checks()
            if checks:
                try:
                    self.status_round(checks)
                except Exception as ex:
                    self.log.warning(f'Status board: {ex}')
            try:
                interval = max(15, min(300, int(self.cfg('status_interval', 30) or 30)))
            except (TypeError, ValueError):
                interval = 30
            stop.wait(interval if checks else 5)

    def status_round(self, checks: list):
        """Run every check at once and record the results"""
        results = [None] * len(checks)

        def one(i, check):
            results[i] = self.run_check(check)

        threads = [Thread(target=one, args=(i, c), daemon=True) for i, c in enumerate(checks)]
        for thread in threads:
            thread.start()
        deadline = time.monotonic() + 10
        for thread in threads:
            thread.join(max(0.0, deadline - time.monotonic()))
        now = time.monotonic()
        with self.crm_status_lock:
            new = {}
            for check, result in zip(checks, results):
                key = self.check_key(check)
                up, detail = result if result is not None else (False, 'timed out')
                prev = self.crm_status.get(key)
                entry = dict(check, up=up, detail=detail)
                entry['fails'] = 0 if up else (prev['fails'] + 1 if prev else 1)
                entry['since'] = prev['since'] if prev is not None and prev['up'] == up else now
                if prev is not None and prev['up'] != up:
                    if up:
                        self.log.info(f"Status board: {check['name']} is back up")
                    else:
                        self.log.warning(f"Status board: {check['name']} is down ({detail})")
                elif prev is None and not up:
                    self.log.warning(f"Status board: {check['name']} is down ({detail})")
                new[key] = entry
            self.crm_status = new
            # a dismissed alert comes back if that check recovers and fails again
            self.crm_acked = {k for k in self.crm_acked if k in new and not new[k]['up']}

    def status_snapshot(self) -> dict:
        """For the status board page: every check, failures first"""
        now = time.monotonic()
        out = []
        with self.crm_status_lock:
            for order, (box, check) in enumerate(self.status_boxes()):
                entry = self.crm_status.get(self.check_key(check))
                if entry is None:
                    state, detail, secs = 'pending', 'checking\u2026', 0
                else:
                    state = 'up' if entry['up'] else 'down'
                    detail, secs = entry['detail'], round(now - entry['since'])
                out.append({'name': check['name'], 'target': check['target'], 'kind': check['kind'],
                            'state': state, 'detail': detail, 'for_s': secs, 'order': order, 'n': box})
        rank = {'down': 0, 'pending': 1, 'up': 2}
        out.sort(key=lambda c: (rank[c['state']], c['order']))
        return {'checks': out, 'up': sum(1 for c in out if c['state'] == 'up'), 'total': len(out),
                'health': list(self.crm_health), 'invalid': self.check_problems(),
                'version': RACKTHING_VERSION, 'latest': self.crm_latest if self.cfg('update_check', True) else None,
                'repo': RACKTHING_REPO}

    def alert_after(self) -> int:
        try:
            return max(1, min(5, int(self.cfg('alert_after', 2) or 2)))
        except (TypeError, ValueError):
            return 2

    def alerting(self) -> list:
        """Checks that have failed long enough to alert and haven't been dismissed, in config order"""
        if not self.cfg('alert_banner', True):
            return []
        need = self.alert_after()
        with self.crm_status_lock:
            status = dict(self.crm_status)
            acked = set(self.crm_acked)
        out = []
        for check in self.status_checks():
            key = self.check_key(check)
            entry = status.get(key)
            if entry is not None and not entry['up'] and entry['fails'] >= need and key not in acked:
                out.append(entry)
        return out

    def alert_wakes(self) -> bool:
        return bool(self.cfg('alert_wake_night', True)) and bool(self.alerting())

    def alert_dismiss(self):
        with self.crm_status_lock:
            for entry in self.alerting_unlocked():
                self.crm_acked.add(self.check_key(entry))
        self.log.info('Alert banner dismissed')
        self.overlay_update()

    def alerting_unlocked(self) -> list:
        need = self.alert_after()
        return [e for e in self.crm_status.values() if not e['up'] and e['fails'] >= need]

    @staticmethod
    def format_duration(seconds: float) -> str:
        minutes = int(seconds // 60)
        if minutes < 1:
            return 'under a minute'
        if minutes < 60:
            return f'{minutes} min'
        return f'{minutes // 60} h {minutes % 60} min'

    def overlay_state(self):
        alert = None
        alerts = self.alerting()
        if alerts:
            if len(alerts) == 1:
                entry = alerts[0]
                down_for = self.format_duration(time.monotonic() - entry['since'])
                alert = {'title': f"{entry['name']} is down",
                         'sub': f"{entry['detail']}, for {down_for}  \u00b7  press back to dismiss"}
            else:
                names = ', '.join(e['name'] for e in alerts[:3]) + ('\u2026' if len(alerts) > 3 else '')
                alert = {'title': f'{len(alerts)} checks down: {names}', 'sub': 'press back to dismiss'}
        health = ', '.join(self.crm_health) if self.crm_health else None
        if alert is None and health is None:
            return None
        return {'alert': alert, 'health': health}

    def overlay_update(self):
        """Draw (or clear) the alert banner and display health note on the kiosk page"""
        state = self.overlay_state()
        if state is None and self.crm_overlay_last is None:
            return
        tabs = self.page_tabs()
        if not tabs:
            return
        expression = MONITOR_JS.replace('__STATE__', json.dumps(state))
        if state is None:
            for tab in tabs:
                self.cdp(tab, 'Runtime.evaluate', {'expression': expression})
        else:
            self.cdp(self.kiosk_tab(tabs), 'Runtime.evaluate', {'expression': expression})
        self.crm_overlay_last = state

    def mem_available_mb(self):
        try:
            with open(self.crm_meminfo, 'rt', encoding='utf-8') as f:
                for line in f:
                    if line.startswith('MemAvailable:'):
                        return int(line.split()[1]) // 1024
        except (OSError, ValueError, IndexError):
            pass
        return None

    def health_worker(self):
        """Watches the display itself, every 5 seconds, outside the button lock"""
        stop = self.crm_stop
        while stop is not None and not stop.wait(5):
            try:
                self.health_probe()
            except Exception as ex:
                self.log.debug(f'Display health check skipped: {ex}')

    def health_probe(self):
        if not self.cfg('health_warnings', True):
            self.crm_health = []
            return
        # memory: warn after 15 s below the limit, clear after 15 s above it
        mem = self.mem_available_mb()
        if mem is not None:
            if mem < self.MEM_LOW_MB:
                self.crm_mem_low, self.crm_mem_ok = self.crm_mem_low + 1, 0
            else:
                self.crm_mem_low, self.crm_mem_ok = 0, self.crm_mem_ok + 1
            if self.crm_mem_low >= 3:
                self.crm_mem_warn = mem
                if self.crm_mem_low == 3:
                    self.log.warning(f'Display health: low memory, {mem} MB free')
            elif self.crm_mem_ok >= 3:
                self.crm_mem_warn = None
        # the page: reload it if it hasn't answered for about 20 seconds (hung or crashed)
        try:
            tabs = self.page_tabs()
        except Exception:
            tabs = None  # browser starting or restarting: not the page's fault
        if tabs:
            kiosk = self.kiosk_tab(tabs)
            try:
                reply = self.cdp(kiosk, 'Runtime.evaluate', {'expression': '1+1', 'returnByValue': True}, wait=3)
                ok = isinstance(reply, dict) and 'result' in reply
            except Exception:
                ok = False
            self.crm_page_bad = 0 if ok else self.crm_page_bad + 1
            if self.crm_page_bad >= 4:
                self.crm_page_bad = 0
                self.log.warning('Display health: the page stopped responding, reloading it')
                try:
                    self.cdp(kiosk, 'Page.reload', {'ignoreCache': False})
                except Exception as ex:
                    self.log.warning(f'Display health: reload failed: {ex}')
                self.crm_reloaded_until = time.monotonic() + 60
        notes = []
        if self.crm_mem_warn is not None:
            notes.append(f'Low memory: {self.crm_mem_warn} MB free')
        if time.monotonic() < self.crm_reloaded_until:
            notes.append('Page stopped responding, reloaded')
        self.crm_health = notes
'''

NEW_HANDLE_BUTTON = '''    def handle_button(self, pressed_key: str):
        """Handle a button press"""
        with self.crm_lock:
            self.handle_button_locked(pressed_key)

    def handle_button_locked(self, pressed_key: str):
        try:
            if pressed_key in ['1', '2', '3', '4', 'm', 'ENTER', 'ESC', 'LEFT', 'RIGHT']:
                self.log.debug(f'Pressed button: {pressed_key}')

                self.crm_activity()

                # top buttons (close the wheel first if it's open)
                if pressed_key in ['1', '2', '3', '4', 'm']:
                    self.wheel_close()
                    self.preset_button('5' if pressed_key == 'm' else pressed_key)

                elif pressed_key == 'ESC' and self.crm_wheel_open:
                    self.wheel_close()  # back cancels the wheel

                elif pressed_key == 'ESC' and self.alerting():
                    self.alert_dismiss()  # back dismisses the alert banner

                elif pressed_key == 'ESC':
                    if self.cfg('esc_action', 'browser') == 'ha' and self.ha is not None:
                        self.call_scene(self.cfg('esc_scene', ''))
                    else:
                        self.browser_back()

                # knob: Home Assistant light when Home Assistant is set up, otherwise the site wheel
                elif self.light_buffer is not None:
                    if pressed_key == 'ENTER':
                        self.light_buffer.toggle()
                    elif pressed_key == 'LEFT':
                        self.light_lower()
                    elif pressed_key == 'RIGHT':
                        self.light_raise()
                elif self.cfg('knob_action', 'wheel') in ('wheel', 'cycle'):
                    if pressed_key == 'ENTER':
                        self.wheel_press()
                    else:
                        self.wheel_turn(-1 if pressed_key == 'LEFT' else 1)
        except Exception as ex:
            self.log.exception(f'Exception while handling a button press: {ex}')
'''


WHEEL_JS = r'''(function (state) {
  var id = '__crm_wheel';
  var old = document.getElementById(id);
  if (!state) { if (old) { old.remove(); } return 'hidden'; }
  var NS = 'http://www.w3.org/2000/svg';
  var root = old;
  if (!root) {
    root = document.createElement('div');
    root.id = id;
    root.setAttribute('style', 'all:initial;position:fixed;left:0;top:0;width:100vw;height:100vh;z-index:2147483647;' +
      'background:rgba(8,12,16,0.72);display:block;pointer-events:none;');
    (document.body || document.documentElement).appendChild(root);
  }
  while (root.firstChild) { root.removeChild(root.firstChild); }
  var svg = document.createElementNS(NS, 'svg');
  svg.setAttribute('viewBox', '0 0 800 480');
  svg.setAttribute('width', '100%');
  svg.setAttribute('height', '100%');
  svg.setAttribute('preserveAspectRatio', 'xMidYMid meet');
  svg.setAttribute('style', 'display:block;width:100%;height:100%;');
  function el(parent, tag, attrs, text) {
    var e = document.createElementNS(NS, tag);
    for (var k in attrs) { e.setAttribute(k, attrs[k]); }
    if (text !== undefined) { e.textContent = text; }
    parent.appendChild(e);
    return e;
  }
  var font = 'system-ui, -apple-system, "Segoe UI", Roboto, Arial, sans-serif';
  var n = state.sites.length, cx = 400, cy = 240, R = 170;
  var ring = 2 * Math.PI * R / n;
  var r = Math.max(18, Math.min(34, ring * 0.28));
  var fs = ring >= 95 ? 15 : (ring >= 80 ? 13 : 11);
  var maxChars = ring >= 95 ? 14 : (ring >= 80 ? 10 : 7);
  el(svg, 'circle', {cx: cx, cy: cy, r: R + r + 30, fill: '#161d26', stroke: '#2b3746', 'stroke-width': 2});
  el(svg, 'circle', {cx: cx, cy: cy, r: R - r - 22, fill: '#0e1319', stroke: '#2b3746', 'stroke-width': 1.5});
  for (var i = 0; i < n; i++) {
    var s = state.sites[i] || {};
    var a = -Math.PI / 2 + i * 2 * Math.PI / n;
    var x = cx + R * Math.cos(a), y = cy + R * Math.sin(a) - 8;
    var on = i === state.sel, rr = on ? r + 4 : r;
    var g = el(svg, 'g', {});
    el(g, 'circle', {cx: x, cy: y, r: rr, fill: on ? '#3fb68b' : '#1d2631', stroke: on ? '#3fb68b' : '#2b3746', 'stroke-width': 2});
    var name = String(s.name || '?');
    var letter = el(g, 'text', {x: x, y: y + rr * 0.3, 'text-anchor': 'middle', 'font-size': Math.round(rr * 0.8),
      'font-weight': 600, fill: on ? '#0b1a14' : '#8d9aa8', 'font-family': font}, name.charAt(0).toUpperCase());
    if (s.icon) {
      var size = rr * 1.1;
      el(g, 'circle', {cx: x, cy: y, r: size * 0.62, fill: '#ffffff'});
      var im = el(g, 'image', {x: x - size / 2, y: y - size / 2, width: size, height: size});
      im.setAttribute('href', String(s.icon));
      g.appendChild(letter);
      letter.setAttribute('visibility', 'hidden');
      im.addEventListener('error', (function (im, letter, g) {
        return function () { im.remove(); g.removeChild(g.childNodes[1]); letter.setAttribute('visibility', 'visible'); };
      })(im, letter, g));
    }
    var label = name.length > maxChars ? name.slice(0, maxChars - 1) + '\u2026' : name;
    el(svg, 'text', {x: x, y: y + r + 20, 'text-anchor': 'middle', 'font-size': fs, fill: on ? '#e3e9ef' : '#8d9aa8', 'font-family': font}, label);
  }
  var cur = String((state.sites[state.sel] || {}).name || '');
  el(svg, 'text', {x: cx, y: cy + 2, 'text-anchor': 'middle', 'font-size': 22, 'font-weight': 600, fill: '#e3e9ef', 'font-family': font},
    cur.length > 22 ? cur.slice(0, 21) + '\u2026' : cur);
  el(svg, 'text', {x: cx, y: cy + 26, 'text-anchor': 'middle', 'font-size': 13, fill: '#8d9aa8', 'font-family': font}, String(state.hint || ''));
  root.appendChild(svg);
  return 'shown';
})(__STATE__)'''


def patch_mod_buttons(src: str) -> str:
    src = sub(src, '"""\nButtons monitoring, to integrate with Home Assistant\n"""\n',
              f'"""\nButtons monitoring, to integrate with Home Assistant\n"""\n{MARKER}\n', 'buttons header')
    src = sub(src, 'import time\nimport struct\nimport platform\n',
              'import time\nimport struct\nimport platform\nimport json\nimport os\nimport socket\nimport base64\n'
              'import subprocess\nimport threading\nimport urllib.request\nimport urllib.error\nimport urllib.parse\n'
              'import re\nimport ssl\n', 'buttons imports')
    src = sub(src, "EVENT_SIZE = struct.calcsize(EVENT_FORMAT)\n",
              "EVENT_SIZE = struct.calcsize(EVENT_FORMAT)\n\n# rackthing: draws the knob site wheel over the current page\nWHEEL_JS = r'''" + WHEEL_JS + "'''\n"
              "# resolves once the frame has been painted (two animation frames later)\n"
              "WHEEL_FRAME = 'new Promise(function (done) { var out = __DRAW__; requestAnimationFrame(function () { requestAnimationFrame(function () { done(out); }); }); })'\n"
              "# rackthing: alert banner and display health note over the current page\nMONITOR_JS = r\'\'\'" + MONITOR_JS + "\'\'\'\n"
              f"RACKTHING_VERSION = '{VERSION}'\nRACKTHING_REPO = '{REPO}'\n",
              'buttons wheel script')
    src = sub(src, """        self.light_buffer: BufferedLight = None  # pyright: ignore[reportAttributeAccessIssue]

    def start(self):""", """        self.light_buffer: BufferedLight = None  # pyright: ignore[reportAttributeAccessIssue]
        self.current_home: str = self.home_site()
        self.kiosk_id = None
        self.crm_board_miss = 0
        self.crm_stop = None
        self.crm_night = None
        self.crm_wake_until = 0.0
        self.crm_warned_night = False
        self.crm_wheel_open = False
        self.crm_wheel_urls = []
        self.crm_wheel_index = 0
        self.crm_wheel_gen = 0
        self.crm_wheel_pending = None
        self.crm_wheel_cv = threading.Condition()
        self.crm_sites = self.load_site_info()
        self.crm_last_activity = time.monotonic()
        self.crm_last_state = None
        self.crm_lock = threading.RLock()  # button handler and timer both drive the browser and backlight
        self.crm_status = {}  # status board results by check
        self.crm_status_lock = threading.Lock()
        self.crm_acked = set()  # alerts dismissed with the back button, until that check fails again
        self.crm_overlay_last = None
        self.crm_health = []
        self.crm_meminfo = '/proc/meminfo'
        self.crm_mem_low = 0
        self.crm_mem_ok = 0
        self.crm_mem_warn = None
        self.crm_page_bad = 0
        self.crm_reloaded_until = 0.0
        self.crm_latest = None  # newer RackThing release, if there is one
        self.crm_release_url = f'https://api.github.com/repos/{RACKTHING_REPO}/releases/latest'

    def start(self):""", 'buttons init')
    src = sub(src, """            self.listener.start()
            self.log.debug('Successfully setup button listener')
""", """            self.listener.start()
            self.log.debug('Successfully setup button listener')
            self.crm_stop = ThreadEvent()
            Thread(target=self.crm_loop, name='crm-rack-timer', daemon=True).start()
            Thread(target=self.wheel_worker, name='crm-wheel', daemon=True).start()
            Thread(target=self.status_worker, name='crm-status', daemon=True).start()
            Thread(target=self.health_worker, name='crm-health', daemon=True).start()
            Thread(target=self.update_worker, name='crm-update', daemon=True).start()
""", 'buttons timer start')
    src = sub(src, """        self.log.info('Stopping Buttons service')
""", """        self.log.info('Stopping Buttons service')
        if self.crm_stop is not None:
            self.crm_stop.set()
            self.crm_stop = None
            with self.crm_wheel_cv:
                self.crm_wheel_cv.notify_all()
""", 'buttons timer stop')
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
    # listener: claim the devices so X (and so the page) doesn't also get them as keys; queue only real
    # presses and knob clicks; don't pause 0.1 s after each event
    src = sub(src, 'from queue import Queue\n', 'from queue import Queue, Empty\nimport fcntl\nimport select\n\nEVIOCGRAB = 0x40044590  # rackthing: exclusive access to an input device\n', 'buttons queue import')
    src = sub(src, """        self.stopper = ThreadEvent()
        self.event_q: Queue[DeviceEvent] = Queue()
        self.threads: list[Thread] = []
""", """        self.stopper = ThreadEvent()
        self.event_q: Queue[DeviceEvent] = Queue()
        self.threads: list[Thread] = []
        self.grab = False  # rackthing: set by Buttons from 'Also send buttons to the page'
""", 'listener init')
    src = sub(src, """        while not self.stopper.is_set():
            while not self.event_q.empty():
                if self.stopper.is_set():
                    break
                evt: DeviceEvent = self.event_q.get()
                if platform.system() == 'Darwin':
                    callback = self.callback
                else:
                    callback = self.watchers[evt.device]
                callback(evt.event)
                time.sleep(0.1)
            if self.stopper.is_set():
                break
            time.sleep(0.1)
""", """        while not self.stopper.is_set():
            try:
                evt: DeviceEvent = self.event_q.get(timeout=0.1)
            except Empty:
                continue
            if self.stopper.is_set():
                break
            if platform.system() == 'Darwin':
                callback = self.callback
            else:
                callback = self.watchers[evt.device]
            callback(evt.event)
""", 'listener event loop')
    src = sub(src, """        with open(device, "rb") as in_file:
            event = in_file.read(EVENT_SIZE)
            while event and not self.stopper.is_set():
                if self.stopper.is_set():
                    break
                (_sec, _usec, etype, code, value) = struct.unpack(EVENT_FORMAT, event)

                event_str = self.translate_event(etype, code, value)
                self.event_q.put(DeviceEvent(device, event_str))
                if self.stopper.is_set():
                    break
                event = in_file.read(EVENT_SIZE)
""", """        # unbuffered, and waiting in short steps: a stopped listener (Home Assistant settings saved) lets go of
        # the buttons right away, instead of holding them until the next press and swallowing it
        with open(device, "rb", buffering=0) as in_file:
            grabbed = self.grab_device(in_file, device)
            while not self.stopper.is_set():
                if not select.select([in_file], [], [], 0.25)[0]:
                    continue
                event = in_file.read(EVENT_SIZE)
                if not event or self.stopper.is_set():
                    break
                if not grabbed:  # the stopped listener may not have let go yet
                    grabbed = self.grab_device(in_file, device, quiet=True)
                (_sec, _usec, etype, code, value) = struct.unpack(EVENT_FORMAT, event)

                event_str = self.translate_event(etype, code, value)
                if event_str != 'UNKNOWN':  # key releases and sync markers
                    self.event_q.put(DeviceEvent(device, event_str))
""", 'listener read loop')
    src = sub(src, """    def translate_event(self, etype: int, code: int, value: int) -> str:""", """    def grab_device(self, in_file, device: str, quiet: bool = False) -> bool:
        \"\"\"Exclusive access, so X doesn't also turn these buttons into keypresses for the page\"\"\"
        if not self.grab:
            return True
        try:
            fcntl.ioctl(in_file, EVIOCGRAB, 1)
            self.log.info(f'Buttons on {device} now only control the kiosk')
            return True
        except OSError as ex:
            if not quiet:
                self.log.info(f'Could not claim {device} yet ({ex}); will retry')
            return False

    def translate_event(self, etype: int, code: int, value: int) -> str:""", 'listener grab')
    src = sub(src, """            self.listener = ButtonListener(logger=self.log, watchers={
                self.dev_buttons: self.handle_button,
                self.dev_knob: self.handle_button,
            })
""", """            self.listener = ButtonListener(logger=self.log, watchers={
                self.dev_buttons: self.handle_button,
                self.dev_knob: self.handle_button,
            })
            self.listener.grab = not self.cfg('buttons_to_page', False)
""", 'buttons grab setting')
    start = src.index('    def handle_button(self, pressed_key: str):')
    end = src.index("            self.log.exception(f'Exception while handling a button press: {ex}')\n", start)
    end += len("            self.log.exception(f'Exception while handling a button press: {ex}')\n")
    src = src[:start] + NEW_HANDLE_BUTTON + src[end:]
    return src


MONITOR_JS = r'''(function (state) {
  function box(id, css) {
    var e = document.getElementById(id);
    if (!e) { e = document.createElement('div'); e.id = id; e.setAttribute('style', css); (document.body || document.documentElement).appendChild(e); }
    return e;
  }
  function drop(id) { var e = document.getElementById(id); if (e) { e.remove(); } }
  var a = state && state.alert, h = state && state.health;
  if (a) {
    var b = box('__crm_alert', 'position:fixed;left:0;right:0;top:0;z-index:2147483646;pointer-events:none;background:#b3261e;color:#fff;font:600 22px/1.25 system-ui,sans-serif;padding:12px 18px;box-shadow:0 2px 12px rgba(0,0,0,.5)');
    var key = a.title + '|' + a.sub;
    if (b.getAttribute('data-k') !== key) {
      b.textContent = '';
      var t = document.createElement('div'); t.textContent = a.title; b.appendChild(t);
      var s = document.createElement('div'); s.textContent = a.sub;
      s.setAttribute('style', 'font-weight:400;font-size:15px;opacity:.9;margin-top:2px'); b.appendChild(s);
      b.setAttribute('data-k', key);
    }
  } else { drop('__crm_alert'); }
  if (h) {
    var c = box('__crm_health', 'position:fixed;left:10px;bottom:10px;z-index:2147483646;pointer-events:none;background:#3a2a05;color:#fac775;border:1px solid #854f0b;border-radius:8px;font:500 14px/1.3 system-ui,sans-serif;padding:6px 10px');
    c.textContent = h;
  } else { drop('__crm_health'); }
  return 'ok';
})(__STATE__)'''


STATUS_PAGE = r'''<!DOCTYPE html>
<html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Rack status</title>
<style>
html,body{margin:0;height:100%;background:#0a0f14;color:#e3e9ef;font-family:system-ui,-apple-system,"Segoe UI",Roboto,Arial,sans-serif}
body{display:flex;flex-direction:column;padding:14px 16px;box-sizing:border-box;gap:10px}
header{display:flex;align-items:center;justify-content:space-between;gap:10px}
h1{font-size:22px;font-weight:600;margin:0}
.pill{font-size:14px;padding:3px 10px;border-radius:999px;background:rgba(63,182,139,.16);color:#5dcaa5}
.pill.bad{background:rgba(229,83,75,.18);color:#f09595}
.meta{color:#8d9aa8;font-size:13px}
.health{color:#fac775;font-size:14px}
.health:empty{display:none}
#grid{flex:1;display:grid;gap:8px;min-height:0}
.tile{border-radius:8px;padding:8px 12px;display:flex;flex-direction:column;justify-content:space-between;min-width:0;border:1px solid #1d4b3a;background:#13261f}
.tile.down{background:#3a1517;border-color:#a32d2d}
.tile.pending{background:#161d26;border-color:#2b3746}
.name{font-size:18px;font-weight:600;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.detail{font-size:14px;color:#5dcaa5;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.down .name{color:#fcebeb}
.down .detail{color:#f09595}
.pending .detail{color:#8d9aa8}
.empty{color:#8d9aa8;font-size:18px;margin:auto;text-align:center;max-width:32em}
a.tile{text-decoration:none;color:inherit;-webkit-tap-highlight-color:transparent}
a.tile .name::after{content:" \203A";color:#8d9aa8;font-weight:400}
a.tile:active{filter:brightness(1.35)}
</style></head><body>
<header><div style="display:flex;align-items:center;gap:10px"><h1>Rack status</h1><span id="pill" class="pill"></span></div><span id="meta" class="meta"></span></header>
<div id="health" class="health"></div>
<div id="grid"></div>
<script>
(function () {
  var grid = document.getElementById('grid'), pill = document.getElementById('pill');
  var meta = document.getElementById('meta'), health = document.getElementById('health');
  function dur(s) { if (s < 60) { return 'under a minute'; } var m = Math.floor(s / 60);
    if (m < 60) { return m + ' min'; } return Math.floor(m / 60) + ' h ' + (m % 60) + ' min'; }
  function draw(d) {
    grid.textContent = '';
    var n = d.checks.length, down = 0;
    if (!n) {
      var e = document.createElement('div'); e.className = 'empty';
      e.textContent = 'No checks yet. Add them on the config page, Status Board tab.';
      grid.appendChild(e); grid.style.gridTemplateColumns = '1fr'; grid.style.gridTemplateRows = '1fr';
      pill.style.display = 'none';
    } else {
      var cols = n <= 4 ? 2 : (n <= 9 ? 3 : 4);
      grid.style.gridTemplateColumns = 'repeat(' + cols + ',minmax(0,1fr))';
      grid.style.gridTemplateRows = 'repeat(' + Math.ceil(n / cols) + ',1fr)';
      pill.style.display = '';
    }
    d.checks.forEach(function (k) {
      var web = k.kind === 'http' && /^https?:\/\//i.test(k.target || '');
      var t = document.createElement(web ? 'a' : 'div'); t.className = 'tile ' + k.state;
      if (web) { t.href = k.target; t.title = 'Open ' + k.target; }  // tap a web check to open it
      var a = document.createElement('div'); a.className = 'name'; a.textContent = k.name;
      var b = document.createElement('div'); b.className = 'detail';
      b.textContent = k.state === 'down' ? (k.detail + ' \u00b7 down ' + dur(k.for_s)) : k.detail;
      if (k.state === 'down') { down++; }
      t.appendChild(a); t.appendChild(b); grid.appendChild(t);
    });
    pill.textContent = d.up + ' of ' + d.total + ' up';
    pill.className = 'pill' + (down ? ' bad' : '');
    health.textContent = (d.health && d.health.length) ? ('Display: ' + d.health.join(', ')) : '';
    meta.textContent = 'updated ' + new Date().toLocaleTimeString([], {hour: '2-digit', minute: '2-digit', second: '2-digit'});
  }
  function load() {
    fetch('/status.json', {cache: 'no-store'}).then(function (r) { return r.json(); })
      .then(draw).catch(function () { meta.textContent = 'kiosk not responding'; });
  }
  load(); setInterval(load, 5000);
})();
</script></body></html>
'''


WEBSERVER_METHODS = '''    def get_web_status(self, _request: web.Request) -> web.Response:
        \"\"\"RackThing: the status board page (it polls /status.json)\"\"\"
        return web.Response(text=STATUS_PAGE, content_type='text/html', headers={'Cache-Control': 'no-store'})

    def get_web_status_json(self, _request: web.Request) -> web.Response:
        \"\"\"RackThing: status board results and display health\"\"\"
        try:
            data = self.buttons.status_snapshot()
        except Exception as ex:  # older or missing buttons module
            data = {'checks': [], 'up': 0, 'total': 0, 'health': [], 'error': str(ex)}
        return web.Response(text=json.dumps(data), content_type='application/json', headers={'Cache-Control': 'no-store'})

'''


def patch_mod_webserver(src: str) -> str:
    src = sub(src, '#!/usr/bin/env python3\n\"\"\"\nWebserver and API\n\"\"\"\n',
              f'#!/usr/bin/env python3\n\"\"\"\nWebserver and API\n\"\"\"\n{MARKER}\n', 'webserver header')
    src = sub(src, "from config import Config\n",
              "from config import Config\n\n# rackthing: the status board page\nSTATUS_PAGE = r'''" + STATUS_PAGE + "'''\n", 'webserver status page')
    src = sub(src, "            web.get('/devtools', self.page_renderer.get_web_devtools),  # pyright: ignore[reportArgumentType]\n",
              "            web.get('/devtools', self.page_renderer.get_web_devtools),  # pyright: ignore[reportArgumentType]\n"
              "            web.get('/status', self.get_web_status),  # pyright: ignore[reportArgumentType]\n"
              "            web.get('/status.json', self.get_web_status_json),  # pyright: ignore[reportArgumentType]\n",
              'webserver routes')
    src = sub(src, """            if 'url' in changed_params:
                self.log.info('Applying URL update without restarting chromium')
                self.chromium.chromium_navigate(self.config.get('url'))
""", """            if 'url' in changed_params or 'home_page' in changed_params:
                self.log.info('Applying URL update without restarting chromium')
                self.chromium.chromium_navigate(self.buttons.home_site())  # rackthing: the status board or the custom URL
""", 'webserver home page')
    src = sub(src, "    def get_novnc_files(self, request: web.Request) -> web.Response:\n",
              WEBSERVER_METHODS + "    def get_novnc_files(self, request: web.Request) -> web.Response:\n", 'webserver handlers')
    src = sub(src, """        elif action == 'Restart Kiosk Service':""", """        elif action == 'Reload Page':
            self.log.info('Reloading the kiosk page')  # rackthing: config page, Reload page
            try:
                self.buttons.reload_page()
            except Exception as ex:
                self.log.warning(f'Could not reload the page: {ex}')
                return web.Response(status=503, text='The browser did not answer')

        elif action == 'Restart Kiosk Service':""", 'webserver reload action')
    return src


CHROMIUM_HELPER = """

def crm_home_url(config) -> str:
    \"\"\"rackthing: the page the kiosk starts on: the status board, unless Home & Browser -> Home page is Custom URL\"\"\"
    try:
        if config.get('home_page') == 'url':
            return config.get('url')
    except KeyError:
        return config.get('url')
    return 'http://localhost/status'


CRM_BACKLIGHT = '/sys/devices/platform/backlight/backlight/aml-bl/brightness'
CRM_BACKLIGHT_HOLD = '/run/crm-backlight-hold'


def crm_write(path: str, text: str) -> bool:
    try:
        with open(path, 'w', encoding='utf-8') as f:
            f.write(text)
        return True
    except OSError:
        return False


def crm_brightness() -> str:
    # what the backlight service writes when the screen is on (the kiosk's own translated value)
    try:
        with open('/etc/kiosk/config.sh', encoding='utf-8') as f:
            for line in f:
                if line.startswith('BRIGHTNESS='):
                    value = line.split('=', 1)[1].strip().strip('"')
                    if value.isdigit():
                        return value
    except OSError:
        pass
    return '100'


def crm_display_setup(script):
    # setup_display.sh resets the display's scaler. For a moment the panel gets no picture and, with the
    # backlight on, washes to static and purple. So: backlight off (the backlight service honours the hold),
    # the script without its own "backlight on" line, a black picture, a moment to settle, backlight back on
    held = crm_write(CRM_BACKLIGHT_HOLD, '')
    crm_write(CRM_BACKLIGHT, '0')
    try:
        try:
            text = Path(script).read_text(encoding='utf-8')
        except OSError:
            text = None
        if text is None:
            subprocess.run(script, check=False)
        else:
            lines = [line for line in text.splitlines() if 'aml-bl/brightness' not in line]
            subprocess.run(['bash', '-s'], input='\\n'.join(lines) + '\\n', text=True, check=False)
        crm_blank_screen()
        time.sleep(0.5)
    finally:
        if held:
            try:
                os.remove(CRM_BACKLIGHT_HOLD)
            except OSError:
                pass
        crm_write(CRM_BACKLIGHT, crm_brightness())


def crm_blank_screen():
    # Black out the framebuffer: after setup_display.sh it still holds the boot logo, read in the new 32-bit format
    try:
        with open('/dev/fb0', 'r+b', buffering=0) as fb:
            chunk = bytes(65536)
            for _ in range(512):  # at most 32 MB; the Car Thing's is 1.5 MB
                try:
                    if not fb.write(chunk):
                        break
                except OSError:  # the end of the framebuffer
                    break
    except OSError:
        pass


def crm_chromium_args(args: list, low_memory: bool) -> list:
    \"\"\"RackThing: Chromium honours only the last --disable-features, and the kiosk passes two,
    so merge them into one; in low memory mode add the flags that keep fewer pages and processes in memory\"\"\"
    features, kept = [], []
    for arg in args:
        if arg.startswith('--disable-features='):
            features += [f for f in arg.split('=', 1)[1].split(',') if f]
        else:
            kept.append(arg)
    if low_memory:
        features.append('BackForwardCache')  # don't keep the previous site in memory after switching
        kept += ['--enable-low-end-device-mode', '--disable-site-isolation-trials', '--renderer-process-limit=2']
    if features:
        kept.append('--disable-features=' + ','.join(dict.fromkeys(features)))
    return kept
"""


def patch_setup_backlight(src: str) -> str:
    first = src.index('\n') + 1
    src = src[:first] + MARKER + '\n' + src[first:]
    # checking the display state 5 times a second launches xset+grep+awk each time; once a second is enough
    src = sub(src, 'CHECK_TIME=0.2\n', 'CHECK_TIME=1  # rackthing: was 0.2\n', 'backlight poll')
    # the kiosk holds the backlight off while it resets the display (the panel flashes otherwise); a hold
    # older than 20 seconds is ignored, so a crash can't leave the screen dark
    return sub(src, '''	if [ "$DISPLAY_STATUS" == "Off" ]; then
''', '''	HOLD=/run/crm-backlight-hold
	if [ -e "$HOLD" ] && [ $(( $(date +%s) - $(stat -c %Y "$HOLD" 2>/dev/null || echo 0) )) -lt 20 ]; then
		echo 0 > $BACKLIGHT  # rackthing: the kiosk is resetting the display
	elif [ "$DISPLAY_STATUS" == "Off" ]; then
''', 'backlight hold')


def patch_mod_chromium(src: str) -> str:
    first = src.index('\n') + 1
    src = src[:first] + MARKER + '\n' + src[first:]
    src = sub(src, """        else:
            chromium_args = display_args + performance_args + security_args + input_args + interface_args + debugging_args + [
                f'--disk-cache-dir={disk_cache_dir}',
                f'--user-data-dir={user_data_dir}',
                f'--kiosk {chr_args}',
                f'--app={url}',
            ]
""", """        else:
            # rackthing: a small disk cache instead of none, so switching sites is quicker
            cache_args = []
            try:
                cache_mb = int(self.config.get('browser_cache_mb') or 0)
            except (KeyError, TypeError, ValueError):
                cache_mb = 0
            if cache_mb > 0:
                disk_cache_dir = Path('/var/cache/crm-chromium')
                try:
                    disk_cache_dir.mkdir(parents=True, exist_ok=True)
                    cache_args = [f'--disk-cache-size={cache_mb * 1024 * 1024}']
                except OSError as ex:
                    self.log.warning(f'Browser cache folder unavailable, running without a cache: {ex}')
                    disk_cache_dir = Path('/dev/null')
            chromium_args = display_args + performance_args + security_args + input_args + interface_args + debugging_args + [
                f'--disk-cache-dir={disk_cache_dir}',
                *cache_args,
                f'--user-data-dir={user_data_dir}',
                f'--kiosk {chr_args}',
                f'--app={url}',
            ]
            try:
                low_memory = bool(self.config.get('low_memory'))
            except KeyError:
                low_memory = False
            chromium_args = crm_chromium_args(chromium_args, low_memory)
""", 'chromium cache')
    src = sub(src, "from mod_common import ModService\n", "from mod_common import ModService\n" + CHROMIUM_HELPER, 'chromium helper')
    src = sub(src, """        cs_script = Path('/scripts/setup_display.sh')
        if cs_script.is_file():
            subprocess.run(cs_script, check=False)
""", """        cs_script = Path('/scripts/setup_display.sh')
        if cs_script.is_file():
            crm_display_setup(cs_script)  # rackthing: backlight off while the display resets (no flash at start)
""", 'chromium display setup')
    src = sub(src, "        url: str = self.config.get('url')\n",
              "        url: str = crm_home_url(self.config)  # rackthing: the status board, unless set otherwise\n", 'chromium start page')
    return src


PATCHES = {
    'config_schema.py': patch_config_schema,
    'page_renderer.py': patch_page_renderer,
    'mod_buttons.py': patch_mod_buttons,
    'mod_chromium.py': patch_mod_chromium,
    'setup_backlight.sh': patch_setup_backlight,
    'mod_webserver.py': patch_mod_webserver,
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
        for prefix in MARKER_PREFIXES:
            if line.startswith(prefix):
                return line[len(prefix):].strip()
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
    if cfg.get('ui_theme') == 'original':
        cfg['ui_theme'] = 'dark'
        notes.append('Config Page Theme: Original is gone, set to Dark')
    if cfg.get('knob_action') == 'cycle':
        cfg['knob_action'] = 'wheel'
        notes.append('Knob: Cycle sites is now the Site wheel')
    if 'knob_press' in cfg:
        del cfg['knob_press']
        notes.append('Knob press setting removed (Button 5 is the Home button now)')
    xorg = read(XORG_CONF) or ''
    landscape_x = any(line.strip().replace('\t', ' ').split() [:3] == ['Option', '"Rotate"', '"CW"'] for line in xorg.splitlines())
    if landscape_x and cfg.get('screen_rotate', 'None') == 'None':
        cfg['screen_rotate'] = 'CW'
        notes.append('Screen Rotation set to Clockwise (the landscape image), so saving a Screen setting keeps landscape')
    if renderer_was_landscape and 'viewer_orientation' not in cfg:
        cfg['viewer_orientation'] = 'landscape'
        notes.append('Web Viewer Orientation set to Landscape (matches the 0.1 viewer patch)')
    if notes and not check:
        backup = CONFIG_JSON + '.crm-backup'
        if not os.path.exists(backup):
            shutil.copy2(CONFIG_JSON, backup)
        write_atomic(CONFIG_JSON, json.dumps(cfg, indent=4), mode_from=CONFIG_JSON)  # same layout as the kiosk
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



def current_is_replaceable(name: str, current: str, stock: str):
    """May we overwrite this file? Only if it's the original, ours, or what the 0.1 patches made"""
    if current == stock:
        return True, 'original'
    ver = installed_version(current)
    if ver:
        return True, f'RackThing {ver}'
    if name == 'page_renderer.py' and current == stock.replace(VIEWER_STOCK_LINE, VIEWER_V01_LINE, 1):
        return True, 'RackThing 0.1 viewer patch'
    if any(sig in current for sig in V01_SIGNATURES.get(name, [])):
        return True, 'RackThing 0.1 patches'
    return False, 'changed by something else (a kiosk update to a newer version?)'


def detect_target(arg):
    if arg:
        return arg, os.path.abspath(arg) == CARTHING_DIR
    if os.path.isfile(os.path.join(CARTHING_DIR, 'mod_buttons.py')):
        return CARTHING_DIR, True
    if os.path.isdir(HOST_REPO) or os.path.isfile(RULES_V4):
        return HOST_DIR, False
    sys.exit('This is neither the Car Thing (/scripts) nor the kiosk host (/repo). Use --target DIR to patch a scripts folder.')


def write_atomic(path: str, text: str, mode_from: str = None):
    tmp = path + '.crm-tmp'
    with open(tmp, 'w', encoding='utf-8') as f:
        f.write(text)
    if mode_from and os.path.exists(mode_from):
        shutil.copymode(mode_from, tmp)
    os.replace(tmp, path)


def install_files(folder: str, on_carthing: bool, check: bool, force: bool, restart: bool = True, autofix: bool = False,
                  bootlogo: bool = False) -> int:
    print(f'RackThing {VERSION}: {"checking" if check else "installing"} in {folder}')
    plan = {}
    renderer_was_landscape = False
    for name, patch in PATCHES.items():
        path = os.path.join(folder, name)
        current = read(path)
        if current is None:
            print(f'  {name}: missing. Nothing changed.')
            return 1
        stock, where = find_stock(folder, name)
        if stock is None:
            print(f'  {name}: no original v2.0 copy found (looked at: {where}). Nothing changed.')
            print('  This installer only patches superbird-debian-kiosk v2.0 / v2.0.1.')
            return 1
        ok, what = current_is_replaceable(name, current, stock)
        if not ok and not force:
            print(f'  {name}: {what}. Nothing changed.')
            print('  If you are sure, run again with --force to replace it with the patched v2.0 file.')
            return 1
        if name == 'page_renderer.py' and what.endswith('0.1 viewer patch'):
            renderer_was_landscape = True
        try:
            new = patch(stock)
        except PatchError as ex:
            print(f'  {name}: {ex}. Nothing changed.')
            return 1
        state = 'already up to date' if current == new else f'replacing: {what}'
        print(f'  {name}: original from {where}; {state}')
        plan[name] = (path, stock, new, current != new)

    if check:
        if on_carthing:
            for note in migrate_config(True, renderer_was_landscape):
                print(f'  config: would {note}')
            if folder == CARTHING_DIR:
                install_zram(True)
            if bootlogo:
                install_bootlogo(True)
            if autofix:
                print('  auto re-apply: would set up (re-applies after kiosk updates, checked at every boot)')
        print('Check only, nothing changed.')
        return 0

    # compile every new file before replacing any, so a failure leaves everything as it was
    for name, (path, stock, new, changed) in plan.items():
        if not changed or not name.endswith('.py'):
            continue
        tmp = path + '.crm-new.py'
        with open(tmp, 'w', encoding='utf-8') as f:
            f.write(new)
        good = py_compile_ok(tmp)
        os.remove(tmp)
        if not good:
            print(f'  {name}: patched file does not compile. Nothing changed.')
            return 1
    for name, (path, stock, new, changed) in plan.items():
        if not os.path.exists(path + STOCK_SUFFIX):
            write_atomic(path + STOCK_SUFFIX, stock)
        if changed:
            write_atomic(path, new, mode_from=path)
    if on_carthing:
        for note in migrate_config(False, renderer_was_landscape):
            print(f'  config: {note}')
        if folder == CARTHING_DIR:
            install_zram(False)
        if bootlogo:
            install_bootlogo(False)
        if autofix:
            install_autofix(True)
        if restart:
            restart_kiosk(False)
    print('Done. Set sites on the config page, Kiosk Sites tab.')
    return 0


def uninstall_files(folder: str, on_carthing: bool, check: bool) -> int:
    print(f'RackThing {VERSION}: {"checking uninstall" if check else "uninstalling"} in {folder}')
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
        ok, what = current_is_replaceable(name, current or '', stock)
        if current is not None and not ok:
            print(f'  {name}: {what}; left as is')
            continue
        print(f'  {name}: restoring original (from {where})')
        if not check:
            write_atomic(path, stock, mode_from=path)
        restored += 1
    if on_carthing:
        if folder == CARTHING_DIR:
            remove_bootlogo(check)  # before remove_autofix, which deletes the folder holding the saved original
        remove_autofix(check)
        remove_zram(check)
        if folder == CARTHING_DIR:
            remove_leftovers(check)
    if on_carthing and restored:
        if os.path.exists(CONFIG_JSON + '.crm-backup'):
            print(f'  your settings from before install are saved in {CONFIG_JSON}.crm-backup')
        restart_kiosk(check)
    print('Check only, nothing changed.' if check else 'Done.')
    return 0


# ---------------------------------------------------------------------------------------------
# host Pi: port forwards
# ---------------------------------------------------------------------------------------------

def fixed_rules(text: str, keep_devtools: bool):
    """Forward on every interface except the Car Thing's USB link; optionally drop the DevTools forward"""
    out, notes = [], []
    for line in text.splitlines(keepends=True):
        if not keep_devtools and f'--dport {DEVTOOLS_PORT}' in line and '192.168.7.2' in line:
            notes.append('removed DevTools forward: ' + line.strip())
            continue
        if line.startswith('-A PREROUTING') and ' -i wlan0 ' in line and 'DNAT' in line:
            line = line.replace(' -i wlan0 ', ' ! -i usb0 ')
            notes.append('Ethernet + Wi-Fi: ' + line.strip())
        out.append(line)
    return ''.join(out), notes


def apply_rules():
    with open(RULES_V4, 'rb') as rules:
        subprocess.run(['iptables-restore'], stdin=rules, check=True)


def host_install(check: bool, keep_devtools: bool, autofix: bool = False) -> int:
    print(f'RackThing {VERSION}: {"checking" if check else "setting up"} the host Pi')
    status = 0
    # 1. port forwards
    rules = read(RULES_V4)
    if rules is None:
        print(f'  {RULES_V4} not found: skipped the port forward fix (is this the kiosk host?)')
        status = 1
    else:
        new, notes = fixed_rules(rules, keep_devtools)
        if keep_devtools and f'--dport {DEVTOOLS_PORT}' not in rules:
            print('  note: the DevTools forward is already gone; --keep-devtools does not add it back')
        if new == rules:
            print('  port forwards: already set')
        else:
            for note in notes:
                print(f'  port forwards: {"would apply " if check else ""}{note}')
            if not check:
                if not os.path.exists(RULES_V4 + '.crm-backup'):
                    shutil.copy2(RULES_V4, RULES_V4 + '.crm-backup')
                write_atomic(RULES_V4, new, mode_from=RULES_V4)
                try:
                    apply_rules()
                    print('  port forwards: loaded')
                except Exception as ex:
                    print(f'  port forwards: saved, but loading them failed ({ex}). They load at next boot.')
                    status = 1
    # 2. undo patches an older version put in /repo (the Car Thing never reads them)
    if os.path.isdir(HOST_DIR):
        for name in PATCHES:
            path = os.path.join(HOST_DIR, name)
            current = read(path)
            stock, where = find_stock(HOST_DIR, name)
            if current is None or stock is None or current == stock:
                continue
            ok, what = current_is_replaceable(name, current, stock)
            if not ok:
                continue
            print(f'  /repo: {"would restore" if check else "restoring"} original {name} (was {what})')
            if not check:
                write_atomic(path, stock, mode_from=path)
        for leftover in sorted(os.listdir(HOST_DIR)):
            if leftover.endswith(STOCK_SUFFIX):
                print(f'  /repo: {"would remove" if check else "removing"} {leftover}')
                if not check:
                    os.remove(os.path.join(HOST_DIR, leftover))
    if autofix and check:
        print('  auto re-apply: would set up (re-applies whenever the port forward rules are rewritten)')
    elif autofix:
        install_autofix(False, keep_devtools)
    print('Check only, nothing changed.' if check else 'Done.')
    return status


def host_uninstall(check: bool) -> int:
    print(f'RackThing {VERSION}: {"checking uninstall" if check else "uninstalling"} on the host Pi')
    remove_autofix(check)
    backup = RULES_V4 + '.crm-backup'
    if not os.path.exists(backup):
        print('  port forwards: no backup from this installer, left as is')
    else:
        print(f'  port forwards: {"would restore" if check else "restoring"} the originals from {backup}')
        print('  note: the original forwards only work over Wi-Fi (wlan0)')
        if not check:
            shutil.copy2(backup, RULES_V4)
            try:
                apply_rules()
            except Exception as ex:
                print(f'  loading them failed ({ex}). They load at next boot.')
    print('Check only, nothing changed.' if check else 'Done.')
    return 0


# ---------------------------------------------------------------------------------------------
# automatic re-apply after kiosk updates
# ---------------------------------------------------------------------------------------------

# These keep the project's old name (carthing-rack-monitor) on purpose: installs from before the rename
# already use them, and renaming the services would need a systemd reload, which the Car Thing refuses.
PERSIST_DIR = '/opt/carthing-rack-monitor'
UNIT_DIR = '/etc/systemd/system'
SETTINGS_FILE = 'settings.json'

CARTHING_UNITS = {
    'crm-reapply.service': """[Unit]
Description=carthing-rack-monitor: put the kiosk changes back after a kiosk update
Before=kiosk.service

[Service]
Type=oneshot
ExecStart=/usr/bin/python3 /opt/carthing-rack-monitor/crm_install.py --reapply

[Install]
WantedBy=multi-user.target
""",
}

HOST_UNITS = {
    'crm-forwards.service': """[Unit]
Description=carthing-rack-monitor: keep the Car Thing port forwards working on every network interface
After=netfilter-persistent.service

[Service]
Type=oneshot
ExecStart=/usr/bin/python3 /opt/carthing-rack-monitor/crm_install.py --reapply

[Install]
WantedBy=multi-user.target
""",
    'crm-forwards.path': """[Unit]
Description=carthing-rack-monitor: watch the port forward rules (a kiosk update rewrites them)

[Path]
PathChanged=/etc/iptables/rules.v4
Unit=crm-forwards.service

[Install]
WantedBy=multi-user.target
""",
}


RELOAD_REFUSED = 'not enough space available on /run/systemd'


def systemctl(*args):
    r = subprocess.run(['systemctl', *args], check=False, capture_output=True, text=True)
    err = (r.stderr or '').strip()
    # the Car Thing's /run has no size limit, which its kernel reports as 0 bytes free, so systemd refuses to reload
    # (and then warns that unit files changed on disk); daemon_reload() explains that once, in plain words
    if err and RELOAD_REFUSED not in err and 'changed on disk' not in err:
        print('  systemctl: ' + err.splitlines()[-1])
    return r


def daemon_reload() -> bool:
    r = systemctl('daemon-reload')
    if getattr(r, 'returncode', 0) == 0:
        return True
    print('  note: systemd would not reload its services (the Car Thing reports its /run as full; it isn\'t).')
    print('        New or changed services take effect at the next reboot.')
    return False


def write_if_changed(path: str, text: str) -> bool:
    """Write a file only if its content differs, so re-running the installer doesn't touch systemd"""
    if read(path) == text:
        return False
    write_atomic(path, text)
    return True


def saved_settings() -> dict:
    try:
        with open(os.path.join(PERSIST_DIR, SETTINGS_FILE), encoding='utf-8') as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def install_autofix(on_carthing: bool, keep_devtools: bool = False):
    """Keep a copy of this installer outside the kiosk folders, plus a service that re-runs it"""
    os.makedirs(PERSIST_DIR, exist_ok=True)
    me = os.path.abspath(__file__)
    target = os.path.join(PERSIST_DIR, 'crm_install.py')
    if me != os.path.abspath(target):
        shutil.copy2(me, target)
    with open(os.path.join(PERSIST_DIR, SETTINGS_FILE), 'w', encoding='utf-8') as f:
        json.dump({'keep_devtools': bool(keep_devtools)}, f)
    units = CARTHING_UNITS if on_carthing else HOST_UNITS
    changed = [write_if_changed(os.path.join(UNIT_DIR, name), text) for name, text in units.items()]
    if any(changed):
        daemon_reload()
    systemctl('enable', *units.keys())
    if not on_carthing:
        systemctl('start', 'crm-forwards.path')
    what = 'after a kiosk update (checked at every boot)' if on_carthing else 'whenever something rewrites the port forwards'
    print(f'  auto re-apply: on, {what}')


def remove_autofix(check: bool):
    units = [n for n in list(CARTHING_UNITS) + list(HOST_UNITS) if os.path.exists(os.path.join(UNIT_DIR, n))]
    if not units and not os.path.isdir(PERSIST_DIR):
        return
    print(f'  auto re-apply: {"would remove" if check else "removing"} {", ".join(units) or "saved copy"}')
    if check:
        return
    if units:
        systemctl('disable', '--now', *units)
        for name in units:
            os.remove(os.path.join(UNIT_DIR, name))
        systemctl('daemon-reload')
    shutil.rmtree(PERSIST_DIR, ignore_errors=True)


ZRAM_SCRIPT_PATH = '/usr/local/sbin/crm-zram'
ZRAM_UNIT = 'crm-zram.service'
ZRAM_SCRIPT = """#!/usr/bin/python3
# carthing-rack-monitor: compressed swap in RAM (zram). Size from "swap_mb" in /etc/kiosk/config.json.
import json, os, subprocess, sys

DEV, SYS = '/dev/zram0', '/sys/block/zram0'


def write(name, value):
    with open(os.path.join(SYS, name), 'w') as f:
        f.write(str(value))


def active():
    with open('/proc/swaps') as f:
        return any(line.split()[0] == DEV for line in f.read().splitlines()[1:] if line.strip())


def stop():
    if os.path.exists(SYS) and active():
        subprocess.run(['swapoff', DEV], check=False)
    if os.path.exists(SYS):
        try:
            write('reset', 1)
        except OSError:
            pass


def start():
    try:
        with open('/etc/kiosk/config.json') as f:
            size_mb = int(json.load(f).get('swap_mb', 256))
    except (OSError, ValueError, TypeError):
        size_mb = 256
    if size_mb <= 0:
        stop()
        print('zram: off (swap_mb is 0)')
        return
    subprocess.run(['modprobe', 'zram'], check=False)
    if not os.path.exists(SYS):
        print('zram: not available in this kernel')
        return
    if active():
        print('zram: already on')
        return
    stop()
    try:
        with open(os.path.join(SYS, 'comp_algorithm')) as f:
            algorithms = f.read().replace('[', ' ').replace(']', ' ').split()
        for algorithm in ('lz4', 'lzo-rle', 'lzo'):
            if algorithm in algorithms:
                write('comp_algorithm', algorithm)
                break
    except OSError:
        pass
    write('disksize', size_mb * 1024 * 1024)
    subprocess.run(['mkswap', DEV], check=True, stdout=subprocess.DEVNULL)
    subprocess.run(['swapon', '-p', '100', DEV], check=True)
    for key, value in (('vm.swappiness', '100'), ('vm.page-cluster', '0')):
        subprocess.run(['sysctl', '-q', '-w', f'{key}={value}'], check=False)
    print(f'zram: {size_mb} MB of compressed swap on')


if __name__ == '__main__':
    stop() if sys.argv[1:] == ['stop'] else start()
"""
ZRAM_UNIT_TEXT = """[Unit]
Description=carthing-rack-monitor: compressed swap in RAM (zram)
Before=kiosk.service

[Service]
Type=oneshot
RemainAfterExit=yes
ExecStart=/usr/bin/python3 /usr/local/sbin/crm-zram
ExecStop=/usr/bin/python3 /usr/local/sbin/crm-zram stop

[Install]
WantedBy=multi-user.target
"""


def install_zram(check: bool):
    """Car Thing: compressed swap in RAM, sized from the Compressed swap setting"""
    if check:
        print('  zram: would set up compressed swap in RAM (crm-zram.service)')
        return
    os.makedirs(os.path.dirname(ZRAM_SCRIPT_PATH), exist_ok=True)
    changed = write_if_changed(ZRAM_SCRIPT_PATH, ZRAM_SCRIPT)
    os.chmod(ZRAM_SCRIPT_PATH, 0o755)
    changed = write_if_changed(os.path.join(UNIT_DIR, ZRAM_UNIT), ZRAM_UNIT_TEXT) or changed
    loaded = daemon_reload() if changed else True
    systemctl('enable', ZRAM_UNIT)
    if loaded:
        # start, not restart: restarting turns swap off, which drags everything in it back into memory.
        # A new size (Compressed swap setting) takes effect at the next reboot
        systemctl('start', ZRAM_UNIT)
    else:
        subprocess.run(['/usr/bin/python3', ZRAM_SCRIPT_PATH], check=False)  # turn it on now; the service takes over at boot
    print('  zram: compressed swap in RAM on (size: Home & Browser tab, Compressed swap in RAM)')


BROWSER_CACHE = '/var/cache/crm-chromium'


def remove_leftovers(check: bool):
    """Car Thing: the browser cache (up to 128 MB on a small disk) and the saved wheel labels"""
    site_info = os.path.join(os.path.dirname(CONFIG_JSON), 'crm_sites.json')
    if os.path.isdir(BROWSER_CACHE):
        print(f'  {"would remove" if check else "removing"} the browser cache ({BROWSER_CACHE})')
        if not check:
            shutil.rmtree(BROWSER_CACHE, ignore_errors=True)
    if os.path.exists(site_info):
        print(f'  {"would remove" if check else "removing"} the wheel labels ({site_info})')
        if not check:
            os.remove(site_info)


def remove_zram(check: bool):
    unit = os.path.join(UNIT_DIR, ZRAM_UNIT)
    if not os.path.exists(unit) and not os.path.exists(ZRAM_SCRIPT_PATH):
        return
    print(f'  zram: {"would remove" if check else "removing"} compressed swap')
    if check:
        return
    systemctl('disable', '--now', ZRAM_UNIT)
    for path in (unit, ZRAM_SCRIPT_PATH):
        if os.path.exists(path):
            os.remove(path)
    systemctl('daemon-reload')


def kiosk_is_running() -> bool:
    try:
        return subprocess.run(['systemctl', 'is-active', '--quiet', 'kiosk'], check=False).returncode == 0
    except Exception:
        return False


# ---------------------------------------------------------------------------------------------
# Car Thing boot logo: the RackThing logo in place of the kiosk image's Home Assistant icon
# ---------------------------------------------------------------------------------------------

# installer/bootlogo.bmp, compressed: 480x800 16-bit (R5G6B5), sideways like the kiosk's own so it's upright in landscape
BOOTLOGO_Z = """
eNrt3V9oVWfeL/D1nkpPwhGaiANpUE7i7khDUjyB7UUGNjS2djAQ0IAXtXgh+k6pYnEUvFBvKsEe8qbFSuiFUy/GIa2MaBEJHpB6
UWlaCGwvhLTQYg7t9I1SmXrRi17k4iTj22Oje6+19tpr76w18/k8zMXQrLVlPXxZf57n+T1bhsf+z/8Ilowt/u/E4v/+778FQddT
QfBvQVvw1NJ/WPzvaxb/ZM3DP3vo58W/++9B8D//6/9u+f3IkaBG/y0AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA
AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAg+55q/b79QudQ4WLv/d6+
FbaxU39AHHuC33fe7z1UupKhdm+DfoEo+9p/6L1Syl6TXwj3acvqvixmV34hyoXOrGZXfiHMW8HBYpbTK79QTaF1U+lKSX4hfz5r
P5359MovBBXHePOQXvmFoMJI76ZcpFd+4UkzvVfkF3L65puX9MovLNeVm2dn+YXH3dtwRX4hyOeMjTylV37h13oK8gv59GJwqCS/
kE+vd16RX8ip4aL8gm9X8gvN9fvYT8+Xixd7ewpfdF6o2PoiVvufLh1cPH5/obVwofPehv2Fmd7hvugx54u99zY82Ubb9RssuRhj
1uT20oXOt4JkI8jvlZbqzX3aUu3b2b72uxvKVZ/g3ylOyipU9ffIt9+xwotB1MqHexu2V8n9YKx/xbctY1XHsA4Wz7foJ6h0/4tK
79ud0U/glcef9hcGg9pWL1ar+3Go9PQafQWPe7k1PL1Dhaj8V6tylyxx1e/CX6j5DI/ZGPr16pnNXRHprXbHTP7WWn0u2P6C/oIg
9rqFuxHjNMNV7r0zvfX8m6pXz+uRYPiV/aEznz9tSZL906W36vo3nQ9O1/E2Dv86wvZX2FQKQr82vVdqxN03iBjT8i0aop6Al1pf
X9iR96tmbF9r0MCvavd79Ro8dDlk9Le1EFYluvo8qzT+XWF1MAut+g2WPLM52chv9ffmZzY3+t814w4M/xC28jdsBLf6cQeLafy7
wndweUvHwaKwlFQfw51sD1vl0Ojn+iul132FhkVhK4A2rkmyO+GmUqP/XUurkvQcBEE55D53oepd7j9C1yx1BfVXsw2f1Vku6jkI
r71Rfb5i+NvpxjWNndW51PQchI3ihr3Jbg/NVv1fsN6JXNPoCxZEzZ98seIxg5FrDj9rb/ROLk8ZA4aI9QuVcxi15nBp3f6fg+T1
uLbHqOWzT34h4k1zrFDb3KtH7d3inoTpLceqhmkOFgTBvtban1PjVay8nCDBhda4u6h5/4XoLA731TrrY3n1q6CG3cP317CLi56D
IGIG5T9Ggzpr/f68bDb04iqI6Gfd0fb9hVr2cNkkvxBEzeCoNo+jXOOODc9snun9onOy/anW88Ge//qG/dZizcnvF2vH/tD7v2qu
3/6u+RsQxK3/fLC4rz3uqv9mNJWwIIg92vr4E+vGFd7xTE13iPsGvNRW9y3/1rSS6T3k7ReCOHMoq1VfXsk9C63fh0deifE0/PiO
YW+v4BP0f3p6huDRar3o8aAXg6zsOmrtICx3t7P2zFxcoW/Qn7n7QrD8e9ShmutdfNtyegXSO9yntyCIvetQ9UqUF1bgHdi6Qah0
Bw5bOfBSa+3V3xvRWs3bgKDyHOTaVwu8VcNMaONGsBLP0O8Uk6Xemy8ETRxHqlx3KnwP76fXNCO9dj2CKJX3497YWW+1yHqbfX8h
ntV9tX/zHW3f3sDZzt8b8YXYhgq1rxY4H2sWdZLn5j/rEAhqq0P1aIV+X1/8L9jlYrozJc21gmTe7ny4h1htY64bO39MJcOXi56a
oT6fttzbUHul5dH2i73J51ZuX6yuoTosBCs6FvXZYk262u7Fl4s9hVF3XciMwWBf+9udQ4X7ve8Un1m8t55+7F57udjXN1Z4u3Nf
e5eLBTm5OwMAAAAAAAAQZKDSTvqt0GpHbmiGxq3T37RYq+di79udL5v/DLnL769nVl7sNRca8pnfX/b9fr3T9YZ85nep/Vh0H4a8
5vdhBcwulx1ymt+lGtS+T0Ne87v0LnzepYec5vdK6e/FPS4+5DS/tdTCBLKW3ysl40mQ3/weKp1v0QOQz/zayQzynN84+zEBWc3v
RXdgyG1+D5W6dALkNL9XSvY1g/zm137ekN/8DpvHAbnNb7w9xYEs5tcYEiT1Umt6bbL9lc7WQl/f9hrza00/ZMn37QeL8gv59Urn
IfmF3Cq0no6V34L3X8igp9fEye+nViFBJg3HeA8edJkgyOb+LNHV3V0lCHI6wqyODmRX1EjSvQ2uEWTVTG94fieNHkFm9RRCK0F7
+4UM2x+a37tqUEKG3Q99fraTCmTZ5ZDvV1+4+0KGvRgyfnS56PpAkOmVSNXX7Vv3C/l8ej5dell6IdN+31ktvdYMQrZ9VuXZeZMV
g5Bx/7vKvfdg0ZgRBJleud/XV3mt0StGjCCj9izWw7vQOdxX+Xtza+FFlwhSdKiUXgtb43tvg1X6EOS6/vOhxSRvWlyz8GOxXLxc
fKd4sDjct3GNXoC81m+3/hfkF+RXfkF+5RfkF5BfkF/5BfmVX5BfkF/5BfmVX5BfQH5BfuUX5Fd+QX4B+QX5lV9YOa2FlW4quQMA
AAAAAAAAAADNdaFzpdvLrUHIfsKvd870Dhf7+vYXnl7TpbsgyMf6hcGgp/D47qN3N8gwZD+/37Y8U/Gvy8W3dBpkOr9PtR6q+vfl
4ou6DTKb3z3BM6FH3O/Vb5DV/N7bEHXM02v0HGQzv5sij/mxqOcgi/n9rD3OUS+16jvIXn7v98Y56kKnvoPs5fdgMc5RYwV9B3nN
b1+fvoO85tcYEuQ3vz2enyGD+R0qxDlqo+9XkMH8PtUa56g/6zrI5PyNd4refiGv+X16TfgRp0uftug5yOr6ox96vftCXvPbFQz3
Vfv7bb48Q+brb/QU3jNuBLnd//fblou9j9bxv1ea6X3KqgXIka7gpdbv2/+zfbT9RRcDAAAAAAAAAAAACLI6/3l76e/Fg8WZ3p7C
K51mLEOe1y8cWqyWsbFz0KWG3K4/OlT6j95vVc2AHK8fnOm1+zbkd/3v9tL37a465Hf9vhoakOf6G3YvgjzXz1ktwZDj+lfV614B
2a9ft8+XLMhtfp8pdekAyG39WF+iIb/5PV0ynwPyW7/dHRjym99NJX0A+d0/ZZ8VhpDb/H5hN1DIbX7NxIL85ne7N2DIbX6vlM5b
1w+JXOhMr/UULvYeLB6qOb+j5lFCZhRahwqH5Bdya09wsVd+Ib82dsbLb8EIMGRQayFOfj/1/Qoy6cdidH73uEyQzWfoNdGVoV0l
yKbByBHmYfOvILMuRzxBt1pBCJl1P2IcadLoEWTW/kJ4DSxXCLKrp2D1IOTVTG9Y/StjR5BlB0O+X91Vwx0y7XRI7asulwcy7OVW
X54hr36o+vb7ui9XkNO7r7rPkG3ftmw3agRBPqtwPFNlzOgV6YUM6wq+6HyvymoFq30hu15q/aKz8nNzufi9L86QotV96bWDxctV
q08eWvxiNdlebzNbC4KM1X9WqRLkF+RXfkF+5RfkV35BfkF+5RfkV35BfkF+5RfkV35BfuUX5BfkV35BfuUX5BeQX5Bf+QX5lV8I
at5dLE+t0KrHAAAAAAAAALLvxeCtiAZk1b0N5l+B/ALyC8gvyK/8gvwC8gvIL8gvIL+A/IL8yi/ILyC/gPyC/ALyC8gvyK/8gvwC
8gvIL8gvIL+A/ALyC7W735udVi7KL9QiKjHZavIL8gvyK78gv/IL8gvyK78gv/IL8iu/IL8gv/IL8iu/IL8gv/IL8iu/IL/yC/IL
8iu/IL/yC/ILPHSolJ0mvxCoPwnILyC/IL/yC/ILyC8gvyC/gPwC8gvyK78gv4D8AvIL8gvILyC/IL/yC/ILyC8gv5C6thOD8gs5
tXv+1enP+1fu97f23N8lv5A0v7vnS/M7RgdbVuLX3xhamG07Ib+QPL9L7dj03YFm//a7R0qLvyy/UG9+l9rh8T1NuwsPtvz0wcNf
lV9II7+758+Wn9/SjF/9ruPnT375zUf5LbS+0hne3tJhUDW/S+3qxMm2xv7mh/1ny49+71F+gXrzu3v+evmNocb94szIurlf/5r8
Qpr5XWq3J8435C7cP/r4L8kvpJ3fxbvw7NhIur+1p2Xn5JO/I7+Qfn6X2tpzNzvS+qXnugemK/2G/EJj8rt7/pvZmV1p/M7zW76Z
rfwL8guNyu9S2zn5XZ134YMHSlXPLr/QyPzunl+YXf1a0l/oCq5OhJ1bfqGx+V1qRy8luQvf7PhyKvy88guNz+/SXXh4b1DHTA35
hZXL71K7dmlVd9xzjw0t3Ik+o/xCs/K7eBe+8+aBOGd+cDze+eQXmpffpfbl1Nbu2mdqyC9kIb+759fNfXyk2jlXdXfciH8m+YVm
53ep/fzJv/c8ecaW3309W8tZ5BdWIr+LlXfmbh3vWna+F/bWeg75hZXJ71J79sap/l9mapwZr/14+YWk1s/Vn+DS/FIV2vNt1y4l
OVp+IUhcv/XaVP0JXqpCe6yc5Lj1c2NDegGSe2HvwmwaGa69nS1/1O/6Q31udqw91/z0fjmV3upi+Ne2f+hP5Wamd8dol4sOQXr1
bZJ8P07SFu6kXZsHCIL5gcpVbtJsx8qnvPVCQwwGPx5PY1Sp+jriRteXhsCoUgOyW5p/cNzVhcYbTn1UaWH2DWO90CR/69g8mV56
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
AAAAAAAAAAAAAAAAAAAAAMv9P6ZFqew=
"""
BOOTLOGO_ITEM = b'upgrade_success'  # the picture the kiosk's bootloader shows when it boots Debian
BOOTLOGO_BACKUP = os.path.join(PERSIST_DIR, 'bootlogo-original.bmp')
LOGO_DISK = '/sys/block/mmcblk0'
LOGO_MAGIC = b'AML_RES!'
LOGO_ITEM_FORMAT = '<IIIIIIIBBBB32s'  # magic, hcrc, size, start, end, next, dcrc, index, nums, type, comp, name
LOGO_ITEM_MAGIC = 0x27051956
LOGO_DCRC_AT = 24  # dcrc's place in an item header


def bootlogo_image() -> bytes:
    return zlib.decompress(base64.b64decode(''.join(BOOTLOGO_Z.split())))


def bmp_shape(data: bytes):
    if len(data) < 30 or data[:2] != b'BM':
        return None
    width, height, _planes, bpp = struct.unpack('<iiHH', data[18:30])
    return width, abs(height), bpp


def logo_entry(data: bytes):
    """(header offset, data start, size, dcrc) of the boot picture in a logo partition"""
    if data[8:16] != LOGO_MAGIC:
        raise PatchError('not a logo partition')
    pos, seen, size_item = 64, set(), struct.calcsize(LOGO_ITEM_FORMAT)
    while True:
        if pos in seen or pos + size_item > len(data):
            raise PatchError('its picture list looks damaged')
        seen.add(pos)
        magic, _hcrc, size, start, _end, nxt, dcrc, _i, _n, _t, _c, name = struct.unpack_from(LOGO_ITEM_FORMAT, data, pos)
        if magic != LOGO_ITEM_MAGIC or start + size > len(data):
            raise PatchError('its picture list looks damaged')
        if name.rstrip(b'\0') == BOOTLOGO_ITEM:
            return pos, start, size, dcrc
        if nxt == 0:
            raise PatchError('no boot picture in it')
        pos = nxt


@contextlib.contextmanager
def block_node(name: str, majmin: str):
    """A device file for a partition: the Car Thing's /dev only has the whole disk"""
    path = '/dev/' + name
    if os.path.exists(path) and stat.S_ISBLK(os.stat(path).st_mode):
        yield path
        return
    major, minor = (int(x) for x in majmin.split(':'))
    os.makedirs(PERSIST_DIR, exist_ok=True)
    node = os.path.join(PERSIST_DIR, '.logo-node')
    if os.path.lexists(node):
        os.remove(node)
    os.mknod(node, 0o600 | stat.S_IFBLK, os.makedev(major, minor))
    try:
        yield node
    finally:
        os.remove(node)


@contextlib.contextmanager
def logo_device():
    """The logo partition (the one that starts with AML_RES!), or None"""
    names = []
    for name in sorted(os.listdir(LOGO_DISK)) if os.path.isdir(LOGO_DISK) else []:
        entry = os.path.join(LOGO_DISK, name)
        # partitions only (the Car Thing's kernel names them logo, boot_a ...; others use mmcblk0p7 ...)
        if os.path.exists(os.path.join(entry, 'dev')) and (name == 'logo' or os.path.exists(os.path.join(entry, 'partition'))
                                                            or os.path.exists(os.path.join(entry, 'start'))):
            names.append(name)
    names.sort(key=lambda n: n != 'logo')  # the one named logo first; every one is still checked for AML_RES!
    for name in names:
        dev_file = os.path.join(LOGO_DISK, name, 'dev')
        with block_node(name, (read(dev_file) or '').strip()) as node:
            try:
                with open(node, 'rb') as f:
                    head = f.read(16)
            except OSError:
                continue
            if head[8:16] == LOGO_MAGIC:
                yield node
                return
    yield None


def write_logo_picture(dev: str, pos: int, start: int, picture: bytes, dcrc: int) -> bool:
    with open(dev, 'r+b') as f:
        f.seek(start)
        f.write(picture)
        f.seek(pos + LOGO_DCRC_AT)
        f.write(struct.pack('<I', dcrc))
        f.flush()
        os.fsync(f.fileno())
    with open(dev, 'rb') as f:
        f.seek(start)
        return f.read(len(picture)) == picture


def install_bootlogo(check: bool):
    """Car Thing: show the RackThing logo while it boots. The original picture is saved for --uninstall"""
    logo = bootlogo_image()
    with logo_device() as dev:
        if dev is None:
            print('  boot logo: no logo partition found, left as is')
            return
        with open(dev, 'rb') as f:
            data = f.read()
        try:
            pos, start, size, dcrc = logo_entry(data)
        except PatchError as ex:
            print(f'  boot logo: {ex}, left as is')
            return
        old = data[start:start + size]
        if old == logo:
            print('  boot logo: RackThing logo already')
            return
        if size != len(logo) or bmp_shape(old) != bmp_shape(logo):
            print(f'  boot logo: the boot picture is {bmp_shape(old)}, not the landscape kiosk\'s, left as is')
            return
        if check:
            print('  boot logo: would show the RackThing logo while it boots (original saved for --uninstall)')
            return
        os.makedirs(PERSIST_DIR, exist_ok=True)
        with open(BOOTLOGO_BACKUP + '.new', 'wb') as f:
            f.write(old)
        os.replace(BOOTLOGO_BACKUP + '.new', BOOTLOGO_BACKUP)
        new_dcrc = zlib.crc32(logo) & 0xFFFFFFFF if dcrc == zlib.crc32(old) & 0xFFFFFFFF else dcrc
        if write_logo_picture(dev, pos, start, logo, new_dcrc):
            print('  boot logo: the RackThing logo shows from the next start (--keep-boot-logo skips this)')
        else:
            print('  boot logo: WARNING the new picture did not read back the same. Run the installer again')


def remove_bootlogo(check: bool):
    if not os.path.exists(BOOTLOGO_BACKUP):
        return
    with open(BOOTLOGO_BACKUP, 'rb') as f:
        original = f.read()
    logo = bootlogo_image()
    with logo_device() as dev:
        if dev is None:
            print('  boot logo: no logo partition found, left as is')
            return
        with open(dev, 'rb') as f:
            data = f.read()
        try:
            pos, start, size, dcrc = logo_entry(data)
        except PatchError as ex:
            print(f'  boot logo: {ex}, left as is')
            return
        if data[start:start + size] != logo or len(original) != size:
            print('  boot logo: not the RackThing logo any more, left as is')
            return
        if check:
            print('  boot logo: would put the original back')
            return
        new_dcrc = zlib.crc32(original) & 0xFFFFFFFF if dcrc == zlib.crc32(logo) & 0xFFFFFFFF else dcrc
        if write_logo_picture(dev, pos, start, original, new_dcrc):
            os.remove(BOOTLOGO_BACKUP)
            print('  boot logo: original put back')
        else:
            print('  boot logo: WARNING the original did not read back the same. Run the uninstall again')


def reapply(folder: str, on_carthing: bool) -> int:
    """Run by the auto re-apply service: do nothing if everything is already in place"""
    if on_carthing:
        if all(installed_version(read(os.path.join(folder, n))) == VERSION for n in PATCHES):
            print(f'RackThing {VERSION}: kiosk changes in place')
            return 0
        print(f'RackThing {VERSION}: kiosk changes missing (kiosk update?), putting them back')
        return install_files(folder, True, False, False, restart=kiosk_is_running(), autofix=False)
    return host_install(False, bool(saved_settings().get('keep_devtools')), autofix=False)


def main():
    ap = argparse.ArgumentParser(description='RackThing installer: run it on the Car Thing and on the host Pi')
    ap.add_argument('--uninstall', action='store_true', help='undo what this installer changed')
    ap.add_argument('--check', action='store_true', help='show what would happen, change nothing')
    ap.add_argument('--keep-devtools', action='store_true', help='host: keep the LAN forward to Chromium DevTools (port 9223)')
    ap.add_argument('--force', action='store_true', help='Car Thing: replace kiosk files even if something else changed them')
    ap.add_argument('--target', help='patch this kiosk scripts folder instead of detecting the device')
    ap.add_argument('--no-autofix', action='store_true', help='skip the service that re-applies changes after kiosk updates')
    ap.add_argument('--keep-boot-logo', action='store_true', help='Car Thing: leave the boot logo as it is')
    ap.add_argument('--reapply', action='store_true', help=argparse.SUPPRESS)  # used by that service
    ap.add_argument('--version', action='version', version=VERSION)
    args = ap.parse_args()
    folder, on_carthing = detect_target(args.target)
    if not args.check and os.geteuid() != 0:
        sys.exit('Run with sudo.')
    autofix = not args.no_autofix and not args.target
    if args.reapply:
        return reapply(folder, on_carthing)
    if args.target or on_carthing:
        if args.uninstall:
            return uninstall_files(folder, on_carthing, args.check)
        return install_files(folder, on_carthing, args.check, args.force, autofix=autofix,
                             bootlogo=on_carthing and folder == CARTHING_DIR and not args.keep_boot_logo)
    if args.uninstall:
        return host_uninstall(args.check)
    return host_install(args.check, args.keep_devtools, autofix=autofix)


if __name__ == '__main__':
    sys.exit(main())
