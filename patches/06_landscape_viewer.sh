#!/bin/sh
# Patch 06: the web UI's "Device Screen" box is drawn portrait unless screen_rotate is CW/CCW.
# The landscape image rotates elsewhere and leaves screen_rotate at "None", so this swaps the
# default box to landscape. Changes only the first (default) vnc_style line.
# Don't use this with the portrait image.
# Usage (on the Car Thing): sudo sh 06_landscape_viewer.sh /scripts/page_renderer.py
set -e
F="${1:-/scripts/page_renderer.py}"
cp "$F" "$F.bak"
sed -i "0,/vnc_style = f'height: {bignum}px; width: {smallnum}px'/s//vnc_style = f'height: {smallnum}px; width: {bignum}px'/" "$F"
grep -n "vnc_style = " "$F"
echo "patched $F - previous version saved as $F.bak"
