#!/bin/sh
# Apply every patch, in order, to a stock superbird-debian-kiosk v2.0 Car Thing.
# Run ON THE CAR THING from this folder:  sudo sh apply_all.sh
# Requires xdotool for the back button's fallback:  sudo apt install -y xdotool
set -e
cd "$(dirname "$0")"
B=/scripts/mod_buttons.py
python3 01_buttons_browser.py "$B"
python3 02_back_button_tabs.py "$B"
sh 03_unassign_knob.sh "$B"
python3 04_site_buttons.py "$B"
python3 05_site_buttons_navigate.py "$B"
python3 -m py_compile "$B"
sh 06_landscape_viewer.sh /scripts/page_renderer.py
python3 -m py_compile /scripts/page_renderer.py
systemctl restart kiosk
echo "All patches applied. Undo: cp $B.orig $B && cp /scripts/page_renderer.py.bak /scripts/page_renderer.py && systemctl restart kiosk"
