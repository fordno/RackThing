# Installer

`crm_install.py` changes three files of [superbird-debian-kiosk](https://github.com/bishopdynamics/superbird-debian-kiosk)
**v2.0 / v2.0.1**: `config_schema.py`, `page_renderer.py` and `mod_buttons.py`.
See the main [README](../README.md#install) for how to copy and run it.

## What it adds

| Where | Change |
|---|---|
| Config page, new **Kiosk Sites** tab | **Button 1-4** and **Button 5 (recessed m)**: a full URL each. **Button next to knob**: Browser back or Home Assistant scene |
| Config page, under the tabs | **Show Home Assistant settings** switch: hides the Home Assistant, Knob and Home Assistant Buttons tabs. On by default only if a Home Assistant token is set; each browser remembers its choice |
| Config page, tab order | Browser, Kiosk Sites, VNC Server, Screen, then the Home Assistant tabs. The original **Side Buttons** tab is renamed **Home Assistant Buttons**, and **HomeAssistant** becomes **Home Assistant** |
| Config page, **Screen** tab | **Web Viewer Orientation**: Auto (follow Screen Rotation), Landscape or Portrait. **Config Page Theme**: Dark (default), Light or Original |
| Config page look | Dark and light themes, with a **Light mode** switch at the top right of every page (remembered per browser). Tabs size to their names so none wrap onto two lines |
| Top buttons | Load that button's site in the kiosk tab, fullscreen. A button with no site uses its Home Assistant setting (Home Assistant Buttons tab), as before |
| Button next to knob | Browser back: closes an extra tab if a link opened one, otherwise goes back one page |
| Knob | Home Assistant light control if Home Assistant is set up, otherwise nothing |
| Home Assistant | Skipped when no token is set, so the buttons still start |
| Button simulator on the config page | Hover a number to see which site it loads |

The browser is controlled through Chromium's DevTools port on the Car Thing (127.0.0.1:9222)
using only the Python standard library, so nothing else needs installing.

## How it patches safely

- Every patch starts from the **original upstream file**, checked by SHA-256. It looks for the
  original in the current file, in its own saved copy (`*.crm-stock`), in older backups
  (`.orig`, `.bak`, ...), and on the host in the `/repo` git checkout. If none match, it stops
  without writing anything.
- Each patched file is compiled before it replaces the live one.
- Running it again is safe. Running a newer version replaces the older one.
- On the Car Thing it also moves any site URLs you had typed into the Home Assistant button boxes
  over to the new Kiosk Sites fields (your old settings are kept in
  `/etc/kiosk/config.json.crm-backup`), then restarts the kiosk.

## Options

```
sudo python3 crm_install.py               install or update
sudo python3 crm_install.py --check       show what would change, change nothing
sudo python3 crm_install.py --uninstall   restore the original files
sudo python3 crm_install.py --target DIR  scripts folder, if it isn't /scripts or /repo/files/data/scripts
```

## Kiosk updates

The Host Maintenance Center's **Update to Latest** pulls the kiosk repo on the host with git, and the
patched files there would block it. Before updating:

```bash
sudo git -C /repo stash
```

Then update, and run the installer again on both the host and the Car Thing.
