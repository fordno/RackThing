#!/bin/sh
# Patch 03: unassign the knob turn. Scrolling with it stuttered: Chromium runs with
# --disable-smooth-scrolling and the Car Thing has no GPU acceleration, so touch scrolling is used instead.
# Apply after patch 02. Usage: sudo sh 03_unassign_knob.sh /scripts/mod_buttons.py
set -e
F="${1:-/scripts/mod_buttons.py}"
cp "$F" "$F.v2"
sed -i "s/self.xdo('key', 'Up')  # knob left: scroll up/pass  # knob left: unassigned/; s/self.xdo('key', 'Down')  # knob right: scroll down/pass  # knob right: unassigned/" "$F"
[ "$(grep -c 'unassigned' "$F")" -eq 2 ] || { echo "patch 03 failed: expected 2 'unassigned' lines"; exit 1; }
echo "patched $F - previous version saved as $F.v2"
