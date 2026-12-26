# Patches

These change the Car Thing side of [superbird-debian-kiosk](https://github.com/bishopdynamics/superbird-debian-kiosk)
**v2.0** (`/scripts/mod_buttons.py` and `/scripts/page_renderer.py`). Each script edits by exact text
match and stops without writing anything if the text it expects isn't there. A wrong version gets
refused instead of half-patched.

> These are the current working patches, in the order they were made. A single v1.0 installer
> (proper config fields, viewer orientation setting, no xdotool, uninstall) will replace them.

## What you get

| Control | Behavior |
|---|---|
| Top buttons 1-4, **m** | If that button's config box (`room_scene_1` ... `room_scene_5`) holds an `http(s)://` URL, load it fullscreen in the kiosk tab. Anything else still goes to Home Assistant |
| Button next to the knob | Closes an extra tab if one opened, otherwise steps back one page |
| Knob turn / press | Unassigned (knob press still toggles the HA light if HA is configured) |
| Web UI screen viewer | Landscape box |

Home Assistant is skipped when `ha_token` is empty.

## Install

On the Car Thing (`ssh -p 2022 superbird@<host-ip>`), with this `patches/` folder copied over:

```bash
sudo apt install -y xdotool
sudo sh apply_all.sh
```

Then, on the config page (`http://<host-ip>/`):

1. Put full URLs in the **room_scene_1 ... room_scene_4** boxes, one site per button.
2. Set the main **URL** to the same site as button 1.

The labels still say Home Assistant scenes; v1.0 adds proper fields.

**Keep the changes across kiosk updates:** copy the patched files into the host Pi's
`/repo/files/data/scripts/` as well, and run `sudo git -C /repo stash` before using
**Update to Latest** in the Host Maintenance Center.

## Undo

```bash
sudo cp /scripts/mod_buttons.py.orig /scripts/mod_buttons.py
sudo cp /scripts/page_renderer.py.bak /scripts/page_renderer.py
sudo systemctl restart kiosk
```

## Files

| File | Change |
|---|---|
| `01_buttons_browser.py` | Skip HA without a token; buttons drive the browser through xdotool |
| `02_back_button_tabs.py` | Back button closes extra tabs through Chromium DevTools |
| `03_unassign_knob.sh` | Knob turn unassigned (scrolling stuttered without GPU) |
| `04_site_buttons.py` | Top buttons open URLs |
| `05_site_buttons_navigate.py` | Sites load in the existing kiosk tab over a standard-library websocket |
| `06_landscape_viewer.sh` | Landscape screen viewer in the web UI |
| `apply_all.sh` | Runs everything in order |
